from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from vidgrab.domain.models import Hotkeys, RecordingSettings, SettingsError
from vidgrab.presentation.interfaces import ISettingsView, SettingsForm


class SettingsPresenter:
    """Validates the settings form and hands the result back. Implements `SettingsEditor`."""

    def __init__(self, view: ISettingsView) -> None:
        self._view = view
        self._on_saved: Callable[[RecordingSettings], None] | None = None
        view.bind(self)

    def edit(
        self, current: RecordingSettings, on_saved: Callable[[RecordingSettings], None]
    ) -> None:
        self._on_saved = on_saved
        self._view.open(
            SettingsForm(
                fps=current.fps,
                output_dir=str(current.output_dir),
                filename_template=current.filename_template,
                record_cursor=current.record_cursor,
                hotkey_start_stop=current.hotkeys.start_stop,
                hotkey_pause_resume=current.hotkeys.pause_resume,
            )
        )

    # -- view events ---------------------------------------------------------------------

    def on_browse(self) -> None:
        chosen = self._view.choose_directory(self._view.read_form().output_dir)
        if chosen:
            self._view.set_output_dir(chosen)

    def on_accept(self) -> None:
        form = self._view.read_form()
        if not form.output_dir.strip():
            self._view.show_error("Output folder must not be empty")
            return
        try:
            settings = RecordingSettings(
                fps=form.fps,
                output_dir=Path(form.output_dir.strip()),
                filename_template=form.filename_template,
                record_cursor=form.record_cursor,
                hotkeys=Hotkeys(form.hotkey_start_stop.strip(), form.hotkey_pause_resume.strip()),
            )
        except SettingsError as exc:
            self._view.show_error(str(exc))
            return
        callback, self._on_saved = self._on_saved, None
        self._view.close()
        if callback is not None:
            callback(settings)

    def on_cancel(self) -> None:
        self._on_saved = None
        self._view.close()
