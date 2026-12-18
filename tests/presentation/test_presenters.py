from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from vidgrab.domain.models import (
    RecordingSettings,
    Region,
)
from vidgrab.presentation.interfaces import SettingsForm
from vidgrab.presentation.presenters.region_presenter import RegionPresenter
from vidgrab.presentation.presenters.settings_presenter import SettingsPresenter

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
