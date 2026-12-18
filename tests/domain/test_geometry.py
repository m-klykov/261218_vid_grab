import pytest

from vidgrab.domain.geometry import (
    MIN_REGION_SIDE,
    ResizeHandle,
    centered_region,
    move_region,
    resize_region,
)
from vidgrab.domain.models import Region

BOUNDS = Region(0, 0, 1920, 1080)
START = Region(500, 400, 400, 300)  # edges: left 500, right 900, top 400, bottom 700


class TestMove:
    def test_moves_without_changing_size(self) -> None:
        assert move_region(START, 30, -20, BOUNDS) == Region(530, 380, 400, 300)

    @pytest.mark.parametrize(
        "dx,dy,expected",
        [
            (-9999, 0, Region(0, 400, 400, 300)),
            (9999, 0, Region(1520, 400, 400, 300)),
            (0, -9999, Region(500, 0, 400, 300)),
            (0, 9999, Region(500, 780, 400, 300)),
        ],
    )
    def test_is_clamped_to_bounds(self, dx: int, dy: int, expected: Region) -> None:
        assert move_region(START, dx, dy, BOUNDS) == expected

    def test_respects_bounds_with_offset_origin(self) -> None:
        second_monitor = Region(1920, 0, 1280, 720)
        assert move_region(Region(2000, 10, 100, 100), -500, 0, second_monitor).x == 1920


class TestResize:
    @pytest.mark.parametrize(
        "handle,dx,dy,expected",
        [
            (ResizeHandle.E, 50, 999, Region(500, 400, 450, 300)),
            (ResizeHandle.W, -50, 999, Region(450, 400, 450, 300)),
            (ResizeHandle.S, 999, 40, Region(500, 400, 400, 340)),
            (ResizeHandle.N, 999, -40, Region(500, 360, 400, 340)),
            (ResizeHandle.SE, 20, 10, Region(500, 400, 420, 310)),
            (ResizeHandle.NW, -20, -10, Region(480, 390, 420, 310)),
            (ResizeHandle.NE, 20, -10, Region(500, 390, 420, 310)),
            (ResizeHandle.SW, -20, 10, Region(480, 400, 420, 310)),
        ],
    )
    def test_each_handle_moves_only_its_edges(
        self, handle: ResizeHandle, dx: int, dy: int, expected: Region
    ) -> None:
        assert resize_region(START, handle, dx, dy, BOUNDS) == expected

    def test_shrinking_stops_at_minimum_size(self) -> None:
        result = resize_region(START, ResizeHandle.E, -9999, 0, BOUNDS)
        assert result == Region(500, 400, MIN_REGION_SIDE, 300)
        result = resize_region(START, ResizeHandle.NW, 9999, 9999, BOUNDS)
        assert (result.width, result.height) == (MIN_REGION_SIDE, MIN_REGION_SIDE)
        assert (result.x + result.width, result.y + result.height) == (900, 700)

    def test_growing_stops_at_bounds(self) -> None:
        result = resize_region(START, ResizeHandle.SE, 9999, 9999, BOUNDS)
        assert result == Region(500, 400, 1420, 680)
        result = resize_region(START, ResizeHandle.NW, -9999, -9999, BOUNDS)
        assert result == Region(0, 0, 900, 700)

    def test_odd_result_is_made_even_keeping_fixed_edge(self) -> None:
        east = resize_region(START, ResizeHandle.E, 1, 0, BOUNDS)
        assert east == Region(500, 400, 400, 300)  # 401 -> 400, left edge fixed
        west = resize_region(START, ResizeHandle.W, -1, 0, BOUNDS)
        assert west.x + west.width == 900 and west.width % 2 == 0

    @pytest.mark.parametrize("handle", list(ResizeHandle))
    @pytest.mark.parametrize("dx,dy", [(7, -13), (-101, 55), (333, 333), (-999, -999)])
    def test_result_is_always_valid(self, handle: ResizeHandle, dx: int, dy: int) -> None:
        r = resize_region(START, handle, dx, dy, BOUNDS)
        assert r.width % 2 == 0 and r.height % 2 == 0
        assert r.width >= MIN_REGION_SIDE and r.height >= MIN_REGION_SIDE
        assert r.x >= 0 and r.y >= 0
        assert r.x + r.width <= 1920 and r.y + r.height <= 1080


class TestCenteredRegion:
    def test_is_centred_in_the_bounds(self) -> None:
        assert centered_region(BOUNDS, 640, 360) == Region(640, 360, 640, 360)

    def test_respects_the_bounds_origin(self) -> None:
        second = Region(1920, 0, 1280, 720)
        assert centered_region(second, 640, 360) == Region(2240, 180, 640, 360)

    def test_is_shrunk_to_fit_small_bounds_and_kept_even(self) -> None:
        r = centered_region(Region(0, 0, 301, 201), 640, 360)
        assert (r.width, r.height) == (300, 200)

    def test_never_smaller_than_the_minimum(self) -> None:
        r = centered_region(Region(0, 0, 10, 10), 640, 360)
        assert (r.width, r.height) == (MIN_REGION_SIDE, MIN_REGION_SIDE)
