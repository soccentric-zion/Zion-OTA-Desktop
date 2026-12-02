"""StepTimeline: Verify → Write → Finalize → Reboot → Confirm, lit up as the flow progresses."""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from zion_ota_desktop.ui.theme import Theme

STEPS = ["Upload", "Verify", "Write", "Finalize", "Reboot", "Confirm"]


class StepTimeline(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.current = -1       # index of the active step; steps before it are done
        self.failed = False
        self.setMinimumHeight(56)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName("Progress steps")

    def sizeHint(self) -> QSize:
        return QSize(560, 56)

    def set_step(self, index: int, failed: bool = False) -> None:
        self.current, self.failed = index, failed
        self.setAccessibleDescription(
            "no step active" if index < 0 else f"{STEPS[min(index, len(STEPS) - 1)]}{' failed' if failed else ''}")
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = Theme.t
        n = len(STEPS)
        col_w = self.width() / n
        font = QFont(self.font()); font.setPointSizeF(9.0)
        fm = QFontMetrics(font)
        for i, name in enumerate(STEPS):
            cx = col_w * i + col_w / 2
            done = i < self.current or (self.current >= len(STEPS))
            active = i == self.current
            color = QColor(t["danger"] if (active and self.failed) else t["accent"] if active else t["ok"] if done else t["border"])
            if i < n - 1:
                p.setPen(QPen(QColor(t["ok"] if done else t["border"]), 2))
                p.drawLine(int(cx + 12), 14, int(cx + col_w - 12), 14)
            p.setPen(Qt.NoPen)
            p.setBrush(color if (done or active) else QColor(t["surface"]))
            p.setPen(QPen(color, 2))
            p.drawEllipse(QRectF(cx - 8, 6, 16, 16))
            if done:
                p.setPen(QPen(QColor(t["on_accent"]), 2))
                p.drawLine(int(cx - 4), 14, int(cx - 1), 17)
                p.drawLine(int(cx - 1), 17, int(cx + 4), 11)
            p.setFont(font)
            p.setPen(QColor(t["text"] if (active or done) else t["text2"]))
            p.drawText(QRectF(cx - col_w / 2 + 4, 28, col_w - 8, fm.height() + 4), Qt.AlignCenter,
                       fm.elidedText(name, Qt.ElideRight, int(col_w - 8)))
