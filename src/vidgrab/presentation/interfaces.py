"""Contracts between Presenters and Views (MVP, Passive View).

Views implement the `I*View` protocols and forward user actions to the listener
registered with `bind`. Presenters never import Qt.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from vidgrab.domain.geometry import ResizeHandle
from vidgrab.domain.models import RecorderState, RecordingSettings, Region

if TYPE_CHECKING:
    from vidgrab.application.recorder import RecorderListener


class UiDispatcher(Protocol):
    def post(self, fn: Callable[[], None]) -> None:
        """Run `fn` on the GUI thread. Safe to call from any thread."""


class IRecorder(Protocol):
    """What the presenters need from the recording use case (`RecorderService`)."""

    @property
    def state(self) -> RecorderState: ...

    @property
    def elapsed_seconds(self) -> float: ...

    def add_listener(self, listener: RecorderListener) -> None: ...
    def start(self, region: Region, settings: RecordingSettings) -> Path: ...
    def pause(self) -> None: ...
    def resume(self) -> None: ...
    def move_region(self, x: int, y: int) -> None: ...
    def stop(self) -> Path | None: ...


# -- drag gestures (shared by the header and the region frame) -----------------------------


class DragListener(Protocol):
    """A gesture is: started -> moved* -> finished. `dx`/`dy` are cumulative physical
    pixels since the gesture started."""

    def on_move_started(self) -> None: ...
    def on_drag_moved(self, dx: int, dy: int) -> None: ...
    def on_drag_finished(self) -> None: ...


# -- main window (the header bar) --------------------------------------------------------


class MainViewListener(DragListener, Protocol):
    def on_select_region(self) -> None: ...
    def on_start_stop(self) -> None: ...
    def on_pause_resume(self) -> None: ...
    def on_open_settings(self) -> None: ...
    def on_open_last(self) -> None: ...
    def on_open_folder(self) -> None: ...
    def on_minimize(self) -> None: ...
    def on_window_minimized_changed(self, minimized: bool) -> None: ...
    def on_close_requested(self) -> bool:
        """Return False to veto closing the window."""

    def on_closed(self) -> None: ...
    def on_tick(self) -> None: ...


class IMainView(Protocol):
    def bind(self, listener: MainViewListener) -> None: ...
    def set_state(self, state: RecorderState, has_region: bool) -> None: ...
    def set_region_text(self, text: str) -> None: ...
    def set_elapsed_text(self, text: str) -> None: ...
    def set_hotkey_hint(self, text: str) -> None: ...
    def set_status(self, text: str) -> None: ...
    def set_last_file_available(self, available: bool) -> None: ...
    def place_near(self, region: Region | None) -> None:
        """Anchor the bar next to `region`; with None the bar is free to be dragged."""

    def show_error(self, message: str) -> None: ...
    def minimize(self) -> None: ...
    def restore(self) -> None: ...


# -- region frame (outline of the capture area) ------------------------------------------


class RegionFrameListener(DragListener, Protocol):
    def on_resize_started(self, handle: ResizeHandle) -> None: ...


class IRegionFrameView(Protocol):
    def bind(self, listener: RegionFrameListener) -> None: ...
    def update(
        self,
        region: Region | None,
        state: RecorderState,
        can_resize: bool,
        can_move: bool,
    ) -> None:
        """Show the outline around `region` (hide it for None). The outline is drawn
        outside `region` so it never ends up in the recording."""

    def bounds_for(self, region: Region) -> Region:
        """Physical bounds of the monitor `region` lives on."""

    def primary_bounds(self) -> Region:
        """Physical bounds of the primary monitor."""


# -- region selection --------------------------------------------------------------------


class RegionSelectorListener(Protocol):
    """Coordinates are physical pixels of the virtual desktop."""

    def on_press(self, x: int, y: int) -> None: ...
    def on_move(self, x: int, y: int) -> None: ...
    def on_release(self, x: int, y: int) -> None: ...
    def on_cancel(self) -> None: ...


class IRegionSelectorView(Protocol):
    def bind(self, listener: RegionSelectorListener) -> None: ...
    def open(self) -> None:
        """Show the full-screen overlay on every monitor."""

    def close(self) -> None: ...
    def show_selection(self, region: Region | None) -> None: ...


class RegionPicker(Protocol):
    def pick(
        self, on_selected: Callable[[Region], None], on_cancelled: Callable[[], None]
    ) -> None: ...


# -- settings dialog ---------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SettingsForm:
    """Raw values as the user typed them; the presenter validates and converts."""

    fps: int
    output_dir: str
    filename_template: str
    record_cursor: bool
    hotkey_start_stop: str
    hotkey_pause_resume: str


class SettingsViewListener(Protocol):
    def on_browse(self) -> None: ...
    def on_accept(self) -> None: ...
    def on_cancel(self) -> None: ...


class ISettingsView(Protocol):
    def bind(self, listener: SettingsViewListener) -> None: ...
    def open(self, form: SettingsForm) -> None: ...
    def read_form(self) -> SettingsForm: ...
    def set_output_dir(self, path: str) -> None: ...
    def choose_directory(self, initial: str) -> str | None: ...
    def show_error(self, message: str) -> None: ...
    def close(self) -> None: ...


class SettingsEditor(Protocol):
    def edit(
        self, current: RecordingSettings, on_saved: Callable[[RecordingSettings], None]
    ) -> None: ...
