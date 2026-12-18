"""Ports: interfaces the inner layers depend on. Implemented in `infrastructure`."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from vidgrab.domain.models import Hotkeys, RecordingSettings, Region

Frame = NDArray[np.uint8]
"""RGB frame, shape (height, width, 3)."""


class ScreenCapturer(Protocol):
    def open(self) -> None:
        """Acquire resources. Must be called from the thread that will call `grab`."""

    def grab(self, region: Region) -> Frame: ...

    def close(self) -> None: ...


class CursorProvider(Protocol):
    def draw_cursor(self, frame: Frame, region: Region) -> None:
        """Draw the current mouse cursor onto `frame` in place (no-op if outside region)."""


class VideoWriter(Protocol):
    def open(self, path: Path, width: int, height: int, fps: int) -> None: ...

    def write(self, frame: Frame) -> None: ...

    def close(self) -> None: ...


class SettingsRepository(Protocol):
    def load(self) -> RecordingSettings:
        """Return stored settings, or defaults if nothing valid is stored."""

    def save(self, settings: RecordingSettings) -> None: ...


class HotkeyService(Protocol):
    def start(
        self,
        hotkeys: Hotkeys,
        on_start_stop: Callable[[], None],
        on_pause_resume: Callable[[], None],
    ) -> None:
        """Register global hotkeys. Callbacks arrive on a foreign thread."""

    def stop(self) -> None: ...


class FileOpener(Protocol):
    def open_path(self, path: Path) -> None:
        """Open a file in its default application, or a folder in the file manager.
        Raises FileOpenError on failure."""
