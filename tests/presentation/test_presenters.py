from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from vidgrab.application.recorder import RecorderListener
from vidgrab.domain.models import (
    Hotkeys,
    RecorderError,
    RecorderState,
    RecordingSettings,
    Region,
    SettingsError,
)
from vidgrab.presentation.interfaces import SettingsForm
from vidgrab.presentation.presenters.main_presenter import (
    MainPresenter,
    format_elapsed,
)
from vidgrab.presentation.presenters.region_presenter import RegionPresenter
from vidgrab.presentation.presenters.settings_presenter import SettingsPresenter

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

    def show_error(self, message: str) -> None:
        self.errors.append(message)

    def minimize(self) -> None:
        self.minimized += 1

    def restore(self) -> None:
        self.restored += 1


class FakeRecorder:
    def __init__(self) -> None:
        self.state = RecorderState.IDLE
        self.elapsed_seconds = 0.0
        self.listeners: list[RecorderListener] = []
        self.start_error: RecorderError | None = None
        self.started_with: tuple[Region, RecordingSettings] | None = None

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

    def stop(self) -> Path | None:
        if self.state is RecorderState.IDLE:
            return None
        self.state = RecorderState.IDLE
        return Path("out.mp4")


class FakeRepo:
    def __init__(self, settings: RecordingSettings | None = None) -> None:
        self.settings = settings or RecordingSettings()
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


# -- MainPresenter -------------------------------------------------------------------------


class Env:
    def __init__(self, settings: RecordingSettings | None = None) -> None:
        self.view = FakeMainView()
        self.recorder = FakeRecorder()
        self.repo = FakeRepo(settings)
        self.hotkeys = FakeHotkeys()
        self.picker = FakePicker()
        self.editor = FakeEditor()
        self.presenter = MainPresenter(
            self.view, self.recorder, self.repo, self.hotkeys, self.picker, self.editor, SyncUi()
        )

    def select_region(self, region: Region | None = None) -> None:
        region = region or Region(10, 20, 300, 200)
        self.presenter.on_select_region()
        assert self.picker.on_selected is not None
        self.picker.on_selected(region)


@pytest.fixture
def env() -> Env:
    return Env()


def test_initial_view_state(env: Env) -> None:
    assert env.view.state is RecorderState.IDLE
    assert not env.view.has_region
    assert env.view.region_text == "No region selected"
    assert "<f9>" in env.view.hint
    assert env.hotkeys.starts == 1


def test_select_region_minimizes_then_restores_and_shows_region(env: Env) -> None:
    env.select_region(Region(10, 20, 300, 200))
    assert env.view.minimized == 1 and env.view.restored == 1
    assert env.view.has_region
    assert env.view.region_text == "300×200 at (10, 20)"


def test_cancelled_selection_keeps_no_region(env: Env) -> None:
    env.presenter.on_select_region()
    assert env.picker.on_cancelled is not None
    env.picker.on_cancelled()
    assert not env.view.has_region
    assert env.view.restored == 1


def test_start_without_region_shows_error(env: Env) -> None:
    env.presenter.on_start_stop()
    assert env.view.errors == ["Select a region to record first."]
    assert env.recorder.state is RecorderState.IDLE


def test_start_uses_region_and_settings_and_minimizes(env: Env) -> None:
    env.select_region()
    env.view.minimized = 0
    env.presenter.on_start_stop()
    assert env.recorder.started_with == (Region(10, 20, 300, 200), env.repo.settings)
    assert env.view.minimized == 1
    assert "out.mp4" in env.view.status


def test_start_failure_is_reported(env: Env) -> None:
    env.select_region()
    env.recorder.start_error = RecorderError("boom")
    env.presenter.on_start_stop()
    assert env.view.errors == ["boom"]


def test_stop_restores_window_and_reports_file(env: Env) -> None:
    env.select_region()
    env.presenter.on_start_stop()
    env.view.restored = 0
    env.presenter.on_start_stop()
    assert env.view.restored == 1
    assert env.view.status == "Saved: out.mp4"
    assert env.view.elapsed == "00:00"


def test_pause_resume_toggle(env: Env) -> None:
    env.select_region()
    env.presenter.on_start_stop()
    env.presenter.on_pause_resume()
    assert env.recorder.state is RecorderState.PAUSED
    env.presenter.on_pause_resume()
    assert env.recorder.state is RecorderState.RECORDING


def test_pause_does_nothing_when_idle(env: Env) -> None:
    env.presenter.on_pause_resume()
    assert env.recorder.state is RecorderState.IDLE


def test_tick_updates_elapsed_only_while_active(env: Env) -> None:
    env.recorder.elapsed_seconds = 75.4
    env.presenter.on_tick()
    assert env.view.elapsed == ""
    env.select_region()
    env.presenter.on_start_stop()
    env.presenter.on_tick()
    assert env.view.elapsed == "01:15"


def test_hotkeys_trigger_actions(env: Env) -> None:
    env.select_region()
    assert env.hotkeys.on_start_stop is not None and env.hotkeys.on_pause_resume is not None
    env.hotkeys.on_start_stop()
    assert env.recorder.state is RecorderState.RECORDING
    env.hotkeys.on_pause_resume()
    assert env.recorder.state is RecorderState.PAUSED


def test_recorder_state_change_refreshes_view(env: Env) -> None:
    env.recorder.state = RecorderState.RECORDING
    env.presenter.on_state_changed(RecorderState.RECORDING)
    assert env.view.state is RecorderState.RECORDING


def test_recorder_runtime_error_restores_window_and_shows_error(env: Env) -> None:
    env.presenter.on_error(RecorderError("disk full"))
    assert env.view.errors == ["disk full"]
    assert env.view.restored == 1


