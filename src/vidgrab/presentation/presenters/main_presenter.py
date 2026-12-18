from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from vidgrab.domain.geometry import ResizeHandle, centered_region, move_region, resize_region
from vidgrab.domain.models import (
    FileOpenError,
    RecorderError,
    RecorderState,
    RecordingSettings,
    Region,
    SettingsError,
)
from vidgrab.domain.ports import FileOpener, HotkeyService, SettingsRepository
from vidgrab.presentation.interfaces import (
    IMainView,
    IRecorder,
    IRegionFrameView,
    RegionPicker,
    SettingsEditor,
    UiDispatcher,
)

log = logging.getLogger(__name__)

DEFAULT_REGION_SIZE = (640, 360)
"""Size of the region shown at start-up, so the frame is visible (and obviously
important) from the first second."""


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


@dataclass(frozen=True, slots=True)
class _Drag:
    """An in-progress move/resize gesture. `handle is None` means moving."""

    handle: ResizeHandle | None
    start: Region
    bounds: Region


class MainPresenter:
    """Application logic of the header bar and the region frame.

    Rules for the capture region:
      * IDLE      - can be resized (frame edges) and moved (frame grip / header name);
      * RECORDING - locked;
      * PAUSED    - can be moved only (the video has a fixed frame size).
    Implements the listeners of the main view, the region frame and the recorder;
    thread-crossing callbacks are routed through `UiDispatcher`.
    """

    def __init__(
        self,
        view: IMainView,
        frame: IRegionFrameView,
        recorder: IRecorder,
        settings_repo: SettingsRepository,
        hotkeys: HotkeyService,
        region_picker: RegionPicker,
        settings_editor: SettingsEditor,
        file_opener: FileOpener,
        ui: UiDispatcher,
    ) -> None:
        self._view = view
        self._frame = frame
        self._recorder = recorder
        self._settings_repo = settings_repo
        self._hotkeys = hotkeys
        self._region_picker = region_picker
        self._settings_editor = settings_editor
        self._file_opener = file_opener
        self._ui = ui

        self._settings = settings_repo.load()
        self._region: Region | None = centered_region(frame.primary_bounds(), *DEFAULT_REGION_SIZE)
        self._picking = False
        self._minimized = False
        self._drag: _Drag | None = None
        self._last_path: Path | None = None

        view.bind(self)
        frame.bind(self)
        recorder.add_listener(self)
        self._refresh_view()
        self._register_hotkeys()

    # -- recorder listener (any thread) --------------------------------------------------

    def on_state_changed(self, state: RecorderState) -> None:
        self._ui.post(self._refresh_view)

    def on_error(self, error: RecorderError) -> None:
        self._ui.post(lambda: self._handle_recorder_error(error))

    # -- header buttons (GUI thread) -----------------------------------------------------

    def on_select_region(self) -> None:
        if self._recorder.state is not RecorderState.IDLE or self._picking:
            return
        self._picking = True
        self._refresh_view()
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
        self._refresh_view()

    def on_open_settings(self) -> None:
        if self._recorder.state is not RecorderState.IDLE:
            return
        self._settings_editor.edit(self._settings, self._settings_saved)

    def on_open_last(self) -> None:
        if self._last_path is not None and self._open(self._last_path):
            self._get_out_of_the_way()

    def on_open_folder(self) -> None:
        if self._open(self._settings.output_dir):
            self._get_out_of_the_way()

    def on_minimize(self) -> None:
        if self._recorder.state is not RecorderState.IDLE:
            return
        self._minimized = True
        self._refresh_view()
        self._view.minimize()

    def on_window_minimized_changed(self, minimized: bool) -> None:
        if self._minimized != minimized:
            self._minimized = minimized
            self._refresh_view()

    def on_close_requested(self) -> bool:
        return self._recorder.state is RecorderState.IDLE

    def on_closed(self) -> None:
        self._hotkeys.stop()
        self._recorder.stop()
        self._frame.update(None, RecorderState.IDLE, can_resize=False, can_move=False)

    def on_tick(self) -> None:
        if self._recorder.state is not RecorderState.IDLE:
            self._view.set_elapsed_text(format_elapsed(self._recorder.elapsed_seconds))

    # -- drag gestures (header name and region frame) ------------------------------------

    def on_move_started(self) -> None:
        if self._region is not None and self._can_move():
            self._begin_drag(None, self._region)

    def on_resize_started(self, handle: ResizeHandle) -> None:
        if self._region is not None and self._can_resize():
            self._begin_drag(handle, self._region)

    def on_drag_moved(self, dx: int, dy: int) -> None:
        drag = self._drag
        if drag is None:
            return
        if drag.handle is None:
            if not self._can_move():
                self._drag = None
                return
            region = move_region(drag.start, dx, dy, drag.bounds)
            if self._recorder.state is RecorderState.PAUSED and not self._push_move(region):
                return
        else:
            if not self._can_resize():
                self._drag = None
                return
            region = resize_region(drag.start, drag.handle, dx, dy, drag.bounds)
        self._region = region
        self._refresh_view()

    def on_drag_finished(self) -> None:
        self._drag = None

    # -- hotkeys (pynput thread) ---------------------------------------------------------

    def _hotkey_start_stop(self) -> None:
        self._ui.post(self.on_start_stop)

    def _hotkey_pause_resume(self) -> None:
        self._ui.post(self.on_pause_resume)

    # -- internals -----------------------------------------------------------------------

    def _can_move(self) -> bool:
        return self._recorder.state in (RecorderState.IDLE, RecorderState.PAUSED)

    def _can_resize(self) -> bool:
        return self._recorder.state is RecorderState.IDLE and not self._picking

    def _begin_drag(self, handle: ResizeHandle | None, region: Region) -> None:
        self._drag = _Drag(handle, region, self._frame.bounds_for(region))

    def _push_move(self, region: Region) -> bool:
        try:
            self._recorder.move_region(region.x, region.y)
        except RecorderError as exc:  # e.g. resumed by hotkey in the middle of a drag
            log.warning("Region move rejected: %s", exc)
            self._drag = None
            return False
        return True

    def _start(self) -> None:
        if self._region is None:
            self._view.show_error("Select a region to record first.")
            return
        try:
            path = self._recorder.start(self._region, self._settings)
        except RecorderError as exc:
            self._view.show_error(str(exc))
            return
        if self._minimized:  # started by a hotkey while the bar was minimized
            self._minimized = False
            self._view.restore()
        self._view.set_status(f"Recording to {path}")
        self._refresh_view()

    def _stop(self) -> None:
        path = self._recorder.stop()
        self._drag = None
        if path is not None:
            self._last_path = path
            self._view.set_status(f"Saved: {path}")
        # The timer keeps showing the length of the recording that just ended.
        self._view.set_elapsed_text(format_elapsed(self._recorder.elapsed_seconds))
        self._refresh_view()

    def _open(self, path: Path) -> bool:
        try:
            self._file_opener.open_path(path)
        except FileOpenError as exc:
            self._view.show_error(str(exc))
            return False
        return True

    def _get_out_of_the_way(self) -> None:
        """Minimize the bar and the frame so they do not cover the player or the folder.
        Not possible while recording (the same rule as for the minimize button)."""
        self.on_minimize()

    def _region_selected(self, region: Region) -> None:
        self._picking = False
        self._region = region.with_even_size()
        self._refresh_view()

    def _region_cancelled(self) -> None:
        self._picking = False
        self._refresh_view()

    def _settings_saved(self, settings: RecordingSettings) -> None:
        self._settings = settings
        try:
            self._settings_repo.save(settings)
        except SettingsError as exc:
            self._view.show_error(str(exc))
        self._register_hotkeys()
        self._refresh_view()

    def _handle_recorder_error(self, error: RecorderError) -> None:
        self._drag = None
        if self._minimized:
            self._minimized = False
            self._view.restore()
        self._view.show_error(str(error))
        self._refresh_view()

    def _register_hotkeys(self) -> None:
        try:
            self._hotkeys.start(
                self._settings.hotkeys, self._hotkey_start_stop, self._hotkey_pause_resume
            )
        except SettingsError as exc:
            log.warning("Hotkeys unavailable: %s", exc)
            self._view.show_error(str(exc))

    def _refresh_view(self) -> None:
        state = self._recorder.state
        region = self._region
        self._view.set_state(state, has_region=region is not None)
        self._view.set_region_text(format_region(region) if region else "No region selected")
        self._view.set_hotkey_hint(format_hotkeys(self._settings))
        self._view.set_last_file_available(self._last_path is not None)
        self._view.place_near(region)
        outline = None if self._minimized or self._picking else region
        self._frame.update(outline, state, can_resize=self._can_resize(), can_move=self._can_move())
