from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from vidgrab.domain.models import RecorderState
from vidgrab.presentation.interfaces import MainViewListener

_TICK_MS = 200


class MainWindow(QMainWindow):
    """Passive view: renders what the presenter says and forwards user actions."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Vidgrab — screen region recorder")
        self.setMinimumWidth(420)
        self._listener: MainViewListener | None = None

        self._region_label = QLabel()
        self._elapsed_label = QLabel("00:00")
        self._elapsed_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._elapsed_label.setStyleSheet("font-size: 36px; font-weight: 600;")
        self._hint_label = QLabel()
        self._hint_label.setStyleSheet("color: gray;")
        self._status_label = QLabel()
        self._status_label.setWordWrap(True)
        self._status_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        self._select_btn = QPushButton("Select region…")
        self._start_btn = QPushButton("Start")
        self._pause_btn = QPushButton("Pause")
        self._settings_btn = QPushButton("Settings…")

        row = QHBoxLayout()
        row.addWidget(self._start_btn)
        row.addWidget(self._pause_btn)

        layout = QVBoxLayout()
        layout.addWidget(self._region_label)
        layout.addWidget(self._select_btn)
        layout.addWidget(self._elapsed_label)
        layout.addLayout(row)
        layout.addWidget(self._settings_btn)
        layout.addWidget(self._hint_label)
        layout.addWidget(self._status_label)
        central = QWidget()
        central.setLayout(layout)
        self.setCentralWidget(central)

        self._select_btn.clicked.connect(
            lambda: self._listener and self._listener.on_select_region()
        )
        self._start_btn.clicked.connect(lambda: self._listener and self._listener.on_start_stop())
        self._pause_btn.clicked.connect(lambda: self._listener and self._listener.on_pause_resume())
        self._settings_btn.clicked.connect(
            lambda: self._listener and self._listener.on_open_settings()
        )

        self._timer = QTimer(self)
        self._timer.setInterval(_TICK_MS)
        self._timer.timeout.connect(lambda: self._listener and self._listener.on_tick())
        self._timer.start()

    # -- IMainView -----------------------------------------------------------------------

    def bind(self, listener: MainViewListener) -> None:
        self._listener = listener

    def set_state(self, state: RecorderState, has_region: bool) -> None:
        idle = state is RecorderState.IDLE
        self._select_btn.setEnabled(idle)
        self._settings_btn.setEnabled(idle)
        self._start_btn.setEnabled(has_region or not idle)
        self._start_btn.setText("Start" if idle else "Stop")
        self._pause_btn.setEnabled(not idle)
        self._pause_btn.setText("Resume" if state is RecorderState.PAUSED else "Pause")

    def set_region_text(self, text: str) -> None:
        self._region_label.setText(text)

    def set_elapsed_text(self, text: str) -> None:
        self._elapsed_label.setText(text)

    def set_hotkey_hint(self, text: str) -> None:
        self._hint_label.setText(text)

    def set_status(self, text: str) -> None:
        self._status_label.setText(text)

    def show_error(self, message: str) -> None:
        QMessageBox.warning(self, "Vidgrab", message)

    def minimize(self) -> None:
        self.showMinimized()

    def restore(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    # -- Qt ------------------------------------------------------------------------------

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt naming)
        if self._listener:
            self._listener.on_close()
        event.accept()
