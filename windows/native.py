"""Documented Windows chrome/accessibility APIs; no undocumented blur hooks."""
import ctypes
from ctypes import wintypes
import os


def accessibility_preferences():
    if os.name != "nt":
        return False, False, False
    class HIGHCONTRAST(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwFlags", wintypes.DWORD),
                    ("lpszDefaultScheme", wintypes.LPWSTR)]
    try:
        spi = ctypes.windll.user32.SystemParametersInfoW
        animation = wintypes.BOOL(True)
        spi(0x1042, 0, ctypes.byref(animation), 0)  # SPI_GETCLIENTAREAANIMATION
        hc = HIGHCONTRAST(); hc.cbSize = ctypes.sizeof(hc)
        spi(0x0042, hc.cbSize, ctypes.byref(hc), 0)  # SPI_GETHIGHCONTRAST
        overlap = wintypes.BOOL(False)
        spi(0x1040, 0, ctypes.byref(overlap), 0)  # SPI_GETDISABLEOVERLAPPEDCONTENT
        return not bool(animation.value), bool(hc.dwFlags & 1), bool(overlap.value)
    except (OSError, AttributeError):
        return False, False, False


def apply_chrome(window, dark, material=True):
    """Keep the native caption/Snap controls. Mica is on the system title bar.

    Qt client surfaces stay opaque for consistent contrast. Unsupported Windows
    builds ignore these attributes; no frameless replacement or polling blur.
    """
    if os.name != "nt":
        return
    try:
        hwnd = wintypes.HWND(int(window.winId()))
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        dwm.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        for attribute, value in ((20, int(dark)), (33, 2), (38, 0 if material else 1)):
            data = ctypes.c_int(value)
            dwm(hwnd, attribute, ctypes.byref(data), ctypes.sizeof(data))
    except (OSError, AttributeError):
        pass


def clipboard_sequence():
    """Zero means Windows cannot provide a sequence number."""
    if os.name != "nt":
        return 0
    try:
        return ctypes.windll.user32.GetClipboardSequenceNumber() & 0xffffffff
    except (OSError, AttributeError):
        return 0


def native_hidden(window):
    if os.name != "nt":
        return False
    visible = ctypes.windll.user32.IsWindowVisible
    visible.argtypes = [wintypes.HWND]
    visible.restype = wintypes.BOOL
    return not visible(int(window.winId()))
