"""Build-time version resources and checks. Not imported by the desktop app."""
import argparse
from hashlib import file_digest
from importlib import metadata
from pathlib import Path
import re
import sys
import zipfile

import settings

ROOT = Path(__file__).resolve().parent
PRODUCT = "MrALW Clip"


def numeric_version(version):
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){2,3}", version):
        raise ValueError("Expected a three- or four-part numeric version")
    parts = tuple(map(int, version.split(".")))
    if max(parts) > 65535:
        raise ValueError("Windows version components must fit in 16 bits")
    return parts + (0,) * (4 - len(parts))


def version_resource(version):
    parts = numeric_version(version)
    fields = {
        "CompanyName": PRODUCT,  # Project name, not an Authenticode identity.
        "ProductName": PRODUCT,
        "FileDescription": "MrALW Clip for Windows",
        "FileVersion": version,
        "ProductVersion": version,
        "InternalName": "MrALWClip",
        "OriginalFilename": "MrALWClip.exe",
    }
    strings = ",\n".join(f"StringStruct({k!r}, {v!r})" for k, v in fields.items())
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={parts}, prodvers={parts}, mask=0x3f,
    flags=0, OS=0x40004, fileType=1, subtype=0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [{strings}])]),
        VarFileInfo([VarStruct('Translation', [1033, 1200])])])
"""


def locked_packages():
    lines = (ROOT / "requirements-win.lock").read_text(encoding="utf-8").splitlines()
    for line in lines:
        if not line or line.startswith("#"):
            continue
        if not re.fullmatch(r"[\w.-]+==[\w.]+(?: --hash=sha256:[a-f0-9]{64})+", line):
            raise ValueError("Invalid Windows wheel lock entry")
        yield line.split()[0].split("==")


def prepare():
    if sys.platform != "win32" or sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32:
        raise RuntimeError("Use Windows x64 and CPython 3.12")
    actual = []
    for name, expected in locked_packages():
        installed = metadata.version(name)
        if installed != expected:
            raise RuntimeError(f"{name} expected {expected}, found {installed}")
        actual.append(f"{name}=={installed}")
    (ROOT / "build").mkdir(exist_ok=True)
    (ROOT / "build/version.txt").write_text(version_resource(settings.VERSION), encoding="utf-8")
    (ROOT / "dist").mkdir(exist_ok=True)
    (ROOT / "dist/dependencies.txt").write_text("\n".join(actual) + "\n", encoding="utf-8")


def verify_payload(archive, installed):
    """Every portable file must match. Preserve user files added after install."""
    seen = set()
    with zipfile.ZipFile(archive) as bundle:
        for info in bundle.infolist():
            if info.is_dir():
                continue
            root, *parts = info.filename.split("/")
            if (root != "MrALWClip" or not parts or any(
                    p in ("", ".", "..") or "\\" in p or ":" in p for p in parts)):
                raise ValueError("Invalid archive path")
            key = "/".join(parts).casefold()
            if key in seen:
                raise ValueError("Duplicate archive path")
            seen.add(key)
            with bundle.open(info) as source, installed.joinpath(*parts).open("rb") as target:
                if file_digest(source, "sha256").digest() != file_digest(target, "sha256").digest():
                    raise ValueError("Installed file differs from ZIP: " + key)
    if not {"mralwclip.exe", "start-diagnostic.cmd"} <= seen or not any(
            name.startswith("_internal/") for name in seen):
        raise ValueError("Incomplete Windows bundle")
    return len(seen)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    if args.compare:
        count = verify_payload(ROOT / "dist/MrALWClip-Windows.zip", args.compare)
        print(f"PAYLOAD verified {count} files against ZIP")
    else:
        prepare()
