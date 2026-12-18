from __future__ import annotations

import threading
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest

from vidgrab.application.recorder import RecorderService
from vidgrab.domain.models import RecorderError, RecorderState, RecordingSettings, Region
from vidgrab.domain.ports import Frame


class FakeCapturer:
    def __init__(self, fail_on_open: bool = False, fail_after: int | None = None) -> None:
        self.fail_on_open = fail_on_open
        self.fail_after = fail_after
        self.grabs = 0
        self.regions: list[Region] = []
        self.opened = False
        self.closed = False

    def open(self) -> None:
        if self.fail_on_open:
            raise OSError("no display")
        self.opened = True

    def grab(self, region: Region) -> Frame:
        self.grabs += 1
        self.regions.append(region)
        if self.fail_after is not None and self.grabs > self.fail_after:
            raise OSError("capture lost")
        return np.zeros((region.height, region.width, 3), dtype=np.uint8)

    def close(self) -> None:
        self.closed = True


class FakeWriter:
    def __init__(self) -> None:
        self.opened_with: tuple[Path, int, int, int] | None = None
        self.frames = 0
        self.closed = False

    def open(self, path: Path, width: int, height: int, fps: int) -> None:
        self.opened_with = (path, width, height, fps)

    def write(self, frame: Frame) -> None:
        self.frames += 1

    def close(self) -> None:
        self.closed = True


class FakeCursor:
    def __init__(self) -> None:
        self.draws = 0

    def draw_cursor(self, frame: Frame, region: Region) -> None:
        self.draws += 1


class Listener:
    def __init__(self) -> None:
        self.states: list[RecorderState] = []
        self.errors: list[RecorderError] = []
        self.error_event = threading.Event()

    def on_state_changed(self, state: RecorderState) -> None:
        self.states.append(state)

    def on_error(self, error: RecorderError) -> None:
        self.errors.append(error)
        self.error_event.set()


