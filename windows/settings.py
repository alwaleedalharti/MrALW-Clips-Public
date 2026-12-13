"""User preferences only. Pairing secrets stay in identity.dpapi."""
from __future__ import annotations
import json
import os
from pathlib import Path
import subprocess
import sys

VERSION = "0.3.5.1"
DEFAULTS = {"close_action": "tray", "auto_start": False, "start_minimized": False,
            "auto_connect": True, "host": "", "ttl": 300, "capacity": 1,
            "manual_send": False, "theme": "dark", "monitor_clipboard": True,
            "notifications": True, "reduce_motion": False, "materials": True,
            "text_scale": 100, "device_name": "iPhone", "background_hint_seen": False}

def validate(data):
    result = DEFAULTS.copy()
    if not isinstance(data, dict):
        return result
    for key in ("auto_start", "start_minimized", "auto_connect", "manual_send",
                "monitor_clipboard", "notifications", "reduce_motion", "materials", "background_hint_seen"):
        if type(data.get(key)) is bool: result[key] = data[key]
    for key, choices in (("close_action", ("tray", "minimize", "quit")),
                         ("theme", ("dark", "light")),
                         ("ttl", (60, 300, 900)), ("capacity", (1, 3, 5)),
                         ("text_scale", (100, 115, 130))):
        if type(data.get(key)) is type(DEFAULTS[key]) and data.get(key) in choices:
            result[key] = data[key]
    if isinstance(data.get("host"), str) and len(data["host"]) <= 64:
        result["host"] = data["host"]
    if isinstance(data.get("device_name"), str) and 0 < len(data["device_name"].strip()) <= 64:
        result["device_name"] = data["device_name"].strip()
    return result

def settings_path():
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "MrALWClip" / "settings.json"

def load(path=None):
    try: return validate(json.loads((path or settings_path()).read_text(encoding="utf-8")))
    except (OSError, ValueError): return DEFAULTS.copy()

def save(data, path=None):
    path = path or settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(validate(data), ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)

def startup_command():
    args = [sys.executable]
    if not getattr(sys, "frozen", False):
        args.append(str(Path(__file__).with_name("app.py").resolve()))
    return subprocess.list2cmdline(args + ["--startup"])


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "MrALWClip"


class StartupRestoreError(OSError):
    """Neither the settings transaction nor its rollback completed."""


def read_startup():
    """Registration only. Windows controls approval in Startup Apps."""
    if os.name != "nt":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, RUN_NAME)
    except FileNotFoundError:
        return None


def _write_startup(value):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if value is None:
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass
        else:
            command, kind = value
            winreg.SetValueEx(key, RUN_NAME, 0, kind, command)


def save_with_startup(data):
    """Update our own Run entry and restore the previous path on file failure."""
    if os.name != "nt":
        return save(data)
    import winreg
    previous = read_startup()
    desired = (startup_command(), winreg.REG_SZ) if data["auto_start"] else None
    if desired == previous:
        return save(data)
    _write_startup(desired)
    try:
        if read_startup() != desired:
            raise OSError("Startup registration did not match the requested state")
        save(data)
    except OSError:
        try:
            _write_startup(previous)
        except OSError as rollback:
            raise StartupRestoreError from rollback
        raise
