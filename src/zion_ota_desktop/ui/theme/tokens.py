"""Design tokens. One accent colour; semantic colours (ok / warn / danger) are for state only."""
from __future__ import annotations

LIGHT = {
    "bg": "#F5F5F7", "surface": "#FFFFFF", "border": "#D1D1D6", "text": "#1D1D1F", "text2": "#6E6E73",
    "accent": "#007AFF", "on_accent": "#FFFFFF", "hover": "#EFEFF4", "pressed": "#E3E3E8",
    "ok": "#1E7B34", "warn": "#A05A00", "danger": "#D70015", "icon": "#8E8E93",
    "ok_bg": "#E4F5E8", "warn_bg": "#FFF1DB", "danger_bg": "#FFE6E8", "info_bg": "#E6F0FF",
}
DARK = {
    "bg": "#1C1C1E", "surface": "#2C2C2E", "border": "#3A3A3C", "text": "#F5F5F7", "text2": "#98989D",
    "accent": "#0A84FF", "on_accent": "#FFFFFF", "hover": "#3A3A3C", "pressed": "#48484A",
    "ok": "#30D158", "warn": "#FF9F0A", "danger": "#FF6961", "icon": "#98989D",
    "ok_bg": "#17321F", "warn_bg": "#3A2A0B", "danger_bg": "#3D1B1D", "info_bg": "#10284A",
}

FONT_FAMILIES = ["SF Pro Text", "Helvetica Neue", "Segoe UI", "Ubuntu", "Cantarell", "Noto Sans",
                 "DejaVu Sans", "sans-serif"]
