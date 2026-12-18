from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

from vidgrab.application.recorder import RecorderListener
from vidgrab.domain.geometry import ResizeHandle
from vidgrab.domain.models import (
    FileOpenError,
    Hotkeys,
    RecorderError,
    RecorderState,
    RecordingSettings,
    Region,
    SettingsError,
)
from vidgrab.presentation.presenters.main_presenter import MainPresenter, format_elapsed

SCREEN = Region(0, 0, 1920, 1080)
REGION = Region(100, 200, 300, 200)
DEFAULT_REGION = Region(640, 360, 640, 360)  # 640x360 centred on SCREEN

# -- fakes ---------------------------------------------------------------------------------


class SyncUi:
    def post(self, fn: Callable[[], None]) -> None:
        fn()


class FakeMainView:
    def __init__(self) -> None:
        self.state: RecorderState | None = None
        self.has_region = False
        self.region_text = ""
        self.elapsed = ""
        self.hint = ""
        self.status = ""
        self.last_file_available = False
        self.anchor: Region | None = None
        self.errors: list[str] = []
        self.minimized = 0
        self.restored = 0

    def bind(self, listener: object) -> None:
        self.listener = listener

    def set_state(self, state: RecorderState, has_region: bool) -> None:
        self.state, self.has_region = state, has_region

    def set_region_text(self, text: str) -> None:
        self.region_text = text

    def set_elapsed_text(self, text: str) -> None:
        self.elapsed = text

    def set_hotkey_hint(self, text: str) -> None:
        self.hint = text

    def set_status(self, text: str) -> None:
        self.status = text

    def set_last_file_available(self, available: bool) -> None:
        self.last_file_available = available

    def place_near(self, region: Region | None) -> None:
        self.anchor = region

    def show_error(self, message: str) -> None:
        self.errors.append(message)

    def minimize(self) -> None:
        self.minimized += 1

    def restore(self) -> None:
        self.restored += 1


@dataclass
class FrameCall:
    region: Region | None
    state: RecorderState
    can_resize: bool
    can_move: bool


class FakeFrame:
    def __init__(self) -> None:
        self.last: FrameCall | None = None

    def bind(self, listener: object) -> None:
        self.listener = listener

    def update(
        self, region: Region | None, state: RecorderState, can_resize: bool, can_move: bool
    ) -> None:
        self.last = FrameCall(region, state, can_resize, can_move)

    def bounds_for(self, region: Region) -> Region:
        return SCREEN

    def primary_bounds(self) -> Region:
        return SCREEN


class FakeRecorder:
    def __init__(self) -> None:
        self.state = RecorderState.IDLE
        self.elapsed_seconds = 0.0
        self.listeners: list[RecorderListener] = []
        self.start_error: RecorderError | None = None
        self.started_with: tuple[Region, RecordingSettings] | None = None
        self.moves: list[tuple[int, int]] = []

    def add_listener(self, listener: RecorderListener) -> None:
        self.listeners.append(listener)

    def start(self, region: Region, settings: RecordingSettings) -> Path:
        if self.start_error:
            raise self.start_error
        self.started_with = (region, settings)
        self.state = RecorderState.RECORDING
        return Path("out.mp4")

    def pause(self) -> None:
        self.state = RecorderState.PAUSED

    def resume(self) -> None:
        self.state = RecorderState.RECORDING

    def move_region(self, x: int, y: int) -> None:
        if self.state is not RecorderState.PAUSED:
            raise RecorderError("not paused")
        self.moves.append((x, y))

    def stop(self) -> Path | None:
        if self.state is RecorderState.IDLE:
            return None
        self.state = RecorderState.IDLE
        self.elapsed_seconds = 83.0
        return Path("out.mp4")


class FakeRepo:
    def __init__(self) -> None:
        self.settings = RecordingSettings(output_dir=Path("videos"))
        self.saved: list[RecordingSettings] = []

    def load(self) -> RecordingSettings:
        return self.settings

    def save(self, settings: RecordingSettings) -> None:
        self.saved.append(settings)


class FakeHotkeys:
    def __init__(self) -> None:
        self.starts = 0
        self.stopped = False
        self.on_start_stop: Callable[[], None] | None = None
        self.on_pause_resume: Callable[[], None] | None = None
        self.error: SettingsError | None = None

    def start(
        self,
        hotkeys: Hotkeys,
        on_start_stop: Callable[[], None],
        on_pause_resume: Callable[[], None],
    ) -> None:
        if self.error:
            raise self.error
        self.starts += 1
        self.on_start_stop, self.on_pause_resume = on_start_stop, on_pause_resume

    def stop(self) -> None:
        self.stopped = True


