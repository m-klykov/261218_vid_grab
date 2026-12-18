from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QScreen,
)
from PySide6.QtWidgets import QWidget

from vidgrab.domain.models import Region
from vidgrab.presentation.interfaces import RegionSelectorListener

_DIM = QColor(0, 0, 0, 110)
_BORDER = QColor(0, 160, 255)


class _ScreenOverlay(QWidget):
    """Full-screen overlay for one monitor.

    Qt reports a screen's geometry with a native (physical) top-left and a size
    divided by the device pixel ratio, so physical = origin + local * dpr."""

    def __init__(self, owner: RegionSelectorView, screen: QScreen) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self._owner = owner
        self._qscreen = screen
        self.setScreen(screen)
        self.setGeometry(screen.geometry())
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # -- coordinate mapping --------------------------------------------------------------

    @property
    def _dpr(self) -> float:
        return self._qscreen.devicePixelRatio()

    def to_physical(self, pos: QPointF) -> tuple[int, int]:
        origin = self._qscreen.geometry().topLeft()
        x = min(max(pos.x(), 0), self.width() - 1)  # clamp: a drag stays on its monitor
        y = min(max(pos.y(), 0), self.height() - 1)
        return round(origin.x() + x * self._dpr), round(origin.y() + y * self._dpr)

    def _to_local_rect(self, region: Region) -> QRectF:
        origin = self._qscreen.geometry().topLeft()
        dpr = self._dpr
        return QRectF(
            (region.x - origin.x()) / dpr,
            (region.y - origin.y()) / dpr,
            region.width / dpr,
            region.height / dpr,
        )

    # -- events --------------------------------------------------------------------------

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), _DIM)
        region = self._owner.selection
        if region is not None:
            rect = self._to_local_rect(region)
            if rect.intersects(QRectF(self.rect())):
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
                painter.fillRect(rect, Qt.GlobalColor.transparent)
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
                painter.setPen(QPen(_BORDER, 2))
                painter.drawRect(rect)
                painter.setPen(Qt.GlobalColor.white)
                label = f"{region.width} × {region.height}"
                painter.drawText(rect.topLeft() + QPointF(4, -6), label)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            self._owner.listener_cancel()
        elif event.button() == Qt.MouseButton.LeftButton:
            self._owner.listener_press(*self.to_physical(event.position()))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._owner.listener_move(*self.to_physical(event.position()))

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._owner.listener_release(*self.to_physical(event.position()))

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self._owner.listener_cancel()


class RegionSelectorView:
    """Implements `IRegionSelectorView` with one overlay per monitor."""

    def __init__(self) -> None:
        self._listener: RegionSelectorListener | None = None
        self._overlays: list[_ScreenOverlay] = []
        self.selection: Region | None = None

    # -- IRegionSelectorView -------------------------------------------------------------

    def bind(self, listener: RegionSelectorListener) -> None:
        self._listener = listener

    def open(self) -> None:
        self.close()
        self._overlays = [_ScreenOverlay(self, s) for s in QGuiApplication.screens()]
        for overlay in self._overlays:
            overlay.show()
        self._overlays[0].activateWindow()
        self._overlays[0].setFocus()

    def close(self) -> None:
        for overlay in self._overlays:
            overlay.close()
            overlay.deleteLater()
        self._overlays = []
        self.selection = None

    def show_selection(self, region: Region | None) -> None:
        self.selection = region
        for overlay in self._overlays:
            overlay.update()

    # -- forwarding from overlays --------------------------------------------------------

    def listener_press(self, x: int, y: int) -> None:
        if self._listener:
            self._listener.on_press(x, y)

    def listener_move(self, x: int, y: int) -> None:
        if self._listener:
            self._listener.on_move(x, y)

    def listener_release(self, x: int, y: int) -> None:
        if self._listener:
            self._listener.on_release(x, y)

    def listener_cancel(self) -> None:
        if self._listener:
            self._listener.on_cancel()
