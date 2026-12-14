"""LAN screenshot transport. No clipboard/image contents are written to files."""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import ipaddress
import json
import secrets
import socket
import ssl
import struct
import tempfile
import threading
import time
from pathlib import Path
from dataclasses import dataclass

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

MAX_IMAGE = 8 * 1024 * 1024
MAX_PIXELS = 16_000_000
MAX_FRAME = 12 * 1024 * 1024
MAX_COMMAND = 4096
TTL = 300
PORT = 45831


def private_ipv4(host: str) -> bool:
    try:
        address = ipaddress.IPv4Address(host)
        return any(address in ipaddress.IPv4Network(n) for n in
                   ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
    except ipaddress.AddressValueError:
        return False


def create_identity() -> dict:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "MrALW Clip")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=1095))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
            .sign(key, hashes.SHA256()))
    return {
        "cert": cert.public_bytes(serialization.Encoding.PEM).decode("ascii"),
        "key": key.private_bytes(serialization.Encoding.PEM,
                                 serialization.PrivateFormat.PKCS8,
                                 serialization.NoEncryption()).decode("ascii"),
        "token": secrets.token_hex(32),
    }


def fingerprint(identity: dict) -> str:
    cert = x509.load_pem_x509_certificate(identity["cert"].encode("ascii"))
    return hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()


def tls_context(identity: dict) -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    # load_cert_chain requires paths. Use an ENCRYPTED temporary private key;
    # its random password is only in RAM. Screenshots never touch this directory.
    password = secrets.token_hex(32).encode("ascii")
    key = serialization.load_pem_private_key(identity["key"].encode("ascii"), password=None)
    encrypted_key = key.private_bytes(serialization.Encoding.PEM,
                                      serialization.PrivateFormat.PKCS8,
                                      serialization.BestAvailableEncryption(password))
    with tempfile.TemporaryDirectory(prefix="mralw-tls-") as folder:
        cert_path, key_path = Path(folder) / "cert.pem", Path(folder) / "key.pem"
        cert_path.write_text(identity["cert"], encoding="ascii")
        key_path.write_bytes(encrypted_key)
        key_path.chmod(0o600)
        context.load_cert_chain(cert_path, key_path, password=password)
    return context


def pairing_text(identity: dict, host: str, port: int = PORT) -> str:
    if not private_ipv4(host) or not 1 <= port <= 65535:
        raise ValueError("Choose the PC's private IPv4 address")
    payload = {"v": 1, "host": host, "port": port,
               "pin": fingerprint(identity), "token": identity["token"]}
    data = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":"))
                                    .encode()).decode().rstrip("=")
    return "mralwclip://pair?data=" + data


def read_exact(stream, size: int) -> bytes:
    result = bytearray()
    while len(result) < size:
        part = stream.recv(size - len(result))
        if not part:
            raise EOFError("Connection closed")
        result.extend(part)
    return bytes(result)


