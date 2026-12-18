"""Domain models: pure data and validation rules, no I/O and no Qt."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

MIN_FPS = 1
MAX_FPS = 60
_FORBIDDEN_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class VidgrabError(Exception):
    """Base class for application errors."""


class RecorderError(VidgrabError):
    """Recording could not be started or failed while running."""


class SettingsError(VidgrabError):
    """Settings are invalid or could not be loaded/saved."""


class FileOpenError(VidgrabError):
    """A file or folder could not be opened with the system's default application."""


class RecorderState(Enum):
    IDLE = "idle"
    RECORDING = "recording"
    PAUSED = "paused"


@dataclass(frozen=True, slots=True)
class Region:
    """Screen rectangle in physical pixels of the virtual desktop."""

    x: int
    y: int
    width: int
    height: int

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError(f"Region must have positive size, got {self.width}x{self.height}")

    @classmethod
    def from_points(cls, x1: int, y1: int, x2: int, y2: int) -> Region:
        """Build a region from two arbitrary corner points (drag in any direction)."""
        return cls(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1))

    def with_even_size(self) -> Region:
        """H.264 (yuv420p) requires even dimensions; shrink by at most one pixel."""
        return Region(self.x, self.y, self.width & ~1 or 2, self.height & ~1 or 2)


@dataclass(frozen=True, slots=True)
class Hotkeys:
    """Global hotkeys in pynput syntax, e.g. '<f9>' or '<ctrl>+<alt>+r'."""

    start_stop: str = "<f9>"
    pause_resume: str = "<f10>"


@dataclass(frozen=True, slots=True)
class RecordingSettings:
    fps: int = 30
    output_dir: Path = field(default_factory=lambda: Path.home() / "Videos")
    filename_template: str = "capture_{timestamp}"
    record_cursor: bool = True
    hotkeys: Hotkeys = field(default_factory=Hotkeys)

    def __post_init__(self) -> None:
        if not MIN_FPS <= self.fps <= MAX_FPS:
            raise SettingsError(f"FPS must be between {MIN_FPS} and {MAX_FPS}, got {self.fps}")
        template = self.filename_template.strip()
        if not template:
            raise SettingsError("File name must not be empty")
        if _FORBIDDEN_FILENAME_CHARS.search(template.replace("{timestamp}", "")):
            raise SettingsError('File name must not contain any of: < > : " / \\ | ? *')
        if not self.hotkeys.start_stop or not self.hotkeys.pause_resume:
            raise SettingsError("Hotkeys must not be empty")
        if self.hotkeys.start_stop == self.hotkeys.pause_resume:
            raise SettingsError("Hotkeys must be different")

    def build_output_path(self, timestamp: str) -> Path:
        name = self.filename_template.strip().replace("{timestamp}", timestamp)
        return self.output_dir / f"{name}.mp4"
