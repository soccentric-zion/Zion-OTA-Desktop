from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QGuiApplication, QPalette
from PySide6.QtCore import Qt

from . import qss, tokens


class Theme:
    """Holds the active token set; widgets that paint themselves read `Theme.t`."""
    mode = "system"          # system | light | dark
    t = tokens.LIGHT
    dark = False

    @classmethod
    def system_is_dark(cls) -> bool:
        try:
            return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
        except AttributeError:
            return False

    @classmethod
    def apply(cls, app, mode: str | None = None) -> None:
        if mode:
            cls.mode = mode
        cls.dark = cls.system_is_dark() if cls.mode == "system" else cls.mode == "dark"
        cls.t = tokens.DARK if cls.dark else tokens.LIGHT
        app.setStyle("Fusion")                       # consistent base on all three OSes
        pal = QPalette()
        pal.setColor(QPalette.Window, QColor(cls.t["bg"]))
        pal.setColor(QPalette.WindowText, QColor(cls.t["text"]))
        pal.setColor(QPalette.Base, QColor(cls.t["surface"]))
        pal.setColor(QPalette.Text, QColor(cls.t["text"]))
        pal.setColor(QPalette.Button, QColor(cls.t["surface"]))
        pal.setColor(QPalette.ButtonText, QColor(cls.t["text"]))
        pal.setColor(QPalette.Highlight, QColor(cls.t["accent"]))
        pal.setColor(QPalette.HighlightedText, QColor(cls.t["on_accent"]))
        pal.setColor(QPalette.PlaceholderText, QColor(cls.t["text2"]))
        app.setPalette(pal)
        f = QFont()
        f.setFamilies(tokens.FONT_FAMILIES)
        f.setPointSizeF(10.0)
        app.setFont(f)
        app.setStyleSheet(qss.build(cls.t))


def repolish(widget) -> None:
    """Re-evaluates the stylesheet after a dynamic property changed."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()
