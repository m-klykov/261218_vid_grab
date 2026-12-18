"""End-to-end: real screen capture + cursor overlay + ffmpeg encoding."""

import time
from pathlib import Path

import imageio_ffmpeg

from vidgrab.application.recorder import RecorderService
from vidgrab.domain.models import RecorderState, RecordingSettings, Region
from vidgrab.infrastructure.ffmpeg_writer import FfmpegVideoWriter
from vidgrab.infrastructure.mss_capturer import MssScreenCapturer
from vidgrab.infrastructure.win_cursor import WinCursorOverlay


def test_records_real_screen_to_mp4_with_correct_duration(tmp_path: Path) -> None:
    service = RecorderService(
        MssScreenCapturer(), FfmpegVideoWriter(preset="ultrafast"), WinCursorOverlay()
    )
    settings = RecordingSettings(fps=15, output_dir=tmp_path)

    path = service.start(Region(0, 0, 321, 241), settings)  # odd size -> trimmed to even
    time.sleep(1.0)
    service.pause()
    time.sleep(1.0)  # must not appear in the video
    service.resume()
    time.sleep(1.0)
    assert service.stop() == path
    assert service.state is RecorderState.IDLE

    frames, seconds = imageio_ffmpeg.count_frames_and_secs(str(path))
    assert 2.0 <= seconds <= 3.0, f"expected ~2 s of video, got {seconds}"
    assert abs(frames - seconds * 15) <= 2


def test_region_moved_while_paused_keeps_a_valid_fixed_size_video(tmp_path: Path) -> None:
    service = RecorderService(
        MssScreenCapturer(), FfmpegVideoWriter(preset="ultrafast"), WinCursorOverlay()
    )
    path = service.start(Region(0, 0, 320, 240), RecordingSettings(fps=15, output_dir=tmp_path))
    time.sleep(0.8)
    service.pause()
    service.move_region(60, 40)
    service.resume()
    time.sleep(0.8)
    service.stop()

    frames, seconds = imageio_ffmpeg.count_frames_and_secs(str(path))
    assert 1.4 <= seconds <= 2.2, f"expected ~1.6 s of video, got {seconds}"
    reader = imageio_ffmpeg.read_frames(str(path))
    meta = next(reader)
    reader.close()
    assert meta["size"] == (320, 240)  # the frame size never changes mid-video
