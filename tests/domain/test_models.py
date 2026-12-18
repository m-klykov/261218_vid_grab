from pathlib import Path

import pytest

from vidgrab.domain.models import Hotkeys, RecordingSettings, Region, SettingsError


class TestRegion:
    def test_from_points_normalizes_drag_direction(self) -> None:
        assert Region.from_points(110, 90, 10, 20) == Region(10, 20, 100, 70)

    @pytest.mark.parametrize("w,h", [(0, 10), (10, 0), (-1, 5)])
    def test_rejects_non_positive_size(self, w: int, h: int) -> None:
        with pytest.raises(ValueError):
            Region(0, 0, w, h)

    def test_with_even_size_rounds_down(self) -> None:
        assert Region(5, 6, 101, 51).with_even_size() == Region(5, 6, 100, 50)

    def test_with_even_size_keeps_minimum_two(self) -> None:
        assert Region(0, 0, 1, 1).with_even_size() == Region(0, 0, 2, 2)


class TestRecordingSettings:
    def test_defaults_are_valid(self) -> None:
        assert RecordingSettings().fps == 30

    @pytest.mark.parametrize("fps", [0, -5, 61])
    def test_rejects_bad_fps(self, fps: int) -> None:
        with pytest.raises(SettingsError):
            RecordingSettings(fps=fps)

    @pytest.mark.parametrize("name", ["", "   ", "a/b", "a:b", "what?"])
    def test_rejects_bad_filename(self, name: str) -> None:
        with pytest.raises(SettingsError):
            RecordingSettings(filename_template=name)

    def test_rejects_equal_hotkeys(self) -> None:
        with pytest.raises(SettingsError):
            RecordingSettings(hotkeys=Hotkeys("<f9>", "<f9>"))

    def test_build_output_path_substitutes_timestamp(self) -> None:
        settings = RecordingSettings(output_dir=Path("out"), filename_template="rec_{timestamp}")
        assert settings.build_output_path("123") == Path("out") / "rec_123.mp4"
