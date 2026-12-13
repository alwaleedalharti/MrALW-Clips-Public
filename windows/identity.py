"""Persist pairing credentials with current-user Windows DPAPI, never plaintext."""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path

from core import create_identity


class Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def dpapi(data: bytes, *, decrypt=False) -> bytes:
    if os.name != "nt":
        raise OSError("DPAPI is available on Windows only")
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                         ctypes.POINTER(Blob)]
    function.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source, output = Blob(len(data), buffer), Blob()
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(output.pbData, output.cbData)
    finally:
        kernel.LocalFree(output.pbData)


def load_identity(reset=False):
    folder = Path(os.environ["LOCALAPPDATA"]) / "MrALWClip"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "identity.dpapi"
    if path.exists() and not reset:
        return json.loads(dpapi(path.read_bytes(), decrypt=True))
    identity = create_identity()
    encrypted = dpapi(json.dumps(identity).encode("utf-8"))
    temporary = folder / "identity.new"
    temporary.write_bytes(encrypted)
    os.replace(temporary, path)
    return identity