def wait_until(condition: Callable[[], bool], timeout: float = 3.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("condition not reached in time")
        time.sleep(0.005)


@pytest.fixture
def settings(tmp_path: Path) -> RecordingSettings:
    return RecordingSettings(fps=60, output_dir=tmp_path)


@pytest.fixture
def region() -> Region:
    return Region(0, 0, 101, 51)


def make(
    capturer: FakeCapturer | None = None,
) -> tuple[RecorderService, FakeCapturer, FakeWriter, FakeCursor, Listener]:
    capturer = capturer or FakeCapturer()
    writer, cursor, listener = FakeWriter(), FakeCursor(), Listener()
    service = RecorderService(capturer, writer, cursor)
    service.add_listener(listener)
    return service, capturer, writer, cursor, listener


def test_start_opens_resources_with_even_region(
    settings: RecordingSettings, region: Region
) -> None:
    service, capturer, writer, _, listener = make()
    path = service.start(region, settings)
    try:
        assert service.state is RecorderState.RECORDING
        assert capturer.opened
        assert writer.opened_with == (path, 100, 50, 60)
        assert listener.states == [RecorderState.RECORDING]
    finally:
        service.stop()


def test_records_frames_and_stop_releases_resources(
    settings: RecordingSettings, region: Region
) -> None:
    service, capturer, writer, cursor, listener = make()
    service.start(region, settings)
    wait_until(lambda: writer.frames >= 5)
    result = service.stop()

    assert result is not None
    assert service.state is RecorderState.IDLE
    assert writer.closed and capturer.closed
    assert cursor.draws >= 5
    assert listener.states == [RecorderState.RECORDING, RecorderState.IDLE]


def test_cursor_not_drawn_when_disabled(tmp_path: Path, region: Region) -> None:
    service, _, writer, cursor, _ = make()
    service.start(region, RecordingSettings(fps=60, output_dir=tmp_path, record_cursor=False))
    wait_until(lambda: writer.frames >= 3)
    service.stop()
    assert cursor.draws == 0


def test_pause_stops_frames_and_resume_continues(
    settings: RecordingSettings, region: Region
) -> None:
    service, _, writer, _, _ = make()
    service.start(region, settings)
    wait_until(lambda: writer.frames >= 3)

    service.pause()
    assert service.state is RecorderState.PAUSED
    time.sleep(0.1)  # let an in-flight iteration finish
    frozen = writer.frames
    time.sleep(0.3)
    assert writer.frames == frozen

    service.resume()
    assert service.state is RecorderState.RECORDING
    wait_until(lambda: writer.frames > frozen + 2)
    service.stop()


def test_pause_time_is_not_counted_in_video_duration(
    settings: RecordingSettings, region: Region
) -> None:
    service, _, writer, _, _ = make()
    service.start(region, settings)
    wait_until(lambda: writer.frames >= 3)
    service.pause()
    time.sleep(0.5)
    service.resume()
    time.sleep(0.1)
    service.stop()
    # 0.5 s pause at 60 fps would add ~30 frames if it were recorded.
    assert service.elapsed_seconds < 0.5


def test_cannot_start_twice(settings: RecordingSettings, region: Region) -> None:
    service, *_ = make()
    service.start(region, settings)
    try:
        with pytest.raises(RecorderError):
            service.start(region, settings)
    finally:
        service.stop()


def test_startup_failure_raises_and_leaves_service_idle(
    settings: RecordingSettings, region: Region
) -> None:
    service, _, writer, _, _ = make(FakeCapturer(fail_on_open=True))
    with pytest.raises(RecorderError):
        service.start(region, settings)
    assert service.state is RecorderState.IDLE
    assert writer.opened_with is None


def test_runtime_failure_closes_resources_and_notifies(
    settings: RecordingSettings, region: Region
) -> None:
    service, capturer, writer, _, listener = make(FakeCapturer(fail_after=3))
    service.start(region, settings)
    assert listener.error_event.wait(3)
    wait_until(lambda: service.state is RecorderState.IDLE and writer.closed)
    assert capturer.closed
    assert service.stop() is None


def test_stop_when_idle_is_noop() -> None:
    service, *_ = make()
    assert service.stop() is None


def test_existing_file_is_not_overwritten(settings: RecordingSettings, region: Region) -> None:
    fixed = RecordingSettings(fps=60, output_dir=settings.output_dir, filename_template="clip")
    (settings.output_dir / "clip.mp4").write_bytes(b"x")
    service, *_ = make()
    path = service.start(region, fixed)
    service.stop()
    assert path.name == "clip_1.mp4"


def test_region_can_be_moved_while_paused_and_capture_follows(
    settings: RecordingSettings,
) -> None:
    service, capturer, writer, cursor, _ = make()
    original = Region(10, 20, 100, 50)
    service.start(original, settings)
    wait_until(lambda: writer.frames >= 3)

    service.pause()
    service.move_region(300, 400)
    moved = Region(300, 400, 100, 50)
    service.resume()
    wait_until(lambda: capturer.regions[-1] == moved)
    service.stop()

    assert set(capturer.regions) == {original, moved}  # size never changed
    assert capturer.regions.index(moved) > capturer.regions.index(original)


@pytest.mark.parametrize("state", ["idle", "recording"])
def test_move_region_is_rejected_unless_paused(
    state: str, settings: RecordingSettings, region: Region
) -> None:
    service, *_ = make()
    if state == "recording":
        service.start(region, settings)
    try:
        with pytest.raises(RecorderError):
            service.move_region(1, 2)
    finally:
        service.stop()


def test_elapsed_seconds_is_kept_after_stop(settings: RecordingSettings, region: Region) -> None:
    service, _, writer, _, _ = make()
    service.start(region, settings)
    wait_until(lambda: writer.frames >= 6)
    service.stop()
    assert service.elapsed_seconds >= 6 / 60
