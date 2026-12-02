"""One centralised stylesheet. Every rule is scoped by class + property or objectName: QLabel is a
QFrame in Qt, so a bare `QFrame { border }` would paint a border around every label."""
from __future__ import annotations


def build(t: dict) -> str:
    return f"""
QMainWindow, QDialog {{ background: {t['bg']}; }}
QWidget#page, QWidget#content, QWidget#pageBody {{ background: {t['bg']}; }}
QScrollArea#pageScroll {{ background: {t['bg']}; border: none; }}
QWidget#sidebar {{ background: {t['surface']}; border-right: 1px solid {t['border']}; }}
QStatusBar {{ background: {t['surface']}; color: {t['text2']}; border-top: 1px solid {t['border']}; }}
QStatusBar::item {{ border: none; }}

QLabel {{ color: {t['text']}; background: transparent; }}
QLabel[role="title"] {{ font-size: 22px; font-weight: 600; }}
QLabel[role="section"] {{ font-size: 16px; font-weight: 600; }}
QLabel[role="muted"] {{ color: {t['text2']}; font-size: 12px; }}
QLabel[role="body2"] {{ color: {t['text2']}; }}
QLabel[role="metric"] {{ font-size: 14px; font-weight: 500; }}
QLabel[role="dropzone"] {{ color: {t['text2']}; }}

QFrame#card {{ background: {t['surface']}; border: 1px solid {t['border']}; border-radius: 10px; }}
QFrame#dropzone {{ background: {t['surface']}; border: 1px dashed {t['icon']}; border-radius: 10px; }}
QFrame#dropzone[active="true"] {{ border: 1px dashed {t['accent']}; background: {t['info_bg']}; }}
QFrame#banner {{ border-radius: 8px; border: 1px solid {t['border']}; background: {t['info_bg']}; }}
QFrame#banner[kind="ok"] {{ background: {t['ok_bg']}; border-color: {t['ok']}; }}
QFrame#banner[kind="warn"] {{ background: {t['warn_bg']}; border-color: {t['warn']}; }}
QFrame#banner[kind="error"] {{ background: {t['danger_bg']}; border-color: {t['danger']}; }}
QFrame#banner[kind="info"] {{ background: {t['info_bg']}; border-color: {t['accent']}; }}
QLabel#bannerText {{ background: transparent; }}

QPushButton {{ min-height: 32px; padding: 0 16px; border-radius: 6px; border: 1px solid {t['border']};
    background: {t['surface']}; color: {t['text']}; font-weight: 500; }}
QPushButton:hover {{ background: {t['hover']}; }}
QPushButton:pressed {{ background: {t['pressed']}; }}
QPushButton:focus {{ border: 2px solid {t['accent']}; padding: 0 15px; }}
QPushButton:disabled {{ color: {t['text2']}; background: {t['bg']}; }}
QPushButton[role="primary"] {{ min-height: 40px; padding: 0 20px; background: {t['accent']}; color: {t['on_accent']}; border: 1px solid {t['accent']}; }}
QPushButton[role="primary"]:hover {{ background: {t['accent']}; border-color: {t['text']}; }}
QPushButton[role="primary"]:disabled {{ background: {t['border']}; border-color: {t['border']}; color: {t['text2']}; }}
QPushButton[role="danger"] {{ color: {t['danger']}; }}

QToolButton#navButton {{ min-height: 48px; border: none; border-radius: 8px; padding: 8px 16px; color: {t['text2']};
    background: transparent; text-align: left; font-weight: 500; }}
QToolButton#navButton:hover {{ background: {t['hover']}; }}
QToolButton#navButton:checked {{ background: {t['info_bg']}; color: {t['accent']}; }}
QToolButton#navButton:focus {{ border: 2px solid {t['accent']}; }}

QLineEdit, QSpinBox, QComboBox {{ min-height: 32px; padding: 0 8px; border: 1px solid {t['border']}; border-radius: 6px;
    background: {t['surface']}; color: {t['text']}; selection-background-color: {t['accent']}; selection-color: {t['on_accent']}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border: 2px solid {t['accent']}; padding: 0 7px; }}
QComboBox QAbstractItemView {{ background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']};
    selection-background-color: {t['accent']}; selection-color: {t['on_accent']}; }}
QCheckBox, QRadioButton {{ color: {t['text']}; spacing: 8px; background: transparent; }}
QCheckBox:focus, QRadioButton:focus {{ color: {t['accent']}; }}

QListWidget {{ background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']}; border-radius: 8px; padding: 8px; outline: none; }}
QListWidget::item {{ padding: 8px; border-radius: 6px; }}
QListWidget::item:hover {{ background: {t['hover']}; }}
QListWidget::item:selected {{ background: {t['accent']}; color: {t['on_accent']}; }}

QPlainTextEdit {{ background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']}; border-radius: 8px; padding: 8px;
    font-family: "SF Mono", "Menlo", "Consolas", "DejaVu Sans Mono", monospace; font-size: 12px; }}

QProgressBar {{ min-height: 8px; max-height: 8px; border: none; border-radius: 4px; background: {t['border']}; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {t['accent']}; border-radius: 4px; }}

QMenuBar {{ background: {t['surface']}; color: {t['text']}; border-bottom: 1px solid {t['border']}; }}
QMenuBar::item {{ padding: 4px 8px; background: transparent; }}
QMenuBar::item:selected {{ background: {t['hover']}; border-radius: 4px; }}
QMenu {{ background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']}; padding: 4px; }}
QMenu::item {{ padding: 6px 24px; border-radius: 4px; }}
QMenu::item:selected {{ background: {t['accent']}; color: {t['on_accent']}; }}
QMenu::item:disabled {{ color: {t['text2']}; }}
QMenu::separator {{ height: 1px; background: {t['border']}; margin: 4px 8px; }}

QScrollBar:vertical {{ background: transparent; width: 12px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {t['border']}; border-radius: 4px; min-height: 32px; margin: 2px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QToolTip {{ background: {t['surface']}; color: {t['text']}; border: 1px solid {t['border']}; padding: 4px 8px; }}
"""
