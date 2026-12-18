from pathlib import Path

import numpy as np
import pytest

from vidgrab.domain.models import Hotkeys, RecordingSettings, Region, SettingsError
from vidgrab.infrastructure.ffmpeg_writer import FfmpegVideoWriter
from vidgrab.infrastructure.json_settings import JsonSettingsRepository
from vidgrab.infrastructure.mss_capturer import MssScreenCapturer


class TestJsonSettingsRepository:
    def test_missing_file_gives_defaults(self, tmp_path: Path) -> None:
        assert JsonSettingsRepository(tmp_path / "s.json").load() == RecordingSettings()

    def test_roundtrip(self, tmp_path: Path) -> None:
        repo = JsonSettingsRepository(tmp_path / "nested" / "s.json")
        settings = RecordingSettings(
            fps=24,
            output_dir=tmp_path / "out",
            filename_template="clip_{timestamp}",
            record_cursor=False,
            hotkeys=Hotkeys("<ctrl>+<f1>", "<ctrl>+<f2>"),
        )
        repo.save(settings)
        assert repo.load() == settings

    @pytest.mark.parametrize("content", ["not json", "[]", '{"fps": 999}', '{"fps": "abc"}'])
    def test_corrupted_or_invalid_file_gives_defaults(self, tmp_path: Path, content: str) -> None:
        path = tmp_path / "s.json"
        path.write_text(content, encoding="utf-8")
        assert JsonSettingsRepository(path).load() == RecordingSettings()

    def test_save_failure_raises_settings_error(self, tmp_path: Path) -> None:
        blocker = tmp_path / "file"
        blocker.write_text("x")
        with pytest.raises(SettingsError):
            JsonSettingsRepository(blocker / "s.json").save(RecordingSettings())


def test_ffmpeg_writer_produces_playable_mp4(tmp_path: Path) -> None:
    path = tmp_path / "out.mp4"
    writer = FfmpegVideoWriter(preset="ultrafast")
    writer.open(path, 64, 48, 10)
    try:
        for i in range(10):
            writer.write(np.full((48, 64, 3), i * 20, dtype=np.uint8))
    finally:
        writer.close()
    data = path.read_bytes()
    assert len(data) > 500
    assert b"ftyp" in data[:32]  # MP4 container signature


def test_ffmpeg_writer_rejects_odd_size(tmp_path: Path) -> None:
    from vidgrab.domain.models import RecorderError

    with pytest.raises(RecorderError):
        FfmpegVideoWriter().open(tmp_path / "x.mp4", 63, 48, 10)


def test_mss_capturer_returns_rgb_frame_of_requested_size() -> None:
    capturer = MssScreenCapturer()
    capturer.open()
    try:
        frame = capturer.grab(Region(0, 0, 40, 30))
    finally:
        capturer.close()
    assert frame.shape == (30, 40, 3)
    assert frame.dtype == np.uint8
    assert frame.flags.writeable
    assert frame.flags.c_contiguous  # required to pipe frames into ffmpeg
