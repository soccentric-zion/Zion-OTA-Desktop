from __future__ import annotations

import os

from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QProgressBar,
                               QScrollArea, QVBoxLayout, QWidget)

from zion_ota_desktop.core.ota_client import OtaError
from zion_ota_desktop.core.proto import pb
from zion_ota_desktop.core.session import State
from zion_ota_desktop.ui.async_utils import spawn
from zion_ota_desktop.ui.context import Ctx
from zion_ota_desktop.ui.dialogs.prompts import ask
from zion_ota_desktop.ui.widgets.basic import Banner, Card, DropZone, button, label
from zion_ota_desktop.ui.widgets.slot_diagram import SlotDiagram
from zion_ota_desktop.ui.widgets.timeline import StepTimeline
from zion_ota_desktop.util import humanize

NAME = {pb.SLOT_A: "Slot A", pb.SLOT_B: "Slot B"}
PHASE_STEP = {pb.PHASE_VERIFYING: 1, pb.PHASE_PREPARING: 2, pb.PHASE_WRITING_ROOTFS: 2, pb.PHASE_WRITING_BOOT: 2,
              pb.PHASE_FINALIZING: 3, pb.PHASE_DONE_AWAITING_REBOOT: 4}
PHASE_TEXT = {pb.PHASE_VERIFYING: "Verifying package", pb.PHASE_PREPARING: "Preparing",
              pb.PHASE_WRITING_ROOTFS: "Writing the root filesystem", pb.PHASE_WRITING_BOOT: "Writing kernel and device tree",
              pb.PHASE_FINALIZING: "Finalizing", pb.PHASE_DONE_AWAITING_REBOOT: "Installed. Waiting for a reboot"}


