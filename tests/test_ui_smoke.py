"""Headless UI smoke test: every page, every dialog, and a full flash through the real widgets."""
import asyncio
import os
from pathlib import Path

from PySide6.QtWidgets import QApplication

from conftest import run
from zion_ota_desktop.core.devices import Device, DeviceStore
from zion_ota_desktop.core.proto import pb
from zion_ota_desktop.devtools.fake_agent import FakeAgent
from zion_ota_desktop.ui.dialogs import prompts
from zion_ota_desktop.ui.main_window import PAGES, MainWindow

SHOTS = os.environ.get("ZION_OTA_SHOTS")


def shot(w, name, crop=None, zoom=1):
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        pm = w.grab()
        if crop:
            pm = pm.copy(*crop)
        if zoom != 1:
            from PySide6.QtCore import Qt
            pm = pm.scaled(pm.width() * zoom, pm.height() * zoom, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        pm.save(str(Path(SHOTS) / f"{name}.png"))


async def pump(n=5, dt=0.05):
    for _ in range(n):
        QApplication.processEvents()
        await asyncio.sleep(dt)


async def until(cond, timeout=30.0):
    t = 0.0
    while not cond():
        await pump(1, 0.05)
        t += 0.05
        assert t < timeout, "timed out waiting for the UI"


def make_win(tmp_path):
    return MainWindow(DeviceStore(tmp_path / "devices.json"))


def test_every_page_and_dialog_opens(tmp_path):
    async def go():
        w = make_win(tmp_path)
        w.show()
        for i in range(len(PAGES)):
            w._switch_page(i)
            await pump()
            assert w.stack.currentIndex() == i
            assert w.nav[i].isChecked() and w.page_actions[i].isChecked()
            shot(w, f"disconnected-{PAGES[i][0].lower()}")
        d = prompts.DeviceDialog(w)
        d.show(); await pump(); shot(d, "dialog-device"); d.close()
        m = prompts.MessageDialog(w, "Trust this device?", "Check the fingerprint.", [("Cancel", "", 0), ("Trust once", "", 2), ("Trust and remember", "primary", 1)],
                                  detail="SHA256:abcdefghijklmnopqrstuvwxyz0123456789ABCDEFG")
        m.show(); await pump(); shot(m, "dialog-hostkey"); m.close()
        for mode in ("dark", "light", "system"):
            w.apply_theme(mode); await pump(2)
        w.close()
    run(go())


def test_full_flash_through_the_ui(tmp_path):
    async def go():
        agent = FakeAgent(speed=15, reboot_seconds=3.0)
        port = await agent.start()
        store = DeviceStore(tmp_path / "devices.json")
        store.upsert(Device(name="Demo", host="127.0.0.1", port=port, transport="direct"))
        w = make_win(tmp_path)
        w.devices_page.ctx.devices = store
        w.devices_page.refresh()
        w.show(); await pump()
        shot(w, "devices-saved")
        w.devices_page.toggle_connection()
        await until(lambda: w.session.connected)
        await pump(3)
        shot(w, "devices-connected")
        w._switch_page(1); await pump(); shot(w, "layout-connected")
        w._switch_page(2); await pump()
        pkg = tmp_path / "zion-1.5.0.swu"; pkg.write_bytes(b"x" * 4_000_000)
        fp = w.flash_page
        fp._load(str(pkg))
        await until(lambda: fp.package_id and fp.install_btn.isEnabled())
        shot(w, "flash-verified")
        assert fp.pf["sig"].text() == "valid" and "Slot B" in fp.install_btn.text()

        # confirmation dialogs are real QDialogs: auto-accept them as a user would
        async def accept_dialogs():
            while True:
                for d in QApplication.topLevelWidgets():
                    if isinstance(d, prompts.MessageDialog) and d.isVisible():
                        shot(d, "dialog-confirm")
                        d.done(1)
                await asyncio.sleep(0.05)
        acc = asyncio.ensure_future(accept_dialogs())
        fp.install_btn.click()
        await until(lambda: fp.busy and fp.timeline.current >= 2, 20)
        shot(w, "flash-installing")
        await until(lambda: w.session.layout and w.session.layout.slot_b.running and not fp.busy, 40)
        await pump(6)
        shot(w, "flash-trial")
        assert w.session.layout.slot_b.health == pb.SLOT_HEALTH_TRIAL
        assert fp.flow_banner.isVisible() and "trial" in fp.flow_banner.text.text()
        # confirm through the banner button
        btn = fp.flow_banner.actions.itemAt(1).widget()
        assert btn.text() == "Confirm this version"
        btn.click()
        await until(lambda: w.session.layout.slot_b.health == pb.SLOT_HEALTH_CONFIRMED, 15)
        await pump(4)
        shot(w, "flash-confirmed")
        w._switch_page(1); await pump(); shot(w, "layout-after")
        shot(w.layout_page.diagram, "diagram-zoom", zoom=2)
        w.resize(960, 640); await pump(3)
        shot(w, "layout-min-size")
        w.apply_theme("dark"); await pump(3)
        shot(w, "layout-dark")
        w._switch_page(2); await pump(3); shot(w, "flash-dark")
        w._switch_page(0); await pump(3); shot(w, "devices-dark")
        w.apply_theme("light"); await pump(2)
        w._switch_page(3); await pump(); shot(w, "log")
        assert "Reconnected" in w.log_page.view.toPlainText()
        acc.cancel()
        await w.session.disconnect(); await agent.stop(); w.close()
    run(go())
