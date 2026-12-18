from __future__ import annotations

import os
from pathlib import Path

from vidgrab.domain.models import FileOpenError


class WindowsFileOpener:
    """Opens paths with the application Windows associates with them."""

    def open_path(self, path: Path) -> None:
        try:
            if not path.exists():
                if path.suffix:  # a missing file is an error; a missing folder is created
                    raise FileNotFoundError(f"{path} does not exist")
                path.mkdir(parents=True, exist_ok=True)
            os.startfile(path)  # type: ignore[attr-defined,unused-ignore]
        except OSError as exc:
            raise FileOpenError(f"Cannot open {path}: {exc}") from exc
