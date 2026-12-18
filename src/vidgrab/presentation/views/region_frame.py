from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QCursor,
    QGuiApplication,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QRegion,
)
from PySide6.QtWidgets import QWidget

from vidgrab.domain.geometry import ResizeHandle
from vidgrab.domain.models import RecorderState, Region
from vidgrab.presentation.interfaces import RegionFrameListener
from vidgrab.presentation.views.metrics import (
    CORNER_ZONE,
    FRAME_BORDER,
    FRAME_GAP,
    FRAME_MARGIN,
)
from vidgrab.presentation.views.screen_mapping import (
    physical_bounds,
    screen_for_region,
    to_global_logical_rect,
)
from vidgrab.presentation.views.theme import STATE_COLORS

_COLORS = {state: QColor(color) for state, color in STATE_COLORS.items()}
_HIT_COLOR = QColor(0, 0, 0, 1)  # invisible, but not click-through

_RESIZE_CURSORS = {
    ResizeHandle.N: Qt.CursorShape.SizeVerCursor,
    ResizeHandle.S: Qt.CursorShape.SizeVerCursor,
    ResizeHandle.E: Qt.CursorShape.SizeHorCursor,
    ResizeHandle.W: Qt.CursorShape.SizeHorCursor,
    ResizeHandle.NW: Qt.CursorShape.SizeFDiagCursor,
    ResizeHandle.SE: Qt.CursorShape.SizeFDiagCursor,
    ResizeHandle.NE: Qt.CursorShape.SizeBDiagCursor,
    ResizeHandle.SW: Qt.CursorShape.SizeBDiagCursor,
}


def hit_test(x: float, y: float, width: int, height: int) -> ResizeHandle | None:
    """Which edge/corner of the frame window a point (window coordinates) belongs to."""
    left, right = x < CORNER_ZONE, x >= width - CORNER_ZONE
    top, bottom = y < CORNER_ZONE, y >= height - CORNER_ZONE
    if top and left:
        return ResizeHandle.NW
    if top and right:
        return ResizeHandle.NE
    if bottom and left:
        return ResizeHandle.SW
    if bottom and right:
        return ResizeHandle.SE
    if x < FRAME_MARGIN:
        return ResizeHandle.W
    if x >= width - FRAME_MARGIN:
        return ResizeHandle.E
    if y < FRAME_MARGIN:
        return ResizeHandle.N
    if y >= height - FRAME_MARGIN:
        return ResizeHandle.S
    return None


class _FrameWindow(QWidget):
    """A transparent ring around the captured region. Everything inside the region is
    masked out, so the region itself is untouched, click-through and never in the video."""

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setMouseTracking(True)
        self.listener: RegionFrameListener | None = None
        self._state = RecorderState.IDLE
        self._can_resize = False
        self._can_move = False
        self._hole = QRect()
        self._press_global = QPointF()
        self._dragging = False
        self._input_transparent = False

    def apply(self, region: Region, state: RecorderState, can_resize: bool, can_move: bool) -> None:
        self._state, self._can_resize, self._can_move = state, can_resize, can_move
        self._set_input_transparent(state is RecorderState.RECORDING)

        screen = screen_for_region(region)
        self.setScreen(screen)
        rect = to_global_logical_rect(screen, region)
        outer = rect.adjusted(-FRAME_MARGIN, -FRAME_MARGIN, FRAME_MARGIN, FRAME_MARGIN)
        outer_rect = outer.toAlignedRect()
        # The hole is rounded outwards: it may be a hair larger than the region, never smaller.
        hole = rect.adjusted(-FRAME_GAP, -FRAME_GAP, FRAME_GAP, FRAME_GAP)
        self._hole = hole.translated(-QPointF(outer_rect.topLeft())).toAlignedRect()
        if self.geometry() != outer_rect:
            self.setGeometry(outer_rect)
        self.setMask(QRegion(self.rect()).subtracted(QRegion(self._hole)))
        if not self.isVisible():
            self.show()
        self.update()

    def hide_frame(self) -> None:
        self._dragging = False
        self.hide()

    def _set_input_transparent(self, transparent: bool) -> None:
        if transparent == self._input_transparent:
            return
        self._input_transparent = transparent
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, transparent)
        if was_visible:
            self.show()  # changing window flags hides the window

    # -- painting ------------------------------------------------------------------------

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), _HIT_COLOR)
        color = _COLORS[self._state]
        outer = QRectF(self._hole).adjusted(
            -FRAME_BORDER, -FRAME_BORDER, FRAME_BORDER, FRAME_BORDER
        )
        painter.fillRect(outer, color)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        painter.fillRect(QRectF(self._hole), Qt.GlobalColor.transparent)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        if self._can_resize:
            self._paint_handles(painter, color)

    def _paint_handles(self, painter: QPainter, color: QColor) -> None:
        size = 8
        hole = self._hole
        xs = (hole.left(), hole.center().x(), hole.right())
        ys = (hole.top(), hole.center().y(), hole.bottom())
        painter.setPen(color.darker(140))
        painter.setBrush(Qt.GlobalColor.white)
        for i, x in enumerate(xs):
            for j, y in enumerate(ys):
                if (i, j) != (1, 1):
                    painter.drawRect(int(x - size / 2), int(y - size / 2), size, size)

    # -- mouse ---------------------------------------------------------------------------

    def _handle_at(self, x: float, y: float) -> ResizeHandle | None:
        return hit_test(x, y, self.width(), self.height())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._dragging and self.listener:
            delta = event.globalPosition() - self._press_global
            dpr = self.screen().devicePixelRatio()
            self.listener.on_drag_moved(round(delta.x() * dpr), round(delta.y() * dpr))
            return
        pos = event.position()
        if self._can_resize:
            handle = self._handle_at(pos.x(), pos.y())
            self.setCursor(
                QCursor(_RESIZE_CURSORS[handle]) if handle else QCursor(Qt.CursorShape.ArrowCursor)
            )
        elif self._can_move:
            self.setCursor(QCursor(Qt.CursorShape.SizeAllCursor))
        else:
            self.unsetCursor()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self.listener is None:
            return
        if self._can_resize:
            handle = self._handle_at(event.position().x(), event.position().y())
            if handle is None:
                return
            self.listener.on_resize_started(handle)
        elif self._can_move:
            self.listener.on_move_started()
        else:
            return
        self._press_global = event.globalPosition()
        self._dragging = True

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            if self.listener:
                self.listener.on_drag_finished()


class RegionFrameView:
    """Implements `IRegionFrameView`. (A facade: `QWidget.update` would clash with the
    presenter-facing `update`.)"""

    def __init__(self) -> None:
        self._window = _FrameWindow()

    def bind(self, listener: RegionFrameListener) -> None:
        self._window.listener = listener

    def update(
        self,
        region: Region | None,
        state: RecorderState,
        can_resize: bool,
        can_move: bool,
    ) -> None:
        if region is None:
            self._window.hide_frame()
        else:
            self._window.apply(region, state, can_resize, can_move)

    def bounds_for(self, region: Region) -> Region:
        return physical_bounds(screen_for_region(region))

    def primary_bounds(self) -> Region:
        return physical_bounds(QGuiApplication.primaryScreen())
