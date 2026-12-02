from __future__ import annotations

from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from zion_ota_desktop.core.proto import pb
from zion_ota_desktop.ui.async_utils import spawn
from zion_ota_desktop.ui.context import Ctx
from zion_ota_desktop.ui.widgets.basic import Banner, Card, button, label
from zion_ota_desktop.ui.widgets.slot_diagram import SlotDiagram
from zion_ota_desktop.util import humanize

SLOT = {pb.SLOT_A: "Slot A", pb.SLOT_B: "Slot B", pb.SLOT_UNSPECIFIED: "—"}


class LayoutPage(QWidget):
    def __init__(self, ctx: Ctx):
        super().__init__()
        self.setObjectName("page")
        self.ctx = ctx
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(16)
        head = QHBoxLayout()
        head.setSpacing(16)
        head.addWidget(label("Layout", "title"))
        head.addStretch(1)
        self.refresh_btn = button("Refresh", "", lambda: spawn(ctx.session.refresh(), self._err))
        head.addWidget(self.refresh_btn)
        root.addLayout(head)
        self.banner = Banner()
        root.addWidget(self.banner)

        card = Card()
        card.body.addWidget(label("A/B partitions", "section"))
        self.diagram = SlotDiagram()
        card.body.addWidget(self.diagram)
        card.body.addWidget(label("Slot A and B hold the operating system; an update is written to the one that "
                                  "is not running. /home is never touched.", "muted", wrap=True))
        root.addWidget(card)

        info = Card()
        info.body.addWidget(label("Boot state", "section"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(12)
        self.f = {}
        for i, (k, t) in enumerate([("running", "Running slot"), ("next", "Next boot"), ("pending", "Update pending"),
                                    ("tries", "Boot tries remaining"), ("free", "Free upload space"),
                                    ("target", "Install target")]):
            grid.addWidget(label(t, "body2"), i // 2, (i % 2) * 2)
            v = label("—", "metric", wrap=True)
            self.f[k] = v
            grid.addWidget(v, i // 2, (i % 2) * 2 + 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        info.body.addLayout(grid)
        root.addWidget(info)
        root.addStretch(1)
        ctx.session.layoutChanged.connect(self.show_layout)
        ctx.session.stateChanged.connect(self._state)

    def _err(self, m): self.banner.show_message(m, "error")

    def _state(self, state: str) -> None:
        if state == "disconnected":
            self.diagram.layout_msg = None
            self.diagram.update()
            for v in self.f.values():
                v.setText("—")
            self.refresh_btn.setEnabled(False)
        elif state == "connected":
            self.refresh_btn.setEnabled(True)

    def show_layout(self, l) -> None:
        self.diagram.set_layout(l)
        run = l.slot_a if l.slot_a.running else l.slot_b if l.slot_b.running else None
        nxt = l.slot_a if l.slot_a.next_boot else l.slot_b
        f = self.f
        f["running"].setText(SLOT[run.slot] if run else "unknown")
        f["next"].setText(SLOT[nxt.slot])
        f["pending"].setText("yes — rollback armed" if l.boot_state.upgrade_pending else "no")
        f["tries"].setText(str(l.boot_state.tries_remaining) if l.boot_state.upgrade_pending else "—")
        f["free"].setText(humanize.size(l.staging_free_bytes))
        f["target"].setText(SLOT[l.recommended_target] if l.recommended_target else "blocked")
        if l.target_blocked_reason:
            self.banner.show_message(l.target_blocked_reason[0].upper() + l.target_blocked_reason[1:], "warn")
        else:
            self.banner.clear()
