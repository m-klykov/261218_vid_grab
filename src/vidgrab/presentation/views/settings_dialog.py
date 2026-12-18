from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QWidget,
)

from vidgrab.domain.models import MAX_FPS, MIN_FPS
from vidgrab.presentation.interfaces import SettingsForm, SettingsViewListener


class SettingsDialog:
    """Implements `ISettingsView`. Wraps a QDialog; contains no validation logic."""

    def __init__(self, parent: QWidget | None = None) -> None:
        self._listener: SettingsViewListener | None = None
        self._dialog = QDialog(parent)
        self._dialog.setWindowTitle("Settings")
        self._dialog.setMinimumWidth(460)

        self._fps = QSpinBox()
        self._fps.setRange(MIN_FPS, MAX_FPS)
        self._dir = QLineEdit()
        browse = QPushButton("Browse…")
        dir_row = QHBoxLayout()
        dir_row.addWidget(self._dir)
        dir_row.addWidget(browse)
        self._template = QLineEdit()
        self._template.setToolTip("{timestamp} is replaced with the start date and time")
        self._cursor = QCheckBox("Record mouse cursor")
        self._hk_start = QLineEdit()
        self._hk_pause = QLineEdit()
        for edit in (self._hk_start, self._hk_pause):
            edit.setToolTip("pynput syntax, e.g. <f9> or <ctrl>+<alt>+r")

        form = QFormLayout(self._dialog)
        form.addRow("Frames per second", self._fps)
        form.addRow("Output folder", dir_row)
        form.addRow("File name", self._template)
        form.addRow("", self._cursor)
        form.addRow("Hotkey: start/stop", self._hk_start)
        form.addRow("Hotkey: pause/resume", self._hk_pause)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        form.addRow(buttons)

        browse.clicked.connect(lambda: self._listener and self._listener.on_browse())
        # OK is routed through the presenter (validation); the dialog is closed by `close()`.
        buttons.accepted.connect(lambda: self._listener and self._listener.on_accept())
        buttons.rejected.connect(self._dialog.reject)
        self._dialog.rejected.connect(lambda: self._listener and self._listener.on_cancel())

    # -- ISettingsView -------------------------------------------------------------------

    def bind(self, listener: SettingsViewListener) -> None:
        self._listener = listener

    def open(self, form: SettingsForm) -> None:
        self._fps.setValue(form.fps)
        self._dir.setText(form.output_dir)
        self._template.setText(form.filename_template)
        self._cursor.setChecked(form.record_cursor)
        self._hk_start.setText(form.hotkey_start_stop)
        self._hk_pause.setText(form.hotkey_pause_resume)
        self._dialog.open()

    def read_form(self) -> SettingsForm:
        return SettingsForm(
            fps=self._fps.value(),
            output_dir=self._dir.text(),
            filename_template=self._template.text(),
            record_cursor=self._cursor.isChecked(),
            hotkey_start_stop=self._hk_start.text(),
            hotkey_pause_resume=self._hk_pause.text(),
        )

    def set_output_dir(self, path: str) -> None:
        self._dir.setText(path)

    def choose_directory(self, initial: str) -> str | None:
        chosen = QFileDialog.getExistingDirectory(self._dialog, "Output folder", initial)
        return chosen or None

    def show_error(self, message: str) -> None:
        QMessageBox.warning(self._dialog, "Settings", message)

    def close(self) -> None:
        self._dialog.hide()  # hide() does not emit `rejected`, so no on_cancel loop
