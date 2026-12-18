from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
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

# Dark theme, the same palette as the header bar. Set on the dialog itself so it never
# depends on (or inherits unreadable colours from) the parent window's stylesheet.
_STYLE = """
QDialog { background: #202124; }
QLabel { color: #e8eaed; }
QLineEdit, QSpinBox {
    background: #303134; color: #e8eaed; border: 1px solid #5f6368; border-radius: 4px;
    padding: 3px 6px; selection-background-color: #8ab4f8; selection-color: #202124;
}
QLineEdit:focus, QSpinBox:focus { border-color: #8ab4f8; }
QCheckBox { color: #e8eaed; spacing: 8px; }
QCheckBox::indicator {
    width: 16px; height: 16px; border: 1px solid #5f6368; border-radius: 3px; background: #303134;
}
QCheckBox::indicator:checked { background: #8ab4f8; border-color: #8ab4f8; }
QPushButton {
    background: #3c4043; color: #e8eaed; border: none; border-radius: 4px; padding: 5px 16px;
}
QPushButton:hover { background: #4a4d51; }
QPushButton:pressed { background: #5f6368; }
QPushButton:default { background: #8ab4f8; color: #202124; }
QPushButton:default:hover { background: #a1c3fa; }
QToolTip { background: #303134; color: #e8eaed; border: 1px solid #5f6368; }
"""


_SHORT_FIELD = 72  # FPS: a number of at most two digits
_HOTKEY_FIELD = 170


class SettingsDialog:
    """Implements `ISettingsView`. Wraps a QDialog; contains no validation logic."""

    def __init__(self, parent: QWidget | None = None) -> None:
        self._listener: SettingsViewListener | None = None
        self._dialog = QDialog(parent)
        self._dialog.setWindowTitle("Settings")
        self._dialog.setMinimumWidth(460)
        self._dialog.setStyleSheet(_STYLE)

        self._fps = QSpinBox()
        self._fps.setRange(MIN_FPS, MAX_FPS)
        # Typing, the mouse wheel and Up/Down keys work; styled arrow buttons look broken
        # in a custom dark theme.
        self._fps.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self._dir = QLineEdit()
        browse = QPushButton("Browse…")
        dir_row = QHBoxLayout()
        dir_row.addWidget(self._dir)
        dir_row.addWidget(browse)
        self._template = QLineEdit()
        self._template.setToolTip("{timestamp} is replaced with the start date and time")
        self._cursor = QCheckBox()  # the caption is the form row label, like for every field
        self._fps.setFixedWidth(_SHORT_FIELD)
        self._hk_start = QLineEdit()
        self._hk_pause = QLineEdit()
        for edit in (self._hk_start, self._hk_pause):
            edit.setFixedWidth(_HOTKEY_FIELD)
            edit.setToolTip("pynput syntax, e.g. <f9> or <ctrl>+<alt>+r")

        form = QFormLayout(self._dialog)
        form.setContentsMargins(22, 20, 22, 18)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(16)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        form.addRow("Frames per second", self._fps)
        form.addRow("Output folder", dir_row)
        form.addRow("File name", self._template)
        form.addRow("Record mouse cursor", self._cursor)
        form.addRow("Hotkey: start/stop", self._hk_start)
        form.addRow("Hotkey: pause/resume", self._hk_pause)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        form.addRow(buttons)
        # The height is dictated by the rows; only the width may be changed by the user.
        self._dialog.setFixedHeight(self._dialog.sizeHint().height())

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
        self._dialog.adjustSize()
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self._dialog.move(screen.center() - self._dialog.rect().center())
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
