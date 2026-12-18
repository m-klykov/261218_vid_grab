from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from vidgrab.domain.models import Hotkeys, RecordingSettings, SettingsError

log = logging.getLogger(__name__)


def default_settings_path() -> Path:
    base = os.environ.get("APPDATA")
    root = Path(base) if base else Path.home() / ".config"
    return root / "vidgrab" / "settings.json"


class JsonSettingsRepository:
    def __init__(self, path: Path | None = None) -> None:
        self._path = path or default_settings_path()

    def load(self) -> RecordingSettings:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("settings root must be a JSON object")
            return self._from_dict(raw)
        except FileNotFoundError:
            return RecordingSettings()
        except (OSError, ValueError, TypeError, KeyError, SettingsError) as exc:
            log.warning("Ignoring invalid settings file %s: %s", self._path, exc)
            return RecordingSettings()

    def save(self, settings: RecordingSettings) -> None:
        data = {
            "fps": settings.fps,
            "output_dir": str(settings.output_dir),
            "filename_template": settings.filename_template,
            "record_cursor": settings.record_cursor,
            "hotkeys": {
                "start_stop": settings.hotkeys.start_stop,
                "pause_resume": settings.hotkeys.pause_resume,
            },
        }
        tmp = self._path.with_suffix(".tmp")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self._path)  # atomic: never leaves a half-written settings file
        except OSError as exc:
            raise SettingsError(f"Cannot save settings: {exc}") from exc

    @staticmethod
    def _from_dict(raw: dict[str, Any]) -> RecordingSettings:
        defaults = RecordingSettings()
        hotkeys = raw.get("hotkeys", {})
        if not isinstance(hotkeys, dict):
            raise ValueError("'hotkeys' must be an object")
        return RecordingSettings(
            fps=int(raw.get("fps", defaults.fps)),
            output_dir=Path(raw.get("output_dir", defaults.output_dir)),
            filename_template=str(raw.get("filename_template", defaults.filename_template)),
            record_cursor=bool(raw.get("record_cursor", defaults.record_cursor)),
            hotkeys=Hotkeys(
                start_stop=str(hotkeys.get("start_stop", defaults.hotkeys.start_stop)),
                pause_resume=str(hotkeys.get("pause_resume", defaults.hotkeys.pause_resume)),
            ),
        )