def test_settings_cannot_be_opened_while_recording(env: Env) -> None:
    env.select_region()
    env.presenter.on_start_stop()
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
    env = Env.__new__(Env)  # build manually: the error must be present during construction
    env.view, env.recorder, env.repo = FakeMainView(), FakeRecorder(), FakeRepo()
    env.hotkeys, env.picker, env.editor = FakeHotkeys(), FakePicker(), FakeEditor()
    env.hotkeys.error = SettingsError("Invalid hotkey: x")
    MainPresenter(env.view, env.recorder, env.repo, env.hotkeys, env.picker, env.editor, SyncUi())
    assert env.view.errors == ["Invalid hotkey: x"]


def test_close_stops_hotkeys_and_recording(env: Env) -> None:
    env.select_region()
    env.presenter.on_start_stop()
    env.presenter.on_close()
    assert env.hotkeys.stopped
    assert env.recorder.state is RecorderState.IDLE


@pytest.mark.parametrize(
    "seconds,text",
    [(0, "00:00"), (59.9, "00:59"), (61, "01:01"), (3600, "1:00:00"), (3725, "1:02:05")],
)
def test_format_elapsed(seconds: float, text: str) -> None:
    assert format_elapsed(seconds) == text


# -- RegionPresenter -----------------------------------------------------------------------


class FakeSelectorView:
    def __init__(self) -> None:
        self.opened = 0
        self.closed = 0
        self.selections: list[Region | None] = []

    def bind(self, listener: object) -> None: ...

    def open(self) -> None:
        self.opened += 1

    def close(self) -> None:
        self.closed += 1

    def show_selection(self, region: Region | None) -> None:
        self.selections.append(region)


class TestRegionPresenter:
    def setup_method(self) -> None:
        self.view = FakeSelectorView()
        self.presenter = RegionPresenter(self.view)
        self.selected: list[Region] = []
        self.cancelled = 0

    def pick(self) -> None:
        def cancelled() -> None:
            self.cancelled += 1

        self.presenter.pick(self.selected.append, cancelled)

    def test_drag_in_any_direction_selects_region(self) -> None:
        self.pick()
        self.presenter.on_press(200, 300)
        self.presenter.on_move(100, 150)
        assert self.view.selections[-1] == Region(100, 150, 100, 150)
        self.presenter.on_release(100, 150)
        assert self.selected == [Region(100, 150, 100, 150)]
        assert self.view.closed == 1

    def test_tiny_selection_is_ignored_and_overlay_stays_open(self) -> None:
        self.pick()
        self.presenter.on_press(100, 100)
        self.presenter.on_release(103, 102)
        assert self.selected == [] and self.view.closed == 0
        assert self.view.selections[-1] is None

    def test_click_without_drag_is_ignored(self) -> None:
        self.pick()
        self.presenter.on_press(100, 100)
        self.presenter.on_release(100, 100)
        assert self.selected == [] and self.view.closed == 0

    def test_cancel_closes_and_notifies(self) -> None:
        self.pick()
        self.presenter.on_cancel()
        assert self.cancelled == 1 and self.view.closed == 1 and self.selected == []

    def test_release_without_press_is_ignored(self) -> None:
        self.pick()
        self.presenter.on_release(5, 5)
        assert self.selected == []


# -- SettingsPresenter ---------------------------------------------------------------------


class FakeSettingsView:
    def __init__(self) -> None:
        self.form: SettingsForm | None = None
        self.errors: list[str] = []
        self.closed = 0
        self.browse_result: str | None = None
        self.output_dir_set: str | None = None

    def bind(self, listener: object) -> None: ...

    def open(self, form: SettingsForm) -> None:
        self.form = form

    def read_form(self) -> SettingsForm:
        assert self.form is not None
        return self.form

    def set_output_dir(self, path: str) -> None:
        self.output_dir_set = path

    def choose_directory(self, initial: str) -> str | None:
        return self.browse_result

    def show_error(self, message: str) -> None:
        self.errors.append(message)

    def close(self) -> None:
        self.closed += 1


class TestSettingsPresenter:
    def setup_method(self) -> None:
        self.view = FakeSettingsView()
        self.presenter = SettingsPresenter(self.view)
        self.saved: list[RecordingSettings] = []
        self.current = RecordingSettings(fps=25, output_dir=Path("vids"))
        self.presenter.edit(self.current, self.saved.append)

    def test_form_is_filled_from_current_settings(self) -> None:
        assert self.view.form is not None
        assert self.view.form.fps == 25
        assert self.view.form.output_dir == "vids"

    def test_accept_valid_form_returns_settings_and_closes(self) -> None:
        assert self.view.form is not None
        self.view.form = replace(self.view.form, fps=10)
        self.presenter.on_accept()
        assert [s.fps for s in self.saved] == [10]
        assert self.view.closed == 1

    def test_accept_invalid_form_shows_error_and_keeps_dialog(self) -> None:
        assert self.view.form is not None
        self.view.form = replace(self.view.form, fps=500)
        self.presenter.on_accept()
        assert self.saved == [] and self.view.closed == 0
        assert "FPS" in self.view.errors[0]

    def test_empty_folder_is_rejected(self) -> None:
        assert self.view.form is not None
        self.view.form = replace(self.view.form, output_dir="  ")
        self.presenter.on_accept()
        assert self.saved == [] and self.view.errors

    def test_cancel_closes_without_saving(self) -> None:
        self.presenter.on_cancel()
        assert self.saved == [] and self.view.closed == 1

    def test_browse_sets_chosen_directory(self) -> None:
        self.view.browse_result = "C:/chosen"
        self.presenter.on_browse()
        assert self.view.output_dir_set == "C:/chosen"

    def test_browse_cancelled_changes_nothing(self) -> None:
        self.presenter.on_browse()
        assert self.view.output_dir_set is None
