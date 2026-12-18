"""Composition root: the only place that knows every concrete class."""

from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication

from vidgrab.application.recorder import RecorderService
from vidgrab.infrastructure.ffmpeg_writer import FfmpegVideoWriter
from vidgrab.infrastructure.json_settings import JsonSettingsRepository
from vidgrab.infrastructure.mss_capturer import MssScreenCapturer
from vidgrab.infrastructure.pynput_hotkeys import PynputHotkeyService
from vidgrab.infrastructure.win_cursor import WinCursorOverlay
from vidgrab.infrastructure.windows_file_opener import WindowsFileOpener
from vidgrab.presentation.presenters.main_presenter import MainPresenter
from vidgrab.presentation.presenters.region_presenter import RegionPresenter
from vidgrab.presentation.presenters.settings_presenter import SettingsPresenter
from vidgrab.presentation.views.main_window import MainWindow
from vidgrab.presentation.views.qt_dispatcher import QtDispatcher
from vidgrab.presentation.views.region_frame import RegionFrameView
from vidgrab.presentation.views.region_selector import RegionSelectorView
from vidgrab.presentation.views.settings_dialog import SettingsDialog


def run() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    # Qt 6 makes the process per-monitor DPI aware, so Qt, GetCursorInfo and mss all
    # speak physical pixels.
    app = QApplication(sys.argv)

    dispatcher = QtDispatcher()
    window = MainWindow()

    recorder = RecorderService(MssScreenCapturer(), FfmpegVideoWriter(), WinCursorOverlay())
    region_presenter = RegionPresenter(RegionSelectorView())
    settings_presenter = SettingsPresenter(SettingsDialog(window))

    presenter = MainPresenter(
        view=window,
        frame=RegionFrameView(),
        recorder=recorder,
        settings_repo=JsonSettingsRepository(),
        hotkeys=PynputHotkeyService(),
        region_picker=region_presenter,
        settings_editor=settings_presenter,
        file_opener=WindowsFileOpener(),
        ui=dispatcher,
    )
    app.aboutToQuit.connect(presenter.on_closed)

    window.show()
    return app.exec()