class FakePicker:
    def __init__(self) -> None:
        self.on_selected: Callable[[Region], None] | None = None
        self.on_cancelled: Callable[[], None] | None = None

    def pick(self, on_selected: Callable[[Region], None], on_cancelled: Callable[[], None]) -> None:
        self.on_selected, self.on_cancelled = on_selected, on_cancelled


class FakeEditor:
    def __init__(self) -> None:
        self.on_saved: Callable[[RecordingSettings], None] | None = None

    def edit(
        self, current: RecordingSettings, on_saved: Callable[[RecordingSettings], None]
    ) -> None:
        self.on_saved = on_saved


class FakeOpener:
    def __init__(self) -> None:
        self.opened: list[Path] = []
        self.error: FileOpenError | None = None

    def open_path(self, path: Path) -> None:
        if self.error:
            raise self.error
        self.opened.append(path)


class Env:
    def __init__(self, hotkey_error: SettingsError | None = None) -> None:
        self.view = FakeMainView()
        self.frame = FakeFrame()
        self.recorder = FakeRecorder()
        self.repo = FakeRepo()
        self.hotkeys = FakeHotkeys()
        self.hotkeys.error = hotkey_error
        self.picker = FakePicker()
        self.editor = FakeEditor()
        self.opener = FakeOpener()
        self.presenter = MainPresenter(
            self.view,
            self.frame,
            self.recorder,
            self.repo,
            self.hotkeys,
            self.picker,
            self.editor,
            self.opener,
            SyncUi(),
        )

    def select_region(self, region: Region = REGION) -> None:
        self.presenter.on_select_region()
        assert self.picker.on_selected is not None
        self.picker.on_selected(region)

    def start_recording(self) -> None:
        self.select_region()
        self.presenter.on_start_stop()

    @property
    def frame_region(self) -> Region | None:
        assert self.frame.last is not None
        return self.frame.last.region


@pytest.fixture
def env() -> Env:
    return Env()


# -- initial state, region selection ------------------------------------------------------


def test_initial_state_shows_a_default_region_so_the_frame_is_visible(env: Env) -> None:
    assert env.view.state is RecorderState.IDLE
    assert env.frame_region == DEFAULT_REGION
    assert env.view.anchor == DEFAULT_REGION  # the header is attached to it from the start
    assert env.view.has_region
    assert env.view.region_text == "640×360 at (640, 360)"
    assert "<f9>" in env.view.hint
    assert not env.view.last_file_available
    assert env.hotkeys.starts == 1


def test_can_record_the_default_region_without_selecting_one(env: Env) -> None:
    env.presenter.on_start_stop()
    assert env.recorder.started_with is not None
    assert env.recorder.started_with[0] == DEFAULT_REGION


def test_selected_region_is_shown_in_frame_and_header_is_anchored(env: Env) -> None:
    env.select_region()
    assert env.frame_region == REGION
    assert env.view.anchor == REGION
    assert env.view.region_text == "300×200 at (100, 200)"
    assert env.view.has_region


def test_selected_region_is_trimmed_to_even_size(env: Env) -> None:
    env.select_region(Region(10, 20, 301, 201))
    assert env.frame_region == Region(10, 20, 300, 200)


def test_frame_is_hidden_while_picking_and_back_after_cancel(env: Env) -> None:
    env.select_region()
    env.presenter.on_select_region()
    assert env.frame_region is None
    assert env.picker.on_cancelled is not None
    env.picker.on_cancelled()
    assert env.frame_region == REGION


def test_window_is_not_minimized_by_picking_or_recording(env: Env) -> None:
    env.start_recording()
    assert env.view.minimized == 0


# -- frame mode follows the recorder state --------------------------------------------------


def test_frame_interaction_per_state(env: Env) -> None:
    env.select_region()
    assert env.frame.last == FrameCall(REGION, RecorderState.IDLE, True, True)

    env.presenter.on_start_stop()
    assert env.frame.last == FrameCall(REGION, RecorderState.RECORDING, False, False)

    env.presenter.on_pause_resume()
    assert env.frame.last == FrameCall(REGION, RecorderState.PAUSED, False, True)

    env.presenter.on_pause_resume()
    assert env.frame.last == FrameCall(REGION, RecorderState.RECORDING, False, False)

    env.presenter.on_start_stop()
    assert env.frame.last == FrameCall(REGION, RecorderState.IDLE, True, True)


def test_recorder_notification_refreshes_frame(env: Env) -> None:
    env.select_region()
    env.recorder.state = RecorderState.PAUSED
    env.presenter.on_state_changed(RecorderState.PAUSED)
    assert env.frame.last is not None and env.frame.last.state is RecorderState.PAUSED


# -- start / stop / pause ---------------------------------------------------------------------


def test_start_uses_region_and_settings(env: Env) -> None:
    env.start_recording()
    assert env.recorder.started_with == (REGION, env.repo.settings)
    assert "out.mp4" in env.view.status