class FlashPage(QWidget):
    def __init__(self, ctx: Ctx):
        super().__init__()
        self.setObjectName("page")
        self.ctx = ctx
        self.pkg_path = ""
        self.package_id = ""
        self.verdict = None
        self.busy = False
        self.installing_into = pb.SLOT_UNSPECIFIED

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setObjectName("pageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll = scroll
        outer.addWidget(scroll)
        body = QWidget()
        body.setObjectName("pageBody")
        scroll.setWidget(body)
        root = QVBoxLayout(body)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(16)

        root.addWidget(label("Flash", "title"))
        self.flow_banner = Banner()
        root.addWidget(self.flow_banner)

        # 1. package
        c1 = Card()
        c1.body.addWidget(label("1  Package", "section"))
        self.drop = DropZone()
        self.drop.clicked.connect(self._choose)
        self.drop.fileDropped.connect(self._load)
        c1.body.addWidget(self.drop)
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(8)
        self.pf = {}
        for i, (k, t) in enumerate([("version", "Version"), ("sig", "Signature"), ("hw", "Hardware"), ("size", "Size on disk")]):
            grid.addWidget(label(t, "body2"), i // 2, (i % 2) * 2)
            v = label("—", "metric", wrap=True)
            self.pf[k] = v
            grid.addWidget(v, i // 2, (i % 2) * 2 + 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        c1.body.addLayout(grid)
        self.pkg_banner = Banner()
        c1.body.addWidget(self.pkg_banner)
        self.downgrade = QCheckBox("Allow installing an older version (downgrade)")
        self.downgrade.hide()
        self.downgrade.toggled.connect(lambda _: self._sync())
        c1.body.addWidget(self.downgrade)
        root.addWidget(c1)

        # 2. target
        c2 = Card()
        c2.body.addWidget(label("2  Target slot", "section"))
        row = QHBoxLayout()
        row.setSpacing(16)
        row.addWidget(label("Install into", "body2"))
        self.target = QComboBox()
        self.target.setAccessibleName("Target slot")
        self.target.addItem("Automatic (recommended)", pb.SLOT_UNSPECIFIED)
        self.target.addItem("Slot A", pb.SLOT_A)
        self.target.addItem("Slot B", pb.SLOT_B)
        self.target.setMinimumWidth(240)
        self.target.currentIndexChanged.connect(lambda _: self._sync())
        row.addWidget(self.target)
        row.addStretch(1)
        c2.body.addLayout(row)
        self.diagram = SlotDiagram()
        self.diagram.slotClicked.connect(self._pick_slot)
        c2.body.addWidget(self.diagram)
        root.addWidget(c2)

        # 3. install
        c3 = Card()
        self.install_card = c3
        c3.body.addWidget(label("3  Install", "section"))
        self.timeline = StepTimeline()
        c3.body.addWidget(self.timeline)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        c3.body.addWidget(self.bar)
        self.status = label("Choose a package to begin.", "body2", wrap=True)
        c3.body.addWidget(self.status)
        btns = QHBoxLayout()
        btns.setSpacing(8)
        self.install_btn = button("Install", "primary", self._install_clicked)
        self.cancel_btn = button("Cancel install", "", self._cancel)
        btns.addWidget(self.install_btn)
        btns.addWidget(self.cancel_btn)
        btns.addStretch(1)
        c3.body.addLayout(btns)
        root.addWidget(c3)
        root.addStretch(1)

        ctx.session.layoutChanged.connect(self._on_layout)
        ctx.session.stateChanged.connect(self._on_state)
        ctx.flash.uploadProgress.connect(self._on_upload)
        ctx.flash.installEvent.connect(self._on_event)
        self._sync()

    # ---------- helpers ----------
    def _err(self, msg: str) -> None:
        self.busy = False
        self.flow_banner.set_actions([])
        self.flow_banner.show_message(msg, "error")
        self.ctx.log(f"Error: {msg}")
        self._sync()

    def _running(self):
        l = self.ctx.session.layout
        if not l:
            return None
        return l.slot_a if l.slot_a.running else l.slot_b if l.slot_b.running else None

    def _target_slot(self) -> int:
        sel = self.target.currentData()
        if sel:
            return sel
        l = self.ctx.session.layout
        return l.recommended_target if l else pb.SLOT_UNSPECIFIED

    def _sync(self) -> None:
        s = self.ctx.session
        l = s.layout
        connected = s.state == State.CONNECTED and l is not None
        ok_pkg = bool(self.verdict and self.verdict.signature_valid and self.verdict.compatible and self.package_id)
        down = bool(self.verdict and any("downgrade" in w for w in self.verdict.warnings))
        self.downgrade.setVisible(down)
        target = self._target_slot()
        can = connected and ok_pkg and not self.busy and target != pb.SLOT_UNSPECIFIED and (not down or self.downgrade.isChecked())
        if connected and l.target_blocked_reason and not self.busy and not self.flow_banner.isVisible():
            self.status.setText(l.target_blocked_reason[0].upper() + l.target_blocked_reason[1:])
        self.install_btn.setEnabled(can)
        self.install_btn.setText(f"Install into {NAME.get(target, 'slot')}" if target else "Install")
        self.cancel_btn.setEnabled(self.busy and self.installing_into != pb.SLOT_UNSPECIFIED)
        self.drop.setEnabled(not self.busy)
        self.target.setEnabled(not self.busy)
        self.diagram.set_target(target if connected else pb.SLOT_UNSPECIFIED)

    def _on_layout(self, l) -> None:
        self.diagram.set_layout(l)
        run = self._running()
        model = self.target.model()
        for i in (1, 2):
            slot = self.target.itemData(i)
            model.item(i).setEnabled(not (run and run.slot == slot))
        if run and self.target.currentData() == run.slot:
            self.target.setCurrentIndex(0)
        rec = NAME.get(l.recommended_target)
        self.target.setItemText(0, f"Automatic — {rec} (recommended)" if rec else "Automatic (blocked)")
        self._sync()

    def _on_state(self, state: str) -> None:
        if state == "disconnected":
            self.diagram.layout_msg = None
            self.diagram.update()
        if state == "reconnecting":
            self.status.setText("Connection lost. Waiting for the device…")
        self._sync()

    def _pick_slot(self, slot: int) -> None:
        run = self._running()
        if self.busy or (run and run.slot == slot):
            return
        self.target.setCurrentIndex(1 if slot == pb.SLOT_A else 2)

    # ---------- 1: choose + upload + inspect ----------
    def _choose(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Choose an OTA package", "", "OTA packages (*.swu);;All files (*)")
        if p:
            self._load(p)

    def _load(self, path: str) -> None:
        if self.busy:
            return
        if self.ctx.session.state != State.CONNECTED:
            self.flow_banner.show_message("Connect to a device first (Devices page).", "warn")
            return
        self.flow_banner.clear()
        self.pkg_path, self.package_id, self.verdict = path, "", None
        size = os.path.getsize(path)
        self.drop.set_file(os.path.basename(path), humanize.size(size))
        for v in self.pf.values():
            v.setText("—")
        self.pkg_banner.clear()
        self.busy = True
        self.timeline.set_step(0)
        self.bar.setValue(0)
        self.status.setText("Uploading to the device…")
        self._sync()
        spawn(self._upload_flow(path), self._err)

    async def _upload_flow(self, path: str) -> None:
        pid, v = await self.ctx.flash.upload_and_inspect(path)
        self.package_id, self.verdict = pid, v
        self.pf["version"].setText(v.package_version or "unknown")
        self.pf["sig"].setText("valid" if v.signature_valid else "INVALID")
        self.pf["hw"].setText("compatible" if v.compatible else "NOT compatible")
        self.pf["size"].setText(humanize.size(v.installed_size_bytes))
        self.pf["sig"].setToolTip(v.signature_detail)
        self.pf["hw"].setToolTip(v.compat_detail)
        self.busy = False
        if not v.signature_valid:
            self.pkg_banner.show_message(f"Cannot install: {v.signature_detail}.", "error")
        elif not v.compatible:
            self.pkg_banner.show_message(f"Cannot install: {v.compat_detail}.", "error")
        elif v.warnings:
            self.pkg_banner.show_message("; ".join(w[0].upper() + w[1:] for w in v.warnings), "warn")
        else:
            self.pkg_banner.show_message(f"Ready to install version {v.package_version}.", "ok")
        self.timeline.set_step(2 if (v.signature_valid and v.compatible) else 1, failed=not (v.signature_valid and v.compatible))
        self.bar.setValue(0)
        self.status.setText("Package verified. Review the target slot, then install." if v.signature_valid and v.compatible
                            else "This package cannot be installed on this device.")
        self._sync()

    def _on_upload(self, sent: int, total: int, bps: float) -> None:
        self.bar.setValue(int(sent * 100 / total) if total else 0)
        left = (total - sent) / bps if bps > 0 else 0
        self.status.setText(f"Uploading {humanize.size(sent)} of {humanize.size(total)} · {humanize.size(bps)}/s · "
                            f"{humanize.duration(left)} left")

    # ---------- 2: install ----------
    def _install_clicked(self) -> None:
        run = self._running()
        target = self._target_slot()
        v = self.verdict

        async def go():
            if not await ask(self.window(), "Install update?",
                             f"Install version {v.package_version} into {NAME[target]}?\n\nThe device keeps running "
                             f"{NAME.get(run.slot, 'its current slot')} until you reboot. /home is not touched.",
                             ok="Install"):
                return
            await self._install_flow(target, run.os_version if run else "")
        spawn(go(), self._err)

    async def _install_flow(self, target: int, running_version: str) -> None:
        self.busy = True
        self.installing_into = target
        self.flow_banner.clear()
        self.bar.setValue(0)
        self.timeline.set_step(1)
        self.status.setText("Starting…")
        self._sync()
        self.scroll.ensureWidgetVisible(self.install_card, 0, 24)   # keep the progress on screen
        try:
            final = await self.ctx.flash.install(self.package_id, target, self.downgrade.isChecked(), running_version)
        finally:
            self.diagram.set_progress(-1)
        self.busy = False
        self.installing_into = pb.SLOT_UNSPECIFIED
        if final.phase == pb.PHASE_FAILED:
            self.timeline.set_step(max(self.timeline.current, 2), failed=True)
            self.status.setText("The install failed. The device still boots its previous system.")
            self.flow_banner.show_message(f"Install failed: {final.error or 'unknown error'}. "
                                          "The running system was not changed.", "error")
            self._sync()
            return
        if final.phase == pb.PHASE_CANCELLED:
            self.timeline.set_step(2)
            self.status.setText("Cancelled. Nothing was changed.")
            self.flow_banner.show_message("Install cancelled. The device was not changed.", "info")
            self._sync()
            return
        self.bar.setValue(100)
        self.timeline.set_step(4)
        self.status.setText(f"{NAME[target]} is ready. Reboot to start using it.")
        self._sync()
        if await ask(self.window(), "Installation complete",
                     f"{NAME[target]} now holds version {self.verdict.package_version}. Reboot the device into it now?",
                     ok="Reboot now", cancel="Later"):
            await self._reboot_flow(target)
        else:
            self._offer_reboot(target)

    def _offer_reboot(self, target: int) -> None:
        b = button("Reboot now", "primary", lambda: spawn(self._reboot_flow(target), self._err))
        self.flow_banner.set_actions([b])
        self.flow_banner.show_message(f"{NAME[target]} is installed. Reboot the device to start it.", "info")

    async def _reboot_flow(self, target: int) -> None:
        self.busy = True
        self.flow_banner.set_actions([])
        self.timeline.set_step(4)
        self.flow_banner.show_message("Rebooting. Waiting for the device to come back (this can take a minute)…", "info")
        self.status.setText("Waiting for the device…")
        self._sync()
        self.scroll.ensureWidgetVisible(self.install_card, 0, 24)
        try:
            lay = await self.ctx.flash.reboot_and_wait()
        finally:
            self.busy = False
        run = lay.slot_a if lay.slot_a.running else lay.slot_b
        if run.slot == target and run.health == pb.SLOT_HEALTH_TRIAL:
            self.timeline.set_step(5)
            self.status.setText("The new system is running. The device confirms it once healthy, or you can confirm it now.")
            self._offer_confirm(run)
        elif run.slot == target:
            self.timeline.set_step(6)
            self._package_done()
            self.flow_banner.show_message(f"{NAME[run.slot]} is running and confirmed.", "ok")
        else:
            self.timeline.set_step(5, failed=True)
            self.status.setText("The device went back to its previous system.")
            self.flow_banner.show_message(f"The device rolled back to {NAME[run.slot]}: the new system did not start "
                                          "correctly. The previous system is running normally.", "error")
        self._sync()

    def _package_done(self) -> None:
        """The package has been installed: forget it so the page cannot offer it again."""
        self.package_id, self.verdict, self.pkg_path = "", None, ""
        self.drop.set_file("Drop an OTA package (.swu) here", "or click to choose a file")
        for v in self.pf.values():
            v.setText("—")
        self.pkg_banner.clear()
        self.downgrade.setChecked(False)

    def _offer_confirm(self, run) -> None:
        yes = button("Confirm this version", "primary", lambda: spawn(self._confirm(run), self._err))
        back = button("Roll back", "danger", lambda: spawn(self._rollback(), self._err))
        self.flow_banner.set_actions([back, yes])
        self.flow_banner.show_message(f"{NAME[run.slot]} (version {run.os_version or '?'}) is running on trial. The device confirms "
                                      "it by itself once its health check stays good, and rolls back if it does not.", "warn")

    async def _confirm(self, run) -> None:
        try:
            await self.ctx.flash.confirm()
        except OtaError as e:
            if e.code == 1013 and await ask(self.window(), "Health check failing",
                                            "The device reports that its health check is failing. Confirm anyway?",
                                            ok="Confirm anyway", role="danger", detail=e.detail):
                await self.ctx.flash.confirm(force=True)
            else:
                raise
        self.timeline.set_step(6)
        self._package_done()
        self.flow_banner.set_actions([])
        self.flow_banner.show_message(f"{NAME[run.slot]} is confirmed. The update is complete.", "ok")
        self.status.setText("Update complete.")
        self._sync()

    async def _rollback(self) -> None:
        if not await ask(self.window(), "Roll back?", "Return to the previous system? The device will reboot.",
                         ok="Roll back", role="danger"):
            return
        s = self.ctx.session
        s.expect_reboot(300)
        r = await self.ctx.flash._client().rollback()
        self.flow_banner.set_actions([])
        self.flow_banner.show_message("Rolling back…", "info")
        if r.scheduled:
            await s.wait_lost(60)
            await s.wait_connected(300)
        await s.refresh()
        self.flow_banner.show_message("Rolled back to the previous system.", "info")
        self.timeline.set_step(-1)
        self._sync()

    def _cancel(self) -> None:
        async def go():
            r = await self.ctx.flash.cancel()
            if r and not r.cancelled:
                self.flow_banner.show_message(r.detail[0].upper() + r.detail[1:] + ".", "warn")
        spawn(go(), self._err)

    # ---------- progress ----------
    def _on_event(self, ev) -> None:
        step = PHASE_STEP.get(ev.phase)
        if step is not None:
            self.timeline.set_step(step)
        text = PHASE_TEXT.get(ev.phase)
        if text:
            extra = f" ({ev.step_name})" if ev.step_name and ev.phase in (pb.PHASE_WRITING_ROOTFS, pb.PHASE_WRITING_BOOT) else ""
            self.status.setText(f"{text}{extra}… {ev.percent}%")
        self.bar.setValue(ev.percent)
        self.diagram.set_progress(ev.percent if ev.phase < pb.PHASE_DONE_AWAITING_REBOOT else -1)
        if ev.log_line:
            self.ctx.log(ev.log_line)
