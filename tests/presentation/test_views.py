from __future__ import annotations

import threading

from PySide6.QtCore import QPointF
from PySide6.QtGui import QGuiApplication
from pytestqt.qtbot import QtBot

from vidgrab.domain.models import RecorderState, Region
from vidgrab.presentation.interfaces import SettingsForm
from vidgrab.presentation.views.main_window import MainWindow
from vidgrab.presentation.views.qt_dispatcher import QtDispatcher
from vidgrab.presentation.views.region_selector import RegionSelectorView, _ScreenOverlay
from vidgrab.presentation.views.settings_dialog import SettingsDialog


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


def test_main_window_buttons_follow_state(qtbot: QtBot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)

    window.set_state(RecorderState.IDLE, has_region=False)
    assert window._select_btn.isEnabled() and not window._start_btn.isEnabled()
    assert not window._pause_btn.isEnabled()

    window.set_state(RecorderState.IDLE, has_region=True)
    assert window._start_btn.isEnabled() and window._start_btn.text() == "Start"

    window.set_state(RecorderState.RECORDING, has_region=True)
    assert window._start_btn.text() == "Stop" and window._pause_btn.text() == "Pause"
    assert not window._select_btn.isEnabled() and not window._settings_btn.isEnabled()

    window.set_state(RecorderState.PAUSED, has_region=True)
    assert window._pause_btn.text() == "Resume"


def test_main_window_forwards_clicks_to_listener(qtbot: QtBot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    listener = Recorder()
    window.bind(listener)  # type: ignore[arg-type]
    window.set_state(RecorderState.IDLE, has_region=True)

    window._select_btn.click()
    window._start_btn.click()
    window._settings_btn.click()
    names = [name for name, _ in listener.calls]
    assert names[:3] == ["on_select_region", "on_start_stop", "on_open_settings"]


def test_main_window_close_notifies_listener(qtbot: QtBot) -> None:
    window = MainWindow()
    listener = Recorder()
    window.bind(listener)  # type: ignore[arg-type]
    window.show()
    window.close()
    assert ("on_close", ()) in listener.calls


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
