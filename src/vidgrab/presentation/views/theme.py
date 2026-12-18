"""Colours shared by the header bar and the region frame, so they read as one widget."""

from vidgrab.domain.models import RecorderState

STATE_COLORS: dict[RecorderState, str] = {
    RecorderState.IDLE: "#9aa0a6",  # gray: ready
    RecorderState.RECORDING: "#e53935",  # red
    RecorderState.PAUSED: "#fbc02d",  # amber
}
