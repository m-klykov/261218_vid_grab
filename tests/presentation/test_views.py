from __future__ import annotations

import threading

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from vidgrab.domain.geometry import ResizeHandle
from vidgrab.domain.models import RecorderState, Region
from vidgrab.presentation.interfaces import SettingsForm
from vidgrab.presentation.views.main_window import MainWindow, bar_style
from vidgrab.presentation.views.metrics import FRAME_BORDER, FRAME_GAP, FRAME_MARGIN
from vidgrab.presentation.views.qt_dispatcher import QtDispatcher
from vidgrab.presentation.views.region_frame import _FrameWindow, hit_test
from vidgrab.presentation.views.region_selector import RegionSelectorView, _ScreenOverlay
from vidgrab.presentation.views.screen_mapping import physical_bounds
from vidgrab.presentation.views.settings_dialog import SettingsDialog
from vidgrab.presentation.views.theme import STATE_COLORS


class Recorder:
    """Records every call a view forwards."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[object, ...]]] = []

    def __getattr__(self, name: str) -> object:
        def call(*args: object) -> None:
            self.calls.append((name, args))

        return call


def test_dispatcher_runs_callable_from_foreign_thread_on_gui_thread(qtbot: QtBot) -> None:
    dispatcher = QtDispatcher()
    seen: list[threading.Thread] = []
    worker = threading.Thread(
        target=lambda: dispatcher.post(lambda: seen.append(threading.current_thread()))
    )
    worker.start()
    worker.join()
    qtbot.waitUntil(lambda: bool(seen), timeout=2000)
    assert seen[0] is threading.main_thread()


class HeaderListener(Recorder):
    def __init__(self, allow_close: bool = True) -> None:
        super().__init__()
        self.allow_close = allow_close

    def on_close_requested(self) -> bool:
        self.calls.append(("on_close_requested", ()))
        return self.allow_close

    def names(self) -> list[str]:
        return [name for name, _ in self.calls]


def make_window(qtbot: QtBot, listener: HeaderListener | None = None) -> MainWindow:
    window = MainWindow()
    qtbot.addWidget(window)
    if listener:
        window.bind(listener)  # type: ignore[arg-type]
    return window


def test_header_buttons_follow_state(qtbot: QtBot) -> None:
    w = make_window(qtbot)
    idle_only = (w._region_btn, w._settings_btn, w._minimize_btn, w._close_btn)

    w.set_state(RecorderState.IDLE, has_region=False)
    assert not w._record_btn.isEnabled() and not w._pause_btn.isEnabled()
    assert all(b.isEnabled() for b in idle_only)

    w.set_state(RecorderState.IDLE, has_region=True)
    assert w._record_btn.isEnabled()

    for state in (RecorderState.RECORDING, RecorderState.PAUSED):
        w.set_state(state, has_region=True)
        assert w._record_btn.isEnabled() and w._pause_btn.isEnabled()
        assert not any(b.isEnabled() for b in idle_only)  # no close/minimize while recording
        assert w._record_btn.toolTip() == "Stop recording"
    assert w._pause_btn.toolTip() == "Resume"


def test_play_button_needs_a_last_recording(qtbot: QtBot) -> None:
    w = make_window(qtbot)
    assert not w._play_btn.isEnabled()
    w.set_last_file_available(True)
    assert w._play_btn.isEnabled()
    assert w._folder_btn.isEnabled()  # the folder is always reachable


def test_header_forwards_clicks_to_listener(qtbot: QtBot) -> None:
    listener = HeaderListener()
    w = make_window(qtbot, listener)
    w.set_state(RecorderState.RECORDING, has_region=True)
    w.set_last_file_available(True)
    w._record_btn.click()
    w._pause_btn.click()
    w._play_btn.click()
    w._folder_btn.click()
    w.set_state(RecorderState.IDLE, has_region=True)
    w._region_btn.click()
    w._settings_btn.click()
    w._minimize_btn.click()
    assert listener.names() == [
        "on_start_stop",
        "on_pause_resume",
        "on_open_last",
        "on_open_folder",
        "on_select_region",
        "on_open_settings",
        "on_minimize",
    ]


def test_close_button_asks_the_presenter_and_can_be_vetoed(qtbot: QtBot) -> None:
    listener = HeaderListener(allow_close=False)
    w = make_window(qtbot, listener)
    w.show()
    w.close()
    assert w.isVisible()
    assert "on_closed" not in listener.names()

    listener.allow_close = True
    w.close()
    assert not w.isVisible()
    assert listener.names()[-2:] == ["on_close_requested", "on_closed"]


def test_header_reports_minimize_and_restore(qtbot: QtBot) -> None:
    listener = HeaderListener()
    w = make_window(qtbot, listener)
    w.show()
    w.showMinimized()
    qtbot.waitUntil(lambda: ("on_window_minimized_changed", (True,)) in listener.calls)
    w.showNormal()
    qtbot.waitUntil(lambda: ("on_window_minimized_changed", (False,)) in listener.calls)


def test_header_touches_the_frame_border_without_a_gap(qtbot: QtBot) -> None:
    w = make_window(qtbot)
    screen = QGuiApplication.primaryScreen()
    b = physical_bounds(screen)
    dpr = screen.devicePixelRatio()
    inset = FRAME_GAP + FRAME_BORDER  # where the frame's visible border starts

    middle = Region(b.x + 100, b.y + 300, 200, 100)
    w.place_near(middle)
    assert abs(w.x() - (middle.x / dpr - inset)) <= 1  # flush with the frame's left border
    assert abs(w.y() + w.height() - (middle.y / dpr - inset)) <= 1  # bottom edge = frame top
    assert w._attach == "above"

    top = Region(b.x + 100, b.y + 5, 200, 100)  # no room above: goes under the region
    w.place_near(top)
    assert abs(w.y() - ((top.y + top.height) / dpr + inset)) <= 1
    assert w._attach == "below"

    w.place_near(None)
    assert w._attach == "free"


def test_header_outline_uses_the_frame_colour_for_each_state(qtbot: QtBot) -> None:
    w = make_window(qtbot)
    for state in RecorderState:
        w.set_state(state, has_region=True)
        assert STATE_COLORS[state] in w._bar.styleSheet()
    assert STATE_COLORS[RecorderState.RECORDING] != STATE_COLORS[RecorderState.PAUSED]


def test_attached_header_has_no_outline_on_the_side_that_touches_the_frame() -> None:
    assert "border-bottom: none" in bar_style("#fff", "above")
    assert "border-top: none" not in bar_style("#fff", "above")
    assert "border-top: none" in bar_style("#fff", "below")
    assert "none" not in bar_style("#fff", "free")


def test_dragging_the_name_moves_the_region_when_anchored(qtbot: QtBot) -> None:
    listener = HeaderListener()
    w = make_window(qtbot, listener)
    b = physical_bounds(QGuiApplication.primaryScreen())
    w.place_near(Region(b.x + 100, b.y + 300, 200, 100))
    start = w.pos()
    dpr = w.screen().devicePixelRatio()

    w._drag_pressed(QPointF(50, 50))
    w._drag_moved(QPointF(70, 45))
    w._drag_released()

    assert listener.names() == ["on_move_started", "on_drag_moved", "on_drag_finished"]
    assert listener.calls[1][1] == (round(20 * dpr), round(-5 * dpr))
    assert w.pos() == start  # the presenter, not the view, decides where things go


def test_dragging_the_name_moves_only_the_bar_without_a_region(qtbot: QtBot) -> None:
    listener = HeaderListener()
    w = make_window(qtbot, listener)
    w.place_near(None)
    start = w.pos()
    w._drag_pressed(QPointF(50, 50))
    w._drag_moved(QPointF(80, 70))
    w._drag_released()
    assert w.pos() == start + QPoint(30, 20)
    assert listener.calls == []


class FrameListener(Recorder):
    def names(self) -> list[str]:
        return [name for name, _ in self.calls]


def make_frame(qtbot: QtBot, state: RecorderState, can_resize: bool, can_move: bool):  # type: ignore[no-untyped-def]
    window = _FrameWindow()
    qtbot.addWidget(window)
    listener = FrameListener()
    window.listener = listener  # type: ignore[assignment]
    b = physical_bounds(QGuiApplication.primaryScreen())
    window.apply(Region(b.x + 200, b.y + 150, 200, 100), state, can_resize, can_move)
    return window, listener


@pytest.mark.parametrize(
    "x,y,expected",
    [
        (2, 2, ResizeHandle.NW),
        (200, 2, ResizeHandle.N),
        (2, 60, ResizeHandle.W),
        (400, 60, ResizeHandle.E),
        (200, 400, ResizeHandle.S),
        (390, 5, ResizeHandle.NE),
        (3, 390, ResizeHandle.SW),
        (395, 395, ResizeHandle.SE),
        (200, 200, None),
    ],
)
def test_frame_hit_test(x: int, y: int, expected: ResizeHandle | None) -> None:
    assert hit_test(x, y, 400, 400) == expected


def test_frame_mask_keeps_the_captured_area_untouched(qtbot: QtBot) -> None:
    window, _ = make_frame(qtbot, RecorderState.IDLE, True, True)
    dpr = window.screen().devicePixelRatio()
    mask = window.mask()
    centre = window.rect().center()
    assert not mask.contains(centre)  # inside the region: click-through, not drawn
    # the whole captured area (and a safety gap around it) is outside the ring
    inner = QRect(FRAME_MARGIN, FRAME_MARGIN, int(200 / dpr), int(100 / dpr))
    assert not any(mask.contains(p) for p in (inner.topLeft(), inner.bottomRight()))
    assert mask.contains(QPoint(1, 1))  # the ring itself is solid
    assert window.width() >= inner.width() + 2 * FRAME_MARGIN - 1


def test_frame_ignores_input_only_while_recording(qtbot: QtBot) -> None:
    window, _ = make_frame(qtbot, RecorderState.IDLE, True, True)
    flag = Qt.WindowType.WindowTransparentForInput
    assert not window.windowFlags() & flag
    b = physical_bounds(QGuiApplication.primaryScreen())
    region = Region(b.x + 200, b.y + 150, 200, 100)
    window.apply(region, RecorderState.RECORDING, False, False)
    assert window.windowFlags() & flag
    window.apply(region, RecorderState.PAUSED, False, True)
    assert not window.windowFlags() & flag


def test_frame_resize_gesture_in_idle(qtbot: QtBot) -> None:
    window, listener = make_frame(qtbot, RecorderState.IDLE, True, True)
    QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=QPoint(2, window.height() // 2))
    QTest.mouseMove(window, QPoint(12, window.height() // 2))
    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=QPoint(12, window.height() // 2))
    assert listener.names() == ["on_resize_started", "on_drag_moved", "on_drag_finished"]
    assert listener.calls[0][1] == (ResizeHandle.W,)


def test_frame_moves_from_any_edge_while_paused(qtbot: QtBot) -> None:
    window, listener = make_frame(qtbot, RecorderState.PAUSED, False, True)
    QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=QPoint(2, window.height() // 2))
    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=QPoint(2, window.height() // 2))
    assert listener.names() == ["on_move_started", "on_drag_finished"]


def test_frame_gives_no_gestures_while_recording(qtbot: QtBot) -> None:
    window, listener = make_frame(qtbot, RecorderState.RECORDING, False, False)
    QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))
    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=QPoint(2, 2))
    assert listener.calls == []


def test_settings_dialog_roundtrips_form_and_routes_events(qtbot: QtBot) -> None:
    view = SettingsDialog()
    listener = Recorder()
    view.bind(listener)  # type: ignore[arg-type]
    form = SettingsForm(20, "C:/vids", "clip_{timestamp}", False, "<f1>", "<f2>")
    view.open(form)
    assert view.read_form() == form

    view.set_output_dir("D:/other")
    assert view.read_form().output_dir == "D:/other"

    view._dialog.reject()
    assert ("on_cancel", ()) in listener.calls
    listener.calls.clear()
    view.close()  # programmatic close must not echo on_cancel back
    assert listener.calls == []


def test_overlay_maps_between_local_and_physical_pixels(qtbot: QtBot) -> None:
    screen = QGuiApplication.primaryScreen()
    view = RegionSelectorView()
    overlay = _ScreenOverlay(view, screen)
    qtbot.addWidget(overlay)

    origin = screen.geometry().topLeft()
    dpr = screen.devicePixelRatio()
    x, y = overlay.to_physical(QPointF(10, 20))
    assert (x, y) == (round(origin.x() + 10 * dpr), round(origin.y() + 20 * dpr))

    rect = overlay._to_local_rect(Region(x, y, int(100 * dpr), int(50 * dpr)))
    assert (round(rect.x()), round(rect.y())) == (10, 20)
    assert (round(rect.width()), round(rect.height())) == (100, 50)


def test_overlay_clamps_drag_to_its_monitor(qtbot: QtBot) -> None:
    screen = QGuiApplication.primaryScreen()
    overlay = _ScreenOverlay(RegionSelectorView(), screen)
    qtbot.addWidget(overlay)
    inside = overlay.to_physical(QPointF(overlay.width() - 1, overlay.height() - 1))
    outside = overlay.to_physical(QPointF(overlay.width() + 500, overlay.height() + 500))
    assert inside == outside