def test_start_failure_is_reported(env: Env) -> None:
    env.select_region()
    env.recorder.start_error = RecorderError("boom")
    env.presenter.on_start_stop()
    assert env.view.errors == ["boom"]
    assert env.recorder.state is RecorderState.IDLE


def test_stop_keeps_last_recording_length_and_enables_play(env: Env) -> None:
    env.start_recording()
    env.presenter.on_start_stop()
    assert env.view.elapsed == "01:23"
    assert env.view.last_file_available
    assert env.view.status == "Saved: out.mp4"


def test_pause_resume_toggle_and_noop_when_idle(env: Env) -> None:
    env.presenter.on_pause_resume()
    assert env.recorder.state is RecorderState.IDLE
    env.start_recording()
    env.presenter.on_pause_resume()
    assert env.recorder.state is RecorderState.PAUSED
    env.presenter.on_pause_resume()
    assert env.recorder.state is RecorderState.RECORDING


def test_tick_updates_elapsed_only_while_active(env: Env) -> None:
    env.recorder.elapsed_seconds = 75.4
    env.presenter.on_tick()
    assert env.view.elapsed == ""
    env.start_recording()
    env.presenter.on_tick()
    assert env.view.elapsed == "01:15"


def test_hotkeys_trigger_actions(env: Env) -> None:
    env.select_region()
    assert env.hotkeys.on_start_stop and env.hotkeys.on_pause_resume
    env.hotkeys.on_start_stop()
    assert env.recorder.state is RecorderState.RECORDING
    env.hotkeys.on_pause_resume()
    assert env.recorder.state is RecorderState.PAUSED


def test_runtime_error_is_shown(env: Env) -> None:
    env.presenter.on_error(RecorderError("disk full"))
    assert env.view.errors == ["disk full"]


# -- moving and resizing the region -------------------------------------------------------------


def test_resize_in_idle_changes_region(env: Env) -> None:
    env.select_region()
    env.presenter.on_resize_started(ResizeHandle.SE)
    env.presenter.on_drag_moved(40, 30)
    assert env.frame_region == Region(100, 200, 340, 230)
    env.presenter.on_drag_moved(-20, 10)  # cumulative from the gesture start
    assert env.frame_region == Region(100, 200, 280, 210)
    assert env.view.anchor == env.frame_region  # header follows the region
    env.presenter.on_drag_finished()
    env.presenter.on_drag_moved(500, 500)  # no gesture in progress: ignored
    assert env.frame_region == Region(100, 200, 280, 210)


def test_resize_from_top_left_keeps_opposite_corner(env: Env) -> None:
    env.select_region()
    env.presenter.on_resize_started(ResizeHandle.NW)
    env.presenter.on_drag_moved(-50, -40)
    assert env.frame_region == Region(50, 160, 350, 240)


def test_move_in_idle_keeps_size_and_is_clamped(env: Env) -> None:
    env.select_region()
    env.presenter.on_move_started()
    env.presenter.on_drag_moved(25, -10)
    assert env.frame_region == Region(125, 190, 300, 200)
    env.presenter.on_drag_moved(-9999, -9999)
    assert env.frame_region == Region(0, 0, 300, 200)


def test_start_after_move_records_the_new_position(env: Env) -> None:
    env.select_region()
    env.presenter.on_move_started()
    env.presenter.on_drag_moved(10, 10)
    env.presenter.on_drag_finished()
    env.presenter.on_start_stop()
    assert env.recorder.started_with is not None
    assert env.recorder.started_with[0] == Region(110, 210, 300, 200)


def test_gestures_are_ignored_while_recording(env: Env) -> None:
    env.start_recording()
    env.presenter.on_resize_started(ResizeHandle.E)
    env.presenter.on_drag_moved(50, 0)
    env.presenter.on_move_started()
    env.presenter.on_drag_moved(50, 50)
    assert env.frame_region == REGION
    assert env.recorder.moves == []


def test_move_while_paused_updates_recorder_and_frame(env: Env) -> None:
    env.start_recording()
    env.presenter.on_pause_resume()
    env.presenter.on_move_started()
    env.presenter.on_drag_moved(30, 40)
    assert env.frame_region == Region(130, 240, 300, 200)
    assert env.recorder.moves == [(130, 240)]
    assert env.view.anchor == Region(130, 240, 300, 200)


def test_resize_while_paused_is_ignored(env: Env) -> None:
    env.start_recording()
    env.presenter.on_pause_resume()
    env.presenter.on_resize_started(ResizeHandle.SE)
    env.presenter.on_drag_moved(40, 40)
    assert env.frame_region == REGION


def test_resuming_in_the_middle_of_a_move_cancels_the_gesture(env: Env) -> None:
    env.start_recording()
    env.presenter.on_pause_resume()
    env.presenter.on_move_started()
    env.presenter.on_drag_moved(10, 10)
    env.presenter.on_pause_resume()  # e.g. via hotkey
    env.presenter.on_drag_moved(99, 99)
    assert env.frame_region == Region(110, 210, 300, 200)
    assert env.recorder.moves == [(110, 210)]


