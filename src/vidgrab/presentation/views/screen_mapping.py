"""Conversions between physical pixels (what mss captures) and Qt logical pixels.

Qt reports a screen's geometry with a *native* (physical) top-left and a size divided
by the device pixel ratio, so for a point on a screen:

    physical = origin + local * dpr          local = (physical - origin) / dpr
    global logical position = origin + local
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QGuiApplication, QScreen

from vidgrab.domain.models import Region


def physical_bounds(screen: QScreen) -> Region:
    geo = screen.geometry()
    dpr = screen.devicePixelRatio()
    return Region(geo.x(), geo.y(), round(geo.width() * dpr), round(geo.height() * dpr))


def screen_for_region(region: Region) -> QScreen:
    """The monitor that contains most of `region` (primary if none does)."""
    best: QScreen | None = None
    best_area = 0
    for screen in QGuiApplication.screens():
        b = physical_bounds(screen)
        width = min(region.x + region.width, b.x + b.width) - max(region.x, b.x)
        height = min(region.y + region.height, b.y + b.height) - max(region.y, b.y)
        if width > 0 and height > 0 and width * height > best_area:
            best, best_area = screen, width * height
    return best or QGuiApplication.primaryScreen()


def to_physical(screen: QScreen, x: float, y: float) -> tuple[int, int]:
    """`x`, `y` are logical coordinates relative to the screen's top-left."""
    origin = screen.geometry().topLeft()
    dpr = screen.devicePixelRatio()
    return round(origin.x() + x * dpr), round(origin.y() + y * dpr)


def to_local_rect(screen: QScreen, region: Region) -> QRectF:
    """`region` in logical coordinates relative to the screen's top-left."""
    origin = screen.geometry().topLeft()
    dpr = screen.devicePixelRatio()
    return QRectF(
        (region.x - origin.x()) / dpr,
        (region.y - origin.y()) / dpr,
        region.width / dpr,
        region.height / dpr,
    )


def to_global_logical_rect(screen: QScreen, region: Region) -> QRectF:
    """`region` in the global logical coordinates used by `QWidget.move/setGeometry`."""
    origin = screen.geometry().topLeft()
    return to_local_rect(screen, region).translated(QPointF(origin))
