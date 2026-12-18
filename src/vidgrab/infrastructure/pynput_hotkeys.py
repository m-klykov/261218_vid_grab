from __future__ import annotations

from collections.abc import Callable

from pynput import keyboard

from vidgrab.domain.models import Hotkeys, SettingsError


class PynputHotkeyService:
    """Global hotkeys via pynput. Callbacks run on pynput's listener thread."""

    def __init__(self) -> None:
        self._listener: keyboard.GlobalHotKeys | None = None

    def start(
        self,
        hotkeys: Hotkeys,
        on_start_stop: Callable[[], None],
        on_pause_resume: Callable[[], None],
    ) -> None:
        self.stop()
        try:
            listener = keyboard.GlobalHotKeys(
                {hotkeys.start_stop: on_start_stop, hotkeys.pause_resume: on_pause_resume}
            )
        except ValueError as exc:
            raise SettingsError(f"Invalid hotkey: {exc}") from exc
        listener.daemon = True
        listener.start()
        self._listener = listener

    def stop(self) -> None:
        if self._listener is not None:
            self._listener.stop()
            self._listener = None
