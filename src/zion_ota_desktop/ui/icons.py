"""Stroke icons as inline SVG, recoloured at render time (crisp on HiDPI)."""
from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_PATHS = {
    "device": '<rect x="5" y="5" width="14" height="14" rx="2"/><path d="M9 1v4M15 1v4M9 19v4M15 19v4M1 9h4M1 15h4M19 9h4M19 15h4"/><rect x="9" y="9" width="6" height="6"/>',
    "layout": '<rect x="3" y="4" width="18" height="6" rx="1.5"/><rect x="3" y="14" width="8" height="6" rx="1.5"/><rect x="13" y="14" width="8" height="6" rx="1.5"/>',
    "flash": '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
    "log": '<path d="M5 4h14M5 9h14M5 14h10M5 19h14"/>',
}


def icon(name: str, color: str, size: int = 24, dpr: float = 2.0) -> QIcon:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{_PATHS[name]}</svg>')
    r = QSvgRenderer(QByteArray(svg.encode()))
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    r.render(p, QRectF(0, 0, size * dpr, size * dpr))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return QIcon(pm)


def icon_states(name: str, off_color: str, on_color: str, size: int = 24) -> QIcon:
    """One QIcon that shows `off_color` normally and `on_color` when the button is checked."""
    out = QIcon()
    for color, state in ((off_color, QIcon.Off), (on_color, QIcon.On)):
        pm = icon(name, color, size).pixmap(size, size)
        out.addPixmap(pm, QIcon.Normal, state)
    return out
