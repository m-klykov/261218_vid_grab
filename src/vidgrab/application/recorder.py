"""Recording use case: a state machine driving capture -> cursor overlay -> encoder."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Protocol

from vidgrab.domain.models import RecorderError, RecorderState, RecordingSettings, Region
from vidgrab.domain.ports import CursorProvider, Frame, ScreenCapturer, VideoWriter

log = logging.getLogger(__name__)

_IDLE_POLL_SECONDS = 0.05


class RecorderListener(Protocol):
    """Notifications. Called from the caller's thread for user actions,
    and from the capture thread for failures — adapters must marshal to the GUI thread."""

    def on_state_changed(self, state: RecorderState) -> None: ...

    def on_error(self, error: RecorderError) -> None: ...


class RecorderService:
    def __init__(
        self,
        capturer: ScreenCapturer,
        writer: VideoWriter,
        cursor: CursorProvider,
        clock: Callable[[], float] = time.perf_counter,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._capturer = capturer
        self._writer = writer
        self._cursor = cursor
        self._clock = clock
        self._now = now

        self._lock = threading.Lock()
        self._state = RecorderState.IDLE
        self._listeners: list[RecorderListener] = []
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()

        self._fps = 30
        self._frames_written = 0
        self._paused_total = 0.0
        self._pause_started: float | None = None
        self._output_path: Path | None = None
        self._region: Region | None = None

    # -- observation ---------------------------------------------------------------------

    def add_listener(self, listener: RecorderListener) -> None:
        self._listeners.append(listener)

    @property
    def state(self) -> RecorderState:
        return self._state

    @property
    def elapsed_seconds(self) -> float:
        """Duration of the video recorded so far (pauses excluded)."""
        return self._frames_written / self._fps

    # -- commands ------------------------------------------------------------------------

    def start(self, region: Region, settings: RecordingSettings) -> Path:
        """Begin recording. Raises RecorderError synchronously if it cannot start."""
        with self._lock:
            if self._state is not RecorderState.IDLE:
                raise RecorderError("Recording is already in progress")
            region = region.with_even_size()
            path = self._unique_path(
                settings.build_output_path(self._now().strftime("%Y%m%d_%H%M%S"))
            )
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise RecorderError(f"Cannot create output folder: {exc}") from exc

            self._fps = settings.fps
            self._frames_written = 0
            self._paused_total = 0.0
            self._pause_started = None
            self._output_path = path
            self._region = region
            self._stop_event.clear()
            self._state = RecorderState.RECORDING

            ready = threading.Event()
            startup_error: list[RecorderError] = []
            self._thread = threading.Thread(
                target=self._run,
                args=(region, settings, path, ready, startup_error),
                name="vidgrab-capture",
                daemon=True,
            )
            self._thread.start()

        ready.wait()
        if startup_error:
            self._thread.join()
            with self._lock:
                self._state = RecorderState.IDLE
            raise startup_error[0]
        self._notify_state(RecorderState.RECORDING)
        return path

    def pause(self) -> None:
        with self._lock:
            if self._state is not RecorderState.RECORDING:
                return
            self._pause_started = self._clock()
            self._state = RecorderState.PAUSED
        self._notify_state(RecorderState.PAUSED)

    def resume(self) -> None:
        with self._lock:
            if self._state is not RecorderState.PAUSED:
                return
            assert self._pause_started is not None
            self._paused_total += self._clock() - self._pause_started
            self._pause_started = None
            self._state = RecorderState.RECORDING
        self._notify_state(RecorderState.RECORDING)

    def move_region(self, x: int, y: int) -> None:
        """Relocate the captured area while paused. The size cannot change: the video
        has a fixed frame size."""
        with self._lock:
            if self._state is not RecorderState.PAUSED or self._region is None:
                raise RecorderError("The region can only be moved while recording is paused")
            self._region = Region(x, y, self._region.width, self._region.height)

    def stop(self) -> Path | None:
        """Finish the file. Idempotent: returns None if nothing was recording."""
        with self._lock:
            thread = self._thread
            if self._state is RecorderState.IDLE or thread is None:
                return None
        self._stop_event.set()
        thread.join()
        self._set_state(RecorderState.IDLE)
        return self._output_path

    # -- capture thread ------------------------------------------------------------------

    def _run(
        self,
        region: Region,
        settings: RecordingSettings,
        path: Path,
        ready: threading.Event,
        startup_error: list[RecorderError],
    ) -> None:
        opened_capturer = opened_writer = False
        try:
            try:
                self._capturer.open()
                opened_capturer = True
                self._writer.open(path, region.width, region.height, settings.fps)
                opened_writer = True
            except Exception as exc:
                startup_error.append(RecorderError(f"Cannot start recording: {exc}"))
                log.exception("Recorder startup failed")
                return
            finally:
                ready.set()
            self._capture_loop(settings)
        except Exception as exc:  # runtime failure while recording
            log.exception("Recording failed")
            self._fail(RecorderError(f"Recording failed: {exc}"))
        finally:
            if opened_writer:
                self._safe_close(self._writer.close)
            if opened_capturer:
                self._safe_close(self._capturer.close)

    def _capture_loop(self, settings: RecordingSettings) -> None:
        period = 1.0 / settings.fps
        t0 = self._clock()
        last_frame: Frame | None = None

        while not self._stop_event.is_set():
            with self._lock:
                paused = self._state is RecorderState.PAUSED
                paused_total = self._paused_total
                region = self._region
            assert region is not None
            if paused:
                self._stop_event.wait(_IDLE_POLL_SECONDS)
                continue

            now = self._clock()
            due = int((now - t0 - paused_total) / period) + 1
            missing = due - self._frames_written
            if missing <= 0:
                next_at = t0 + paused_total + self._frames_written * period
                self._stop_event.wait(max(0.0, min(next_at - now, _IDLE_POLL_SECONDS)))
                continue

            frame = self._capturer.grab(region)
            if settings.record_cursor:
                self._cursor.draw_cursor(frame, region)
            last_frame = frame
            self._writer.write(frame)
            self._frames_written += 1
            # Capture was slower than the frame period: repeat the frame to keep real-time duration.
            for _ in range(missing - 1):
                self._writer.write(last_frame)
                self._frames_written += 1

    # -- helpers -------------------------------------------------------------------------

    def _fail(self, error: RecorderError) -> None:
        with self._lock:
            self._state = RecorderState.IDLE
        for listener in self._listeners:
            listener.on_error(error)
        self._notify_state(RecorderState.IDLE)

    def _set_state(self, state: RecorderState) -> None:
        with self._lock:
            self._state = state
        self._notify_state(state)

    def _notify_state(self, state: RecorderState) -> None:
        for listener in self._listeners:
            listener.on_state_changed(state)

    @staticmethod
    def _safe_close(close: Callable[[], None]) -> None:
        try:
            close()
        except Exception:
            log.exception("Error while releasing a recorder resource")

    @staticmethod
    def _unique_path(path: Path) -> Path:
        candidate, counter = path, 1
        while candidate.exists():
            candidate = path.with_name(f"{path.stem}_{counter}{path.suffix}")
            counter += 1
        return candidate
