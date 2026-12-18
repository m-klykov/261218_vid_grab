from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QGuiApplication, QMouseEvent, QShowEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QToolButton,
    QWidget,
)

from vidgrab.domain.models import RecorderState, Region
from vidgrab.presentation.interfaces import MainViewListener
from vidgrab.presentation.views import win32
from vidgrab.presentation.views.icons import RED, make_icon
from vidgrab.presentation.views.metrics import FRAME_BORDER, FRAME_GAP, HEADER_BORDER
from vidgrab.presentation.views.screen_mapping import screen_for_region, to_global_logical_rect
from vidgrab.presentation.views.theme import STATE_COLORS

_TICK_MS = 200
_BAR_HEIGHT = 34
_BUTTON = 28

_STYLE = """
QLabel { color: #e8eaed; }
#title { font-weight: 600; padding: 0 6px; }
#timer { font-family: Consolas, monospace; min-width: 48px; }
QToolButton { border: none; border-radius: 4px; background: transparent; }
QToolButton:hover:enabled { background: #3c4043; }
QToolButton:pressed:enabled { background: #4a4d51; }
"""

_RADIUS = 6


def bar_style(color: str, attach: str) -> str:
    """Outline of the bar in the frame's colour. When the bar is attached to the frame,
    the side that touches it has no outline of its own: the frame's border continues it."""
    rules = [
        "background: #202124;",
        f"border: {HEADER_BORDER}px solid {color};",
        f"border-radius: {_RADIUS}px;",
    ]
    if attach == "above":
        rules += ["border-bottom: none;", "border-bottom-left-radius: 0;"]
        rules += ["border-bottom-right-radius: 0;"]
    elif attach == "below":
        rules += ["border-top: none;", "border-top-left-radius: 0;", "border-top-right-radius: 0;"]
    return "#bar { " + " ".join(rules) + " }"


_TIMER_COLORS = {
    RecorderState.IDLE: "#e8eaed",
    RecorderState.RECORDING: "#ff5252",
    RecorderState.PAUSED: "#fbc02d",
}


class _DragHandle(QLabel):
    """The application name: dragging it moves the capture region (and the bar with it)."""

    pressed = Signal(QPointF)
    moved = Signal(QPointF)
    released = Signal()

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.setCursor(Qt.CursorShape.SizeAllCursor)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.pressed.emit(event.globalPosition())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.moved.emit(event.globalPosition())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.released.emit()


