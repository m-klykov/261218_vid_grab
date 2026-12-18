from __future__ import annotations

import mss
import numpy as np

from vidgrab.domain.models import RecorderError, Region
from vidgrab.domain.ports import Frame


class MssScreenCapturer:
    """Screen capture on top of `mss`. The mss handle is thread-bound on Windows,
    so `open` must be called from the same thread that calls `grab`."""

    def __init__(self) -> None:
        self._sct: mss.MSS | None = None

    def open(self) -> None:
        self._sct = mss.MSS()

    def grab(self, region: Region) -> Frame:
        if self._sct is None:
            raise RecorderError("Capturer is not open")
        shot = self._sct.grab(
            {"left": region.x, "top": region.y, "width": region.width, "height": region.height}
        )
        bgra = np.asarray(shot, dtype=np.uint8)
        # BGRA -> RGB. Fancy indexing does not guarantee C order, which ffmpeg piping needs.
        return np.ascontiguousarray(bgra[:, :, [2, 1, 0]])

    def close(self) -> None:
        if self._sct is not None:
            self._sct.close()
            self._sct = None
