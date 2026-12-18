from __future__ import annotations

from collections.abc import Callable

from vidgrab.domain.geometry import MIN_REGION_SIDE
from vidgrab.domain.models import Region
from vidgrab.presentation.interfaces import IRegionSelectorView

MIN_SIDE = MIN_REGION_SIDE
"""Selections smaller than this (in px) are treated as an accidental click."""


class RegionPresenter:
    """Turns drag events from the overlay into a `Region`. Implements `RegionPicker`."""

    def __init__(self, view: IRegionSelectorView) -> None:
        self._view = view
        self._anchor: tuple[int, int] | None = None
        self._on_selected: Callable[[Region], None] | None = None
        self._on_cancelled: Callable[[], None] | None = None
        view.bind(self)

    # -- RegionPicker --------------------------------------------------------------------

    def pick(self, on_selected: Callable[[Region], None], on_cancelled: Callable[[], None]) -> None:
        self._on_selected = on_selected
        self._on_cancelled = on_cancelled
        self._anchor = None
        self._view.show_selection(None)
        self._view.open()

    # -- view events ---------------------------------------------------------------------

    def on_press(self, x: int, y: int) -> None:
        self._anchor = (x, y)
        self._view.show_selection(None)

    def on_move(self, x: int, y: int) -> None:
        if self._anchor is not None:
            self._view.show_selection(self._region_to(x, y))

    def on_release(self, x: int, y: int) -> None:
        if self._anchor is None:
            return
        region = self._region_to(x, y)
        self._anchor = None
        if region.width < MIN_SIDE or region.height < MIN_SIDE:
            self._view.show_selection(None)  # too small: let the user try again
            return
        self._finish(region)

    def on_cancel(self) -> None:
        self._finish(None)

    # -- internals -----------------------------------------------------------------------

    def _region_to(self, x: int, y: int) -> Region:
        assert self._anchor is not None
        ax, ay = self._anchor
        # Region needs a positive size: a zero-size drag is widened to 1px (then < MIN_SIDE).
        return Region.from_points(ax, ay, x if x != ax else x + 1, y if y != ay else y + 1)

    def _finish(self, region: Region | None) -> None:
        self._view.close()
        on_selected, on_cancelled = self._on_selected, self._on_cancelled
        self._on_selected = self._on_cancelled = None
        if region is not None and on_selected is not None:
            on_selected(region)
        elif region is None and on_cancelled is not None:
            on_cancelled()