class MainWindow(QWidget):
    """The one-line header bar. Passive view: renders what the presenter says and
    forwards user actions. It is excluded from screen capture."""

    def __init__(self) -> None:
        super().__init__(
            None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setWindowTitle("Vidgrab")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(_STYLE)
        self._listener: MainViewListener | None = None
        self._anchored = False
        self._press_global = QPointF()
        self._press_window_pos = self.pos()
        self._excluded = False
        self._state = RecorderState.IDLE
        self._attach = "free"  # "above" / "below" the frame, or "free"

        self._title = _DragHandle("Vidgrab")
        self._title.setObjectName("title")
        self._timer_label = QLabel("00:00")
        self._timer_label.setObjectName("timer")

        self._record_btn = self._button("record", "Start recording")
        self._pause_btn = self._button("pause", "Pause")
        self._play_btn = self._button("play_last", "Open the last recording")
        self._folder_btn = self._button("folder", "Open the recordings folder")
        self._region_btn = self._button("region", "Select region…")
        self._settings_btn = self._button("settings", "Settings…")
        self._minimize_btn = self._button("minimize", "Hide until restored from the task bar")
        self._close_btn = self._button("close", "Close")

        bar = QWidget(self)
        bar.setObjectName("bar")
        self._bar = bar
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row = QHBoxLayout(bar)
        row.setContentsMargins(6, 2, 4, 2)
        row.setSpacing(2)
        row.addWidget(self._title)
        row.addWidget(self._timer_label)
        row.addSpacing(6)
        for button in (
            self._record_btn,
            self._pause_btn,
            self._play_btn,
            self._folder_btn,
            self._region_btn,
            self._settings_btn,
            self._minimize_btn,
            self._close_btn,
        ):
            row.addWidget(button)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(bar)
        self.setFixedSize(self.sizeHint().width(), _BAR_HEIGHT)

        self._record_btn.clicked.connect(lambda: self._listener and self._listener.on_start_stop())
        self._pause_btn.clicked.connect(lambda: self._listener and self._listener.on_pause_resume())
        self._play_btn.clicked.connect(lambda: self._listener and self._listener.on_open_last())
        self._folder_btn.clicked.connect(lambda: self._listener and self._listener.on_open_folder())
        self._region_btn.clicked.connect(
            lambda: self._listener and self._listener.on_select_region()
        )
        self._settings_btn.clicked.connect(
            lambda: self._listener and self._listener.on_open_settings()
        )
        self._minimize_btn.clicked.connect(lambda: self._listener and self._listener.on_minimize())
        self._close_btn.clicked.connect(self.close)
        self._title.pressed.connect(self._drag_pressed)
        self._title.moved.connect(self._drag_moved)
        self._title.released.connect(self._drag_released)

        self._tick = QTimer(self)
        self._tick.setInterval(_TICK_MS)
        self._tick.timeout.connect(lambda: self._listener and self._listener.on_tick())
        self._tick.start()

        self.set_state(RecorderState.IDLE, has_region=False)
        self.set_last_file_available(False)
        self._move_to_default_position()

    @staticmethod
    def _button(icon_name: str, tooltip: str) -> QToolButton:
        button = QToolButton()
        button.setIcon(make_icon(icon_name))
        button.setIconSize(QSize(18, 18))
        button.setFixedSize(_BUTTON, _BUTTON)
        button.setToolTip(tooltip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    # -- IMainView -----------------------------------------------------------------------

    def bind(self, listener: MainViewListener) -> None:
        self._listener = listener

    def set_state(self, state: RecorderState, has_region: bool) -> None:
        idle = state is RecorderState.IDLE
        self._record_btn.setEnabled(has_region or not idle)
        self._record_btn.setIcon(
            make_icon("record" if idle else "stop", RED if idle else "#e8eaed")
        )
        self._record_btn.setToolTip("Start recording" if idle else "Stop recording")
        self._pause_btn.setEnabled(not idle)
        paused = state is RecorderState.PAUSED
        self._pause_btn.setIcon(make_icon("resume" if paused else "pause"))
        self._pause_btn.setToolTip("Resume" if paused else "Pause")
        for button in (self._region_btn, self._settings_btn, self._minimize_btn, self._close_btn):
            button.setEnabled(idle)
        self._timer_label.setStyleSheet(f"color: {_TIMER_COLORS[state]};")
        self._state = state
        self._refresh_bar_style()

    def set_region_text(self, text: str) -> None:
        self._region_btn.setToolTip(f"Select region… ({text})")

    def set_elapsed_text(self, text: str) -> None:
        self._timer_label.setText(text)

    def set_hotkey_hint(self, text: str) -> None:
        self._title.setToolTip(f"Drag to move the capture region\n{text}")

    def set_status(self, text: str) -> None:
        self._timer_label.setToolTip(text)

    def set_last_file_available(self, available: bool) -> None:
        self._play_btn.setEnabled(available)

    def _refresh_bar_style(self) -> None:
        self._bar.setStyleSheet(bar_style(STATE_COLORS[self._state], self._attach))

    def place_near(self, region: Region | None) -> None:
        self._anchored = region is not None
        if region is None:
            self._set_attach("free")
            return
        screen = screen_for_region(region)
        rect = to_global_logical_rect(screen, region)
        area = screen.geometry()
        width, height = self.width(), self.height()
        inset = FRAME_GAP + FRAME_BORDER  # the bar touches the frame's visible border
        x = min(max(round(rect.left() - inset), area.left()), area.right() - width + 1)
        above = round(rect.top() - inset) - height
        below = round(rect.bottom() + inset)
        if above >= area.top():
            y, attach = above, "above"
        elif below + height <= area.bottom() + 1:
            y, attach = below, "below"
        else:  # no room outside the region: overlap it (the bar is not captured anyway)
            y, attach = round(rect.top()) + 4, "free"
        self._set_attach(attach)
        self.move(x, y)

    def _set_attach(self, attach: str) -> None:
        if attach != self._attach:
            self._attach = attach
            self._refresh_bar_style()

    def show_error(self, message: str) -> None:
        QMessageBox.warning(self, "Vidgrab", message)

    def minimize(self) -> None:
        self.showMinimized()

    def restore(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    # -- dragging by the application name ------------------------------------------------

    def _drag_pressed(self, global_pos: QPointF) -> None:
        self._press_global = global_pos
        self._press_window_pos = self.pos()
        if self._anchored and self._listener:
            self._listener.on_move_started()

    def _drag_moved(self, global_pos: QPointF) -> None:
        delta = global_pos - self._press_global
        if not self._anchored:  # nothing to carry along: the bar moves alone
            self.move(self._press_window_pos + delta.toPoint())
        elif self._listener:
            dpr = self.screen().devicePixelRatio()
            self._listener.on_drag_moved(round(delta.x() * dpr), round(delta.y() * dpr))

    def _drag_released(self) -> None:
        if self._anchored and self._listener:
            self._listener.on_drag_finished()

    def _move_to_default_position(self) -> None:
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.top() + 40)

    # -- Qt ------------------------------------------------------------------------------

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._excluded:
            self._excluded = win32.exclude_from_capture(int(self.winId()))

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and self._listener:
            self._listener.on_window_minimized_changed(self.isMinimized())

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self._listener and not self._listener.on_close_requested():
            event.ignore()
            return
        event.accept()
        if self._listener:
            self._listener.on_closed()