# -- minimize / close ------------------------------------------------------------------------


def test_minimize_hides_frame_and_window_until_restored(env: Env) -> None:
    env.select_region()
    env.presenter.on_minimize()
    assert env.view.minimized == 1
    assert env.frame_region is None
    env.presenter.on_window_minimized_changed(False)  # restored from the task bar
    assert env.frame_region == REGION


def test_minimize_is_refused_while_recording_or_paused(env: Env) -> None:
    env.start_recording()
    env.presenter.on_minimize()
    env.presenter.on_pause_resume()
    env.presenter.on_minimize()
    assert env.view.minimized == 0
    assert env.frame_region == REGION


def test_hotkey_start_restores_a_minimized_window(env: Env) -> None:
    env.select_region()
    env.presenter.on_minimize()
    assert env.hotkeys.on_start_stop is not None
    env.hotkeys.on_start_stop()
    assert env.view.restored == 1
    assert env.frame_region == REGION


@pytest.mark.parametrize(
    "state,allowed",
    [
        (RecorderState.IDLE, True),
        (RecorderState.RECORDING, False),
        (RecorderState.PAUSED, False),
    ],
)
def test_close_is_vetoed_unless_idle(env: Env, state: RecorderState, allowed: bool) -> None:
    env.recorder.state = state
    assert env.presenter.on_close_requested() is allowed


def test_closed_cleans_up(env: Env) -> None:
    env.start_recording()
    env.presenter.on_closed()
    assert env.hotkeys.stopped
    assert env.recorder.state is RecorderState.IDLE
    assert env.frame_region is None


# -- files -------------------------------------------------------------------------------------


def test_open_last_before_any_recording_does_nothing(env: Env) -> None:
    env.presenter.on_open_last()
    assert env.opener.opened == []


def test_open_last_opens_recorded_file_and_folder_opens_output_dir(env: Env) -> None:
    env.start_recording()
    env.presenter.on_start_stop()
    env.presenter.on_open_last()
    env.presenter.on_open_folder()
    assert env.opener.opened == [Path("out.mp4"), Path("videos")]


def test_opening_the_last_recording_minimizes_the_window_and_hides_the_frame(env: Env) -> None:
    env.start_recording()
    env.presenter.on_start_stop()
    env.presenter.on_open_last()
    assert env.view.minimized == 1
    assert env.frame_region is None
    env.presenter.on_window_minimized_changed(False)  # brought back from the task bar
    assert env.frame_region == REGION


def test_opening_the_folder_minimizes_the_window(env: Env) -> None:
    env.select_region()
    env.presenter.on_open_folder()
    assert env.opener.opened == [Path("videos")]
    assert env.view.minimized == 1
    assert env.frame_region is None


def test_window_stays_when_opening_while_recording(env: Env) -> None:
    env.start_recording()
    env.presenter.on_start_stop()
    env.presenter.on_start_stop()  # second recording
    env.view.minimized = 0
    env.presenter.on_open_last()
    env.presenter.on_open_folder()
    assert env.opener.opened  # the files do open...
    assert env.view.minimized == 0  # ...but the bar must stay visible during a recording
    assert env.frame_region == REGION


def test_open_failure_is_reported(env: Env) -> None:
    env.opener.error = FileOpenError("no player")
    env.presenter.on_open_folder()
    assert env.view.errors == ["no player"]
    assert env.view.minimized == 0  # nothing opened: no reason to hide


# -- settings ------------------------------------------------------------------------------------


def test_settings_cannot_be_opened_while_recording(env: Env) -> None:
    env.start_recording()
    env.presenter.on_open_settings()
    assert env.editor.on_saved is None


def test_saved_settings_are_persisted_and_hotkeys_reregistered(env: Env) -> None:
    env.presenter.on_open_settings()
    assert env.editor.on_saved is not None
    new = RecordingSettings(fps=15, hotkeys=Hotkeys("<f7>", "<f8>"))
    env.editor.on_saved(new)
    assert env.repo.saved == [new]
    assert env.hotkeys.starts == 2
    assert "<f7>" in env.view.hint


def test_invalid_hotkey_is_reported_not_raised() -> None:
    env = Env(hotkey_error=SettingsError("Invalid hotkey: x"))
    assert env.view.errors == ["Invalid hotkey: x"]


@pytest.mark.parametrize(
    "seconds,text",
    [(0, "00:00"), (59.9, "00:59"), (61, "01:01"), (3600, "1:00:00"), (3725, "1:02:05")],
)
def test_format_elapsed(seconds: float, text: str) -> None:
    assert format_elapsed(seconds) == text
