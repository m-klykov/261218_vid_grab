"""Built-in vector icons (inline SVG), rendered crisp at any DPI."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

LIGHT = "#e8eaed"
RED = "#ff5252"
DISABLED = "#5f6368"

_RENDER_SIZE = 96

# Bodies for a 24x24 viewBox. `{c}` is replaced with the icon colour.
_FOLDER_PATH = "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"
_STROKE = 'fill="none" stroke="{c}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"'
_BODIES: dict[str, str] = {
    "record": '<circle cx="12" cy="12" r="7" fill="{c}"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="1.5" fill="{c}"/>',
    "pause": '<rect x="6" y="5" width="4" height="14" rx="1" fill="{c}"/>'
    '<rect x="14" y="5" width="4" height="14" rx="1" fill="{c}"/>',
    "resume": '<path d="M8 5v14l11-7z" fill="{c}"/>',
    "play_last": f'<rect x="3" y="5" width="18" height="14" rx="2.5" {_STROKE}/>'
    '<path d="M10 9v6l5-3z" fill="{c}"/>',
    "folder": f'<path d="{_FOLDER_PATH}" {_STROKE}/>',
    "region": f'<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5" {_STROKE}/>',
    "settings": f'<path d="M4 7h9M17 7h3M4 12h3M11 12h9M4 17h11M19 17h1" {_STROKE}/>'
    f'<circle cx="15" cy="7" r="2" {_STROKE}/><circle cx="9" cy="12" r="2" {_STROKE}/>'
    f'<circle cx="17" cy="17" r="2" {_STROKE}/>',
    "minimize": f'<path d="M6 17h12" {_STROKE}/>',
    "close": f'<path d="M6 6l12 12M18 6L6 18" {_STROKE}/>',
}


def _render(name: str, color: str) -> QPixmap:
    body = _BODIES[name].replace("{c}", color)
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">{body}</svg>'
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmap = QPixmap(_RENDER_SIZE, _RENDER_SIZE)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return pixmap


def make_icon(name: str, color: str = LIGHT) -> QIcon:
    icon = QIcon(_render(name, color))
    # Qt's automatic "disabled" look is too faint on a dark bar; draw our own.
    icon.addPixmap(_render(name, DISABLED), QIcon.Mode.Disabled)
    return icon
