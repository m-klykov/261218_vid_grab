from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes

log = logging.getLogger(__name__)

WDA_EXCLUDEFROMCAPTURE = 0x00000011


def exclude_from_capture(hwnd: int) -> bool:
    """Make a window invisible to screen capture (it is still shown on the monitor).

    Needs Windows 10 version 2004 or newer. Returns False if the system refuses."""
    if sys.platform != "win32":
        return False
    func = ctypes.windll.user32.SetWindowDisplayAffinity  # type: ignore[attr-defined,unused-ignore]
    func.argtypes = [wintypes.HWND, wintypes.DWORD]
    func.restype = wintypes.BOOL
    ok = bool(func(hwnd, WDA_EXCLUDEFROMCAPTURE))
    if not ok:
        log.warning("Could not exclude window %s from screen capture", hwnd)
    return ok