def read_frame(stream, limit: int = MAX_COMMAND) -> dict:
    size = struct.unpack("!I", read_exact(stream, 4))[0]
    if not 1 <= size <= limit:
        raise ValueError("Invalid frame size")
    payload = json.loads(read_exact(stream, size).decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Expected an object")
    return payload


def send_frame(stream, payload: dict) -> None:
    data = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode()
    if not 1 <= len(data) <= MAX_FRAME:
        raise ValueError("Oversized frame")
    stream.sendall(struct.pack("!I", len(data)) + data)


@dataclass(frozen=True)
class PreparedImage:
    """Validated wire representation, prepared before the store lock is held."""
    encoded: str
    width: int
    height: int
    size: int

    @classmethod
    def from_png(cls, png, width, height):
        if not png.startswith(b"\x89PNG\r\n\x1a\n") or len(png) > MAX_IMAGE:
            raise ValueError("PNG is invalid or larger than 8 MiB")
        if width <= 0 or height <= 0 or width * height > MAX_PIXELS:
            raise ValueError("Image exceeds 16 million pixels")
        return cls(base64.b64encode(png).decode("ascii"), width, height, len(png))


class ImageStore:
    """Bounded, monotonic, in-memory history. Legacy get always returns latest."""
    def __init__(self, clock=time.monotonic, ttl=TTL, capacity=1):
        self.lock = threading.RLock()
        self.changed = threading.Condition(self.lock)
        self.clock = clock
        self.items = []
        self.ttl, self.capacity = TTL, 1
        self.configure(ttl, capacity)

    @property
    def item(self):
        return self.items[-1][0] if self.items else None

    @property
    def deadline(self):
        return self.items[-1][1] if self.items else 0.0

    def configure(self, ttl, capacity):
        if type(ttl) is not int or ttl not in (60, 300, 900):
            raise ValueError("Invalid retention duration")
        if type(capacity) is not int or capacity not in (1, 3, 5):
            raise ValueError("Invalid history capacity")
        with self.changed:
            # Existing images retain their original deadline.
            self.ttl, self.capacity = ttl, capacity
            self.items = self.items[-capacity:]
            self.changed.notify_all()

    def put(self, png: bytes, width: int, height: int) -> str:
        return self.publish(PreparedImage.from_png(png, width, height))

    def publish(self, image: PreparedImage) -> str:
        item_id = secrets.token_hex(16)
        with self.changed:
            self._expire()
            item = {"type": "image", "id": item_id,
                    "png": image.encoded, "width": image.width, "height": image.height}
            self.items.append((item, self.clock() + self.ttl, image.size))
            while len(self.items) > self.capacity or sum(i[2] for i in self.items) > 24 * 1024 * 1024:
                self.items.pop(0)
            self.changed.notify_all()
        return item_id

    def clear(self):
        with self.changed:
            self.items = []
            self.changed.notify_all()

    def remove(self, item_id):
        """Remove one local history entry; never delete a saved phone image."""
        with self.changed:
            self._expire()
            before = len(self.items)
            self.items = [entry for entry in self.items if entry[0]["id"] != item_id]
            if len(self.items) != before:
                self.changed.notify_all()
                return True
            return False

    def republish(self, item_id):
        """Resend through legacy get and features=2, retaining the original TTL."""
        with self.changed:
            self._expire()
            for n, (item, deadline, size) in enumerate(self.items):
                if item["id"] == item_id:
                    new_id = secrets.token_hex(16)
                    self.items.pop(n)
                    self.items.append(({**item, "id": new_id}, deadline, size))
                    self.changed.notify_all()
                    return new_id
            return None

    def _expire(self):
        self.items = [i for i in self.items if i[1] > self.clock()]

    def expire(self):
        with self.changed:
            before = len(self.items)
            self._expire()
            if len(self.items) != before:
                self.changed.notify_all()

    def history(self):
        with self.lock:
            self._expire()
            return {"type": "history", "items": [
                {"id": i[0]["id"], "width": i[0]["width"], "height": i[0]["height"],
                 "remaining": max(0, i[1] - self.clock())} for i in reversed(self.items)]}

    def fetch(self, item_id):
        with self.lock:
            self._expire()
            for item, deadline, _ in self.items:
                if item["id"] == item_id:
                    return {**item, "remaining": max(0, deadline - self.clock())}
            return {"type": "empty"}

    def snapshot(self, since: str, wait=0, *, stopping=None) -> dict:
        if type(wait) not in (int, float) or not 0 <= wait <= 3:
            raise ValueError("Invalid wait")
        with self.changed:
            self._expire()
            if wait and not (stopping and stopping.is_set()):
                # Report removal immediately. A phone already aware of an empty
                # store can sleep until publication. iOS subtracts request time
                # from the TTL, so bound the extra idle wait to one second.
                if self.item is None and not since:
                    self.changed.wait(timeout=min(wait, 1.0))
                elif self.item is not None and self.item["id"] == since:
                    self.changed.wait(timeout=min(wait, max(0, self.deadline - self.clock())))
                self._expire()
            if self.item is None:
                return {"type": "empty"}
            if self.item["id"] == since:
                return {"type": "same"}
            return {**self.item, "remaining": max(0, self.deadline - self.clock())}


class ClipServer:
    def __init__(self, identity: dict, store: ImageStore, host: str, port=PORT,
                 *, testing_loopback=False):
        if not private_ipv4(host) and not (testing_loopback and host == "127.0.0.1"):
            raise ValueError("Only private IPv4 interfaces are allowed")
        self.identity, self.store = identity, store
        self.context = tls_context(identity)
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            # SO_EXCLUSIVEADDRUSE avoids another process sharing the PC port.
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            self.listener.bind((host, port))
            self.listener.listen(4)
            self.listener.settimeout(0.5)
        except Exception:
            self.listener.close()
            raise
        self.port = self.listener.getsockname()[1]
        self.testing_loopback = testing_loopback
        self.stopping = threading.Event()
        self.slots = threading.BoundedSemaphore(4)
        self.clients = set()
        self.client_lock = threading.Lock()
        self.authenticated = 0
        self.delivery = {}
        self.workers = []
        self.thread = threading.Thread(target=self._accept, daemon=True)
        self.thread.start()

    def _accept(self):
        while not self.stopping.is_set():
            try:
                client, address = self.listener.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            valid = private_ipv4(address[0]) or (
                self.testing_loopback and address[0] == "127.0.0.1")
            if not valid or not self.slots.acquire(blocking=False):
                client.close()
                continue
            client.settimeout(8)
            with self.client_lock:
                self.clients.add(client)
            worker = threading.Thread(target=self._serve, args=(client,), daemon=True)
            self.workers = [w for w in self.workers if w.is_alive()]
            self.workers.append(worker)
            worker.start()

    def _serve(self, client):
        stream = client
        authenticated = False
        try:
            # Keep the SSLSocket tracked so stop() also cancels authenticated peers.
            stream = self.context.wrap_socket(client, server_side=True,
                                              do_handshake_on_connect=False)
            with self.client_lock:
                self.clients.discard(client)
                self.clients.add(stream)
            stream.do_handshake()
            hello = read_frame(stream)
            token = hello.get("token")
            if (hello.get("type") != "hello" or type(hello.get("v")) is not int or hello.get("v") != 1
                    or not isinstance(token, str) or len(token) != 64 or not token.isascii()
                    or not hmac.compare_digest(token, self.identity["token"])):
                send_frame(stream, {"type": "denied"})
                return
            with self.client_lock:
                self.authenticated += 1
            authenticated = True
            modern = hello.get("features") == 2
            send_frame(stream, {"type": "ready", "features": 2} if modern else {"type": "ready"})
            while not self.stopping.is_set():
                command = read_frame(stream)
                kind = command.get("type")
                if kind == "get":
                    since = command.get("since", "")
                    if not isinstance(since, str) or len(since) > 64:
                        raise ValueError("Invalid command")
                    wait = command.get("wait", 0)
                    send_frame(stream, self.store.snapshot(since, wait, stopping=self.stopping))
                elif modern and kind == "history":
                    send_frame(stream, self.store.history())
                elif modern and kind == "fetch":
                    item_id = command.get("id")
                    if not isinstance(item_id, str) or len(item_id) != 32:
                        raise ValueError("Invalid image id")
                    send_frame(stream, self.store.fetch(item_id))
                elif modern and kind == "ack":
                    item_id, stage = command.get("id"), command.get("stage")
                    if not isinstance(item_id, str) or len(item_id) != 32 or stage not in ("received", "copied"):
                        raise ValueError("Invalid acknowledgement")
                    if self.store.fetch(item_id)["type"] == "image":
                        with self.client_lock:
                            self.delivery[(item_id, stage)] = time.monotonic()
                            # Never retain unbounded metadata or identify users.
                            live = {x["id"] for x in self.store.history()["items"]}
                            self.delivery = {k: v for k, v in self.delivery.items() if k[0] in live}
                    send_frame(stream, {"type": "ok"})
                else:
                    raise ValueError("Invalid command")
                if self.stopping.wait(0.05 if modern else 0.2):
                    break
        except (OSError, EOFError, ValueError, UnicodeError, RecursionError):
            pass  # Deliberately no payload, token, or QR logs.
        finally:
            with self.client_lock:
                self.clients.discard(client)
                self.clients.discard(stream)
                if authenticated:
                    self.authenticated -= 1
            stream.close()
            self.slots.release()

    def status(self, item_id=""):
        with self.client_lock:
            return {"connections": self.authenticated,
                    "received": (item_id, "received") in self.delivery,
                    "copied": (item_id, "copied") in self.delivery}

    def stop(self):
        self.stopping.set()
        self.store.clear()
        self.listener.close()
        self.thread.join(timeout=2)
        with self.client_lock:
            clients = list(self.clients)
        for client in clients:
            try:
                client.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            client.close()
        for worker in self.workers:
            worker.join(timeout=1)
        self.store.clear()
