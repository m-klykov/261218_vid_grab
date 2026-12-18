from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import Any

import imageio_ffmpeg
import numpy as np

from vidgrab.domain.models import RecorderError
from vidgrab.domain.ports import Frame


class FfmpegVideoWriter:
    """H.264/MP4 writer using the ffmpeg binary bundled with `imageio-ffmpeg`."""

    def __init__(self, preset: str = "veryfast", quality: int = 6) -> None:
        self._preset = preset
        self._quality = quality
        self._gen: Generator[None, Any, None] | None = None
        self._size: tuple[int, int] = (0, 0)

    def open(self, path: Path, width: int, height: int, fps: int) -> None:
        if width % 2 or height % 2:
            raise RecorderError(f"H.264 needs even dimensions, got {width}x{height}")
        self._size = (width, height)
        gen = imageio_ffmpeg.write_frames(
            str(path),
            (width, height),
            fps=fps,
            codec="libx264",
            pix_fmt_in="rgb24",
            pix_fmt_out="yuv420p",
            quality=self._quality,
            macro_block_size=1,
            ffmpeg_log_level="error",
            output_params=["-preset", self._preset, "-movflags", "+faststart"],
        )
        gen.send(None)  # start the ffmpeg process
        self._gen = gen

    def write(self, frame: Frame) -> None:
        if self._gen is None:
            raise RecorderError("Writer is not open")
        if frame.shape[1] != self._size[0] or frame.shape[0] != self._size[1]:
            raise RecorderError(f"Frame size {frame.shape[1]}x{frame.shape[0]} != {self._size}")
        self._gen.send(np.ascontiguousarray(frame))  # no-op when already C-contiguous

    def close(self) -> None:
        if self._gen is not None:
            gen, self._gen = self._gen, None
            gen.close()
