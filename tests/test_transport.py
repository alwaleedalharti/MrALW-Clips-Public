import base64
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import ssl
import struct
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "windows"))
from core import (ClipServer, ImageStore, MAX_COMMAND, MAX_FRAME, MAX_IMAGE,
                  create_identity, fingerprint, pairing_text, private_ipv4,
                  read_frame, send_frame, tls_context)
from cryptography.hazmat.primitives import serialization
from identity import dpapi
from PIL import Image


def example_png():
    with Image.new("RGB", (32, 20), color=(15, 40, 90)) as image, io.BytesIO() as buffer:
        image.save(buffer, format="PNG")
        return buffer.getvalue()


class FragmentedReader:
    def __init__(self, data):
        self.data = data
    def recv(self, count):
        fragment, self.data = self.data[:min(count, 1)], self.data[min(count, 1):]
        return fragment


class StoreAndFrameTests(unittest.TestCase):
    def test_private_addresses_only(self):
        for host in ("10.1.2.3", "172.16.0.1", "172.31.255.2", "192.168.1.7"):
            self.assertTrue(private_ipv4(host), host)
        for host in ("172.32.0.1", "127.0.0.1", "0.0.0.0", "8.8.8.8", "::1", "192.168.1.999"):
            self.assertFalse(private_ipv4(host), host)

    def test_no_old_history_and_no_expiry_extension(self):
        now = [100.0]
        store = ImageStore(clock=lambda: now[0])
        first = store.put(example_png(), 32, 20)
        self.assertEqual(store.snapshot("")["remaining"], 300)
        now[0] += 40
        self.assertEqual(store.snapshot(first), {"type": "same"})
        self.assertEqual(store.snapshot("")["remaining"], 260)
        second = store.put(example_png(), 32, 20)
        self.assertNotEqual(first, second)
        self.assertEqual(store.snapshot(first)["id"], second)
        now[0] += 301
        self.assertEqual(store.snapshot(""), {"type": "empty"})
        self.assertIsNone(store.item)

    def test_explicit_clear(self):
        store = ImageStore()
        store.put(example_png(), 32, 20)
        store.clear()
        self.assertEqual(store.snapshot(""), {"type": "empty"})

    def test_expiry_sweep_without_a_connected_phone(self):
        now = [100.0]
        store = ImageStore(clock=lambda: now[0])
        store.put(example_png(), 32, 20)
        now[0] += 301
        store.expire()
        self.assertIsNone(store.item)

    def test_png_and_allocation_limits(self):
        store = ImageStore()
        for png, width, height in ((b"not PNG", 1, 1),
                                  (b"\x89PNG\r\n\x1a\n" + b"x" * MAX_IMAGE, 1, 1),
                                  (example_png(), 5000, 5000), (example_png(), 0, 1)):
            with self.assertRaises(ValueError):
                store.put(png, width, height)

    def test_fragmented_header_and_body(self):
        body = json.dumps({"type": "get", "since": ""}).encode()
        reader = FragmentedReader(struct.pack("!I", len(body)) + body)
        self.assertEqual(read_frame(reader), {"type": "get", "since": ""})

    def test_oversized_header_rejected_before_body(self):
        for length in (0, MAX_COMMAND + 1, 0xFFFFFFFF):
            with self.assertRaises(ValueError):
                read_frame(FragmentedReader(struct.pack("!I", length)))

    def test_truncated_and_non_object_frames(self):
        with self.assertRaises(EOFError):
            read_frame(FragmentedReader(struct.pack("!I", 20) + b"{}"))
        with self.assertRaises(ValueError):
            read_frame(FragmentedReader(struct.pack("!I", 2) + b"[]"))

    def test_pairing_contains_matching_identity_not_clipboard(self):
        identity = create_identity()
        text = pairing_text(identity, "192.168.1.7")
        encoded = text.split("data=")[1]
        payload = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        self.assertEqual(payload["pin"], fingerprint(identity))
        self.assertEqual(payload["token"], identity["token"])
        self.assertEqual(len(payload["token"]), 64)
        self.assertEqual(set(payload), {"v", "host", "port", "pin", "token"})
        with self.assertRaises(ValueError):
            pairing_text(identity, "0.0.0.0")

    def test_temporary_key_is_encrypted_and_removed_after_loading(self):
        identity = create_identity()
        observed_paths = []
        def check_files(cert_path, key_path, password):
            observed_paths.extend([cert_path, key_path])
            pem = Path(key_path).read_bytes()
            self.assertTrue(pem.startswith(b"-----BEGIN ENCRYPTED PRIVATE KEY-----"))
            with self.assertRaises(TypeError):
                serialization.load_pem_private_key(pem, password=None)
            private_key = serialization.load_pem_private_key(pem, password=password)
            self.assertIsNotNone(private_key)
            self.assertNotIn(password, pem)
        with mock.patch("ssl.SSLContext.load_cert_chain", side_effect=check_files):
            tls_context(identity)
        self.assertEqual(len(observed_paths), 2)
        self.assertTrue(all(not Path(p).exists() for p in observed_paths))

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI integration requires Windows")
    def test_dpapi_round_trip_and_not_plaintext(self):
        secret = b"pairing-credentials-test"
        protected = dpapi(secret)
        self.assertNotIn(secret, protected)
        self.assertEqual(dpapi(protected, decrypt=True), secret)


class LiveTLSIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.identity = create_identity()

    def setUp(self):
        self.store = ImageStore()
        self.server = ClipServer(self.identity, self.store, "127.0.0.1", 0, testing_loopback=True)
        self.clients = []

    def tearDown(self):
        for client in self.clients:
            client.close()
        self.server.stop()

    def connect(self, pin=None):
        # Reference test client uses explicit DER pin instead of public PKI.
        # This tests the server and wire contract, not the Swift pinning code.
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        raw = socket.create_connection(("127.0.0.1", self.server.port), timeout=3)
        stream = context.wrap_socket(raw, server_hostname="MrALWClip")
        self.clients.append(stream)
        actual = hashlib.sha256(stream.getpeercert(binary_form=True)).hexdigest()
        if actual != (pin or fingerprint(self.identity)):
            stream.close()
            raise ValueError("Certificate pin mismatch")
        return stream

    def authenticate(self, stream, token=None):
        send_frame(stream, {"type": "hello", "v": 1, "token": token or self.identity["token"]})
        return read_frame(stream, MAX_FRAME)

    def test_image_round_trip_over_real_tls(self):
        original = example_png()
        item_id = self.store.put(original, 32, 20)
        peer = self.connect()
        self.assertIn(peer.version(), ("TLSv1.2", "TLSv1.3"))
        self.assertEqual(self.authenticate(peer), {"type": "ready"})
        send_frame(peer, {"type": "get", "since": ""})
        reply = read_frame(peer, MAX_FRAME)
        self.assertEqual(base64.b64decode(reply["png"]), original)
        self.assertEqual(reply["id"], item_id)
        self.assertEqual((reply["width"], reply["height"]), (32, 20))
        send_frame(peer, {"type": "get", "since": item_id})
        self.assertEqual(read_frame(peer), {"type": "same"})
        self.store.clear()
        send_frame(peer, {"type": "get", "since": item_id})
        self.assertEqual(read_frame(peer), {"type": "empty"})

    def test_wrong_token_denied_without_image_disclosure(self):
        self.store.put(example_png(), 32, 20)
        peer = self.connect()
        self.assertEqual(self.authenticate(peer, "0" * 64), {"type": "denied"})
        with self.assertRaises((EOFError, OSError)):
            read_frame(peer)

    def test_non_ascii_token_denied(self):
        peer = self.connect()
        self.assertEqual(self.authenticate(peer, "أ" * 64), {"type": "denied"})

    def test_get_before_authentication_denied(self):
        self.store.put(example_png(), 32, 20)
        peer = self.connect()
        send_frame(peer, {"type": "get", "since": ""})
        self.assertEqual(read_frame(peer), {"type": "denied"})

    def test_wrong_pin_rejected_before_sending_token(self):
        with self.assertRaisesRegex(ValueError, "pin mismatch"):
            self.connect(pin="0" * 64)

    def test_oversized_authenticated_command_closes_session(self):
        peer = self.connect()
        self.authenticate(peer)
        peer.sendall(struct.pack("!I", MAX_COMMAND + 1))
        with self.assertRaises((EOFError, OSError)):
            read_frame(peer)

    def test_clear_on_shutdown_and_closed_peer(self):
        self.store.put(example_png(), 32, 20)
        peer = self.connect()
        self.authenticate(peer)
        self.server.stop()
        self.assertIsNone(self.store.item)
        with self.assertRaises((EOFError, OSError)):
            read_frame(peer)

    def test_revoke_changes_both_pin_and_token(self):
        new_identity = create_identity()
        self.assertNotEqual(fingerprint(new_identity), fingerprint(self.identity))
        self.assertNotEqual(new_identity["token"], self.identity["token"])

    def test_plaintext_client_cannot_get_clipboard(self):
        self.store.put(example_png(), 32, 20)
        peer = socket.create_connection(("127.0.0.1", self.server.port), timeout=3)
        self.clients.append(peer)
        peer.sendall(b'GET / HTTP/1.1\r\n\r\n')
        try:
            response = peer.recv(4096)
        except ConnectionResetError:
            response = b""
        self.assertNotIn(b"png", response)


if __name__ == "__main__":
    unittest.main()
