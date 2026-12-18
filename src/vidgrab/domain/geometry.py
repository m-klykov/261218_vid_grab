"""Pure geometry for moving/resizing the capture region (physical pixels)."""

from __future__ import annotations

from enum import Enum

from vidgrab.domain.models import Region

MIN_REGION_SIDE = 64
"""Smallest width/height a region can be resized to. Must be even."""


class ResizeHandle(Enum):
    N = "n"
    S = "s"
    E = "e"
    W = "w"
    NE = "ne"
    NW = "nw"
    SE = "se"
    SW = "sw"

    @property
    def moves_left(self) -> bool:
        return self in (ResizeHandle.W, ResizeHandle.NW, ResizeHandle.SW)

    @property
    def moves_right(self) -> bool:
        return self in (ResizeHandle.E, ResizeHandle.NE, ResizeHandle.SE)

    @property
    def moves_top(self) -> bool:
        return self in (ResizeHandle.N, ResizeHandle.NE, ResizeHandle.NW)

    @property
    def moves_bottom(self) -> bool:
        return self in (ResizeHandle.S, ResizeHandle.SE, ResizeHandle.SW)


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(value, high))


def move_region(region: Region, dx: int, dy: int, bounds: Region) -> Region:
    """Translate `region` by (dx, dy), keeping its size and staying inside `bounds`."""
    x = _clamp(region.x + dx, bounds.x, bounds.x + bounds.width - region.width)
    y = _clamp(region.y + dy, bounds.y, bounds.y + bounds.height - region.height)
    return Region(x, y, region.width, region.height)


def _resize_axis(
    start: int,
    end: int,
    moves_start: bool,
    moves_end: bool,
    delta: int,
    low: int,
    high: int,
    min_side: int,
) -> tuple[int, int]:
    if moves_start:
        start = _clamp(start + delta, low, end - min_side)
    if moves_end:
        end = _clamp(end + delta, start + min_side, high)
    if (moves_start or moves_end) and (end - start) % 2:  # H.264 needs even sizes
        if moves_start:
            start += 1
        else:
            end -= 1
    return start, end


def resize_region(
    region: Region,
    handle: ResizeHandle,
    dx: int,
    dy: int,
    bounds: Region,
    min_side: int = MIN_REGION_SIDE,
) -> Region:
    """Drag `handle` of `region` by (dx, dy). The opposite edges stay fixed; the result
    stays inside `bounds`, is at least `min_side` wide/high and has even dimensions."""
    left, right = _resize_axis(
        region.x,
        region.x + region.width,
        handle.moves_left,
        handle.moves_right,
        dx,
        bounds.x,
        bounds.x + bounds.width,
        min_side,
    )
    top, bottom = _resize_axis(
        region.y,
        region.y + region.height,
        handle.moves_top,
        handle.moves_bottom,
        dy,
        bounds.y,
        bounds.y + bounds.height,
        min_side,
    )
    return Region(left, top, right - left, bottom - top)


def centered_region(bounds: Region, width: int, height: int) -> Region:
    """A `width` x `height` region centred in `bounds`, shrunk to fit if needed and
    kept even-sized (but never below `MIN_REGION_SIDE`)."""
    w = max(min(width, bounds.width) & ~1, MIN_REGION_SIDE)
    h = max(min(height, bounds.height) & ~1, MIN_REGION_SIDE)
    return Region(bounds.x + (bounds.width - w) // 2, bounds.y + (bounds.height - h) // 2, w, h)
