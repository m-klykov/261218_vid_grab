from __future__ import annotations

import logging

from vidgrab.domain.models import (
    RecorderError,
    RecorderState,
    RecordingSettings,
    Region,
    SettingsError,
)
from vidgrab.domain.ports import HotkeyService, SettingsRepository
from vidgrab.presentation.interfaces import (
    IMainView,
    IRecorder,
    RegionPicker,
    SettingsEditor,
    UiDispatcher,
)

log = logging.getLogger(__name__)


def format_elapsed(seconds: float) -> str:
    total = int(seconds)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def format_region(region: Region) -> str:
    return f"{region.width}×{region.height} at ({region.x}, {region.y})"


def format_hotkeys(settings: RecordingSettings) -> str:
    hk = settings.hotkeys
    return f"Start/Stop: {hk.start_stop}   Pause/Resume: {hk.pause_resume}"


class MainPresenter:
    """Application logic of the main window. Implements `MainViewListener` and
    the recorder's listener; thread-crossing callbacks are routed through `UiDispatcher`."""

    def __init__(
        self,
        view: IMainView,
        recorder: IRecorder,
        settings_repo: SettingsRepository,
        hotkeys: HotkeyService,
        region_picker: RegionPicker,
        settings_editor: SettingsEditor,
        ui: UiDispatcher,
    ) -> None:
        self._view = view
        self._recorder = recorder
        self._settings_repo = settings_repo
        self._hotkeys = hotkeys
        self._region_picker = region_picker
        self._settings_editor = settings_editor
        self._ui = ui

        self._settings = settings_repo.load()
        self._region: Region | None = None
        self._picking = False

        view.bind(self)
        recorder.add_listener(self)
        self._refresh_view()
        self._register_hotkeys()

    # -- recorder listener (any thread) --------------------------------------------------

    def on_state_changed(self, state: RecorderState) -> None:
        self._ui.post(self._refresh_view)

    def on_error(self, error: RecorderError) -> None:
        self._ui.post(lambda: self._handle_recorder_error(error))

    # -- view events (GUI thread) --------------------------------------------------------

    def on_select_region(self) -> None:
        if self._recorder.state is not RecorderState.IDLE or self._picking:
            return
        self._picking = True
        self._view.minimize()
        self._region_picker.pick(self._region_selected, self._region_cancelled)

    def on_start_stop(self) -> None:
        if self._recorder.state is RecorderState.IDLE:
            self._start()
        else:
            self._stop()

    def on_pause_resume(self) -> None:
        state = self._recorder.state
        if state is RecorderState.RECORDING:
            self._recorder.pause()
        elif state is RecorderState.PAUSED:
            self._recorder.resume()

    def on_open_settings(self) -> None:
        if self._recorder.state is not RecorderState.IDLE:
            return
        self._settings_editor.edit(self._settings, self._settings_saved)

    def on_tick(self) -> None:
        if self._recorder.state is not RecorderState.IDLE:
            self._view.set_elapsed_text(format_elapsed(self._recorder.elapsed_seconds))

    def on_close(self) -> None:
        self._hotkeys.stop()
        self._recorder.stop()

    # -- hotkeys (pynput thread) ---------------------------------------------------------

    def _hotkey_start_stop(self) -> None:
        self._ui.post(self.on_start_stop)

    def _hotkey_pause_resume(self) -> None:
        self._ui.post(self.on_pause_resume)

    # -- internals -----------------------------------------------------------------------

    def _start(self) -> None:
        if self._region is None:
            self._view.show_error("Select a region to record first.")
            return
        try:
            path = self._recorder.start(self._region, self._settings)
        except RecorderError as exc:
            self._view.show_error(str(exc))
            return
        self._view.set_status(f"Recording to {path}")
        self._view.minimize()

    def _stop(self) -> None:
        path = self._recorder.stop()
        self._view.restore()
        self._view.set_elapsed_text(format_elapsed(0))
        if path is not None:
            self._view.set_status(f"Saved: {path}")

    def _region_selected(self, region: Region) -> None:
        self._picking = False
        self._region = region
        self._view.restore()
        self._refresh_view()

    def _region_cancelled(self) -> None:
        self._picking = False
        self._view.restore()

    def _settings_saved(self, settings: RecordingSettings) -> None:
        self._settings = settings
        try:
            self._settings_repo.save(settings)
        except SettingsError as exc:
            self._view.show_error(str(exc))
        self._register_hotkeys()
        self._refresh_view()

    def _handle_recorder_error(self, error: RecorderError) -> None:
        self._view.restore()
        self._view.set_elapsed_text(format_elapsed(0))
        self._view.show_error(str(error))

    def _register_hotkeys(self) -> None:
        try:
            self._hotkeys.start(
                self._settings.hotkeys, self._hotkey_start_stop, self._hotkey_pause_resume
            )
        except SettingsError as exc:
            log.warning("Hotkeys unavailable: %s", exc)
            self._view.show_error(str(exc))

    def _refresh_view(self) -> None:
        self._view.set_state(self._recorder.state, has_region=self._region is not None)
        self._view.set_region_text(
            format_region(self._region) if self._region else "No region selected"
        )
        self._view.set_hotkey_hint(format_hotkeys(self._settings))
