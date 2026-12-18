"""Sizes (logical pixels) shared by the header bar and the region frame."""

FRAME_MARGIN = 10
"""The frame window extends this far beyond the captured region on every side."""

FRAME_GAP = 1
"""Free space kept between the captured region and the drawn border, so rounding
errors at fractional DPI scales can never put frame pixels into the recording."""

FRAME_BORDER = 3
"""Thickness of the visible border, drawn outside the gap."""

CORNER_ZONE = 14
"""Size of the square hit zones in the corners of the frame."""

HEADER_BORDER = 2
"""Thickness of the header bar's outline (same colour as the frame, but thinner)."""
