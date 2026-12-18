from __future__ import annotations

import ctypes
from ctypes import wintypes

import numpy as np

from vidgrab.domain.models import Region
from vidgrab.domain.ports import Frame

_CURSOR_SHOWING = 0x00000001

# '#' = black outline, '.' = white fill, ' ' = transparent. Tip (hotspot) is at top-left.
_ARROW = [
    "#           ",
    "##          ",
    "#.#         ",
    "#..#        ",
    "#...#       ",
    "#....#      ",
    "#.....#     ",
    "#......#    ",
    "#.......#   ",
    "#........#  ",
    "#.....#####.",
    "#..#..#     ",
    "#.# #..#    ",
    "##  #..#    ",
    "#    #..#   ",
    "     #..#   ",
    "      ##    ",
]


class _CursorInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hCursor", wintypes.HANDLE),
        ("ptScreenPos", wintypes.POINT),
    ]


def _build_masks() -> tuple[np.ndarray, np.ndarray]:
    width = max(len(row) for row in _ARROW)
    grid = np.array([list(row.ljust(width)) for row in _ARROW])
    return grid == "#", grid == "."


_OUTLINE, _FILL = _build_masks()


class WinCursorOverlay:
    """Draws a simple arrow at the real mouse position (GetCursorInfo).

    Coordinates are physical pixels only if the process is per-monitor DPI aware
    (see `vidgrab.app`)."""

    def __init__(self) -> None:
        self._user32 = ctypes.windll.user32  # type: ignore[attr-defined,unused-ignore]

    def _cursor_position(self) -> tuple[int, int] | None:
        info = _CursorInfo()
        info.cbSize = ctypes.sizeof(_CursorInfo)
        if not self._user32.GetCursorInfo(ctypes.byref(info)):
            return None
        if not info.flags & _CURSOR_SHOWING:
            return None
        return info.ptScreenPos.x, info.ptScreenPos.y

    def draw_cursor(self, frame: Frame, region: Region) -> None:
        pos = self._cursor_position()
        if pos is None:
            return
        left, top = pos[0] - region.x, pos[1] - region.y
        height, width = _OUTLINE.shape
        # Clip the sprite to the frame.
        x0, y0 = max(left, 0), max(top, 0)
        x1, y1 = min(left + width, frame.shape[1]), min(top + height, frame.shape[0])
        if x0 >= x1 or y0 >= y1:
            return
        sx0, sy0 = x0 - left, y0 - top
        sx1, sy1 = sx0 + (x1 - x0), sy0 + (y1 - y0)
        view = frame[y0:y1, x0:x1]
        view[_OUTLINE[sy0:sy1, sx0:sx1]] = 0
        view[_FILL[sy0:sy1, sx0:sx1]] = 255
