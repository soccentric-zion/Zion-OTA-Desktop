"""SlotDiagram: the A/B disk layout, painted. Click a standby slot to choose it as the target."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from zion_ota_desktop.core.proto import pb
from zion_ota_desktop.ui.theme import Theme
from zion_ota_desktop.util import humanize

HEALTH_TEXT = {
    pb.SLOT_HEALTH_CONFIRMED: ("Confirmed", "ok"),
    pb.SLOT_HEALTH_TRIAL: ("On trial", "warn"),
    pb.SLOT_HEALTH_PENDING_BOOT: ("Pending first boot", "warn"),
    pb.SLOT_HEALTH_FAILED: ("Failed", "danger"),
    pb.SLOT_HEALTH_UNKNOWN: ("Standby", "text2"),
}
MIN_SEG = {"boot": 112, "slot": 184, "home": 136}
GAP = 12
BADGE_H = 22


class SlotDiagram(QWidget):
    slotClicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout_msg = None
        self.target = pb.SLOT_UNSPECIFIED     # highlighted install target
        self.progress = -1                    # 0..100 while installing, else -1
        self._rects: list[tuple[QRectF, int]] = []
        self.setMinimumHeight(232)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)
        self.setAccessibleName("Disk layout")

    def sizeHint(self) -> QSize:
        return QSize(720, 232)

    def set_layout(self, lay) -> None:
        self.layout_msg = lay
        self.setAccessibleDescription(self._describe())
        self.setToolTip(self._describe())
        self.update()

    def set_target(self, slot: int) -> None:
        self.target = slot
        self.update()

    def set_progress(self, pct: int) -> None:
        self.progress = pct
        self.update()

    def _describe(self) -> str:
        l = self.layout_msg
        if not l:
            return "Not connected"
        def d(s):
            return (f"Slot {'A' if s.slot == pb.SLOT_A else 'B'}: "
                    f"{'running, ' if s.running else ''}{'next boot, ' if s.next_boot else ''}"
                    f"{HEALTH_TEXT.get(s.health, ('?', ''))[0]}, version {s.os_version or 'unknown'}")
        return "\n".join([d(l.slot_a), d(l.slot_b), f"/home {humanize.size(l.home.size_bytes)}, preserved during update"])

    # ---- geometry ----
    def _segments(self):
        l = self.layout_msg
        parts = [("boot", l.boot, None), ("rootfs-a", l.slot_a.partition, l.slot_a),
                 ("rootfs-b", l.slot_b.partition, l.slot_b), ("home", l.home, None)]
        kinds = ["boot", "slot", "slot", "home"]
        weights = [max(1.0, math.sqrt(max(p.size_bytes, 1) / (1 << 20))) for _, p, _ in parts]
        avail = self.width() - 2 * 16 - GAP * (len(parts) - 1)
        mins = [MIN_SEG[k] for k in kinds]
        # Start from the minimums; share what is left in proportion to size.
        spare = max(0.0, avail - sum(mins))
        widths = [m + spare * w / sum(weights) for m, w in zip(mins, weights)]
        if sum(widths) > avail:
            widths = [w * avail / sum(widths) for w in widths]
        x = 16.0
        out = []
        for (name, part, slot), w in zip(parts, widths):
            out.append((name, part, slot, QRectF(x, 56, w, 112)))
            x += w + GAP
        return out

    # ---- painting ----
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = Theme.t
        if not self.layout_msg:
            p.setPen(QColor(t["text2"]))
            p.drawText(self.rect(), Qt.AlignCenter, "Connect to a device to see its layout")
            return
        self._rects = []
        base = QFont(self.font())
        small = QFont(base); small.setPointSizeF(8.5)
        bold = QFont(base); bold.setBold(True)
        for name, part, slot, r in self._segments():
            running = bool(slot and slot.running)
            is_target = bool(slot) and not running and self.target == slot.slot
            border = QColor(t["accent"]) if is_target else QColor(t["ok"]) if running else QColor(t["border"])
            p.setPen(QPen(border, 2 if (is_target or running) else 1))
            p.setBrush(QColor(t["surface"]))
            p.drawRoundedRect(r, 10, 10)
            inner = r.adjusted(12, 12, -12, -12)
            # title
            p.setPen(QColor(t["text"])); p.setFont(bold)
            fm = QFontMetrics(bold)
            p.drawText(QRectF(inner.x(), inner.y(), inner.width(), fm.height()), Qt.AlignLeft | Qt.AlignVCenter,
                       fm.elidedText(self._title(name, slot), Qt.ElideRight, int(inner.width())))
            # size + usage
            p.setFont(small); fm = QFontMetrics(small)
            p.setPen(QColor(t["text2"]))
            size_txt = humanize.size(part.size_bytes) if part.size_bytes else "size unknown"
            p.drawText(QRectF(inner.x(), inner.y() + 24, inner.width(), fm.height()), Qt.AlignLeft | Qt.AlignVCenter,
                       fm.elidedText(size_txt + (f" · {part.fstype}" if part.fstype else ""), Qt.ElideRight, int(inner.width())))
            self._usage_bar(p, QRectF(inner.x(), inner.y() + 48, inner.width(), 8), part, running, is_target, t)
            p.setPen(QColor(t["text2"]))
            used_txt = f"{humanize.size(part.used_bytes)} used" if part.used_bytes else ("not mounted" if not part.mountpoint else "empty")
            if slot and is_target and 0 <= self.progress <= 100:
                used_txt = f"writing… {self.progress}%"
            p.drawText(QRectF(inner.x(), inner.y() + 62, inner.width(), fm.height()), Qt.AlignLeft | Qt.AlignVCenter,
                       fm.elidedText(used_txt, Qt.ElideRight, int(inner.width())))
            # badges above, health/notes below
            if slot:
                self._badges(p, r, slot, is_target, t, small)
                txt, kind = HEALTH_TEXT.get(slot.health, ("", "text2"))
                self._chip(p, QPointF(r.x(), r.bottom() + 12), txt, t[kind], small, filled=False)
                ver = f"v{slot.os_version}" if slot.os_version else "version unknown"
                p.setFont(small); p.setPen(QColor(t["text2"]))
                fm = QFontMetrics(small)
                p.drawText(QRectF(r.x(), r.bottom() + 40, r.width(), fm.height()), Qt.AlignLeft | Qt.AlignVCenter,
                           fm.elidedText(ver, Qt.ElideRight, int(r.width())))
                self._rects.append((r, slot.slot))
            elif name == "home":
                self._note(p, r, "Kept on update", t, small, lock=True)
            elif name == "boot":
                bs = self.layout_msg.boot_state
                note = "Rollback armed" if bs.upgrade_pending else "Bootloader markers"
                self._note(p, r, note, t, small)

    @staticmethod
    def _title(name, slot) -> str:
        if slot:
            return "Slot A" if slot.slot == pb.SLOT_A else "Slot B"
        return {"boot": "/boot", "home": "/home"}.get(name, name)

    def _usage_bar(self, p, r, part, running, is_target, t):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(t["border"]))
        p.drawRoundedRect(r, 4, 4)
        frac = (part.used_bytes / part.size_bytes) if part.size_bytes else 0
        if is_target and 0 <= self.progress <= 100:
            frac = self.progress / 100
        if frac > 0:
            p.setBrush(QColor(t["accent"] if is_target else t["ok"] if running else t["icon"]))
            p.drawRoundedRect(QRectF(r.x(), r.y(), max(8.0, r.width() * min(frac, 1.0)), r.height()), 4, 4)

    def _badges(self, p, r, slot, is_target, t, font):
        x = r.x()
        items = []
        if slot.running:
            items.append(("RUNNING", t["ok"], True))
        if slot.next_boot:
            items.append(("NEXT BOOT", t["accent"], False))
        if is_target:
            items.append(("TARGET", t["accent"], True))
        for txt, col, filled in items:
            x += self._chip(p, QPointF(x, r.y() - BADGE_H - 8), txt, col, font, filled) + 8

    def _chip(self, p, pos, text, color, font, filled) -> float:
        fm = QFontMetrics(font)
        w = fm.horizontalAdvance(text) + 16
        r = QRectF(pos.x(), pos.y(), w, BADGE_H)
        c = QColor(color)
        if filled:
            p.setPen(Qt.NoPen); p.setBrush(c)
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(r, 11, 11)
            p.setPen(QColor(Theme.t["on_accent"]))
        else:
            p.setPen(QPen(c, 1)); p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r, 11, 11)
            p.setPen(c)
        p.setFont(font)
        p.drawText(r, Qt.AlignCenter, text)
        return w

    def _note(self, p, r, text, t, font, lock=False):
        p.setFont(font); p.setPen(QColor(t["text2"]))
        fm = QFontMetrics(font)
        label = ("\U0001F512 " if lock else "") + text
        p.drawText(QRectF(r.x(), r.bottom() + 16, r.width(), fm.height() + 4), Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText(label, Qt.ElideRight, int(r.width())))

    # ---- interaction ----
    def mousePressEvent(self, e):
        for r, slot in self._rects:
            if r.contains(e.position()):
                self.slotClicked.emit(slot)
                return

    def mouseMoveEvent(self, e):
        over = any(r.contains(e.position()) for r, _ in self._rects)
        self.setCursor(Qt.PointingHandCursor if over else Qt.ArrowCursor)
