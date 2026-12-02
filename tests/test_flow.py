"""Whole flow against the fake agent over direct gRPC (no SSH)."""
import asyncio

import pytest

from conftest import run
from zion_ota_desktop.core.devices import Device
from zion_ota_desktop.core.flash import FlashController
from zion_ota_desktop.core.ota_client import OtaError
from zion_ota_desktop.core.proto import pb
from zion_ota_desktop.core.session import Session, State
from zion_ota_desktop.devtools.fake_agent import FakeAgent


def make_pkg(tmp_path, name="zion-1.5.0.swu", size=300_000):
    p = tmp_path / name
    p.write_bytes(b"x" * size)
    return p


async def connected(speed=20.0):
    agent = FakeAgent(speed=speed, reboot_seconds=3.0)
    port = await agent.start()
    s = Session()
    await s.connect_device(Device(name="fake", host="127.0.0.1", port=port, transport="direct"))
    return agent, s


def test_connect_reports_info_and_layout():
    async def go():
        agent, s = await connected()
        try:
            assert s.state == State.CONNECTED
            assert s.info.board.startswith("Xilinx Kria") and s.info.api_version == 1
            assert s.layout.slot_a.running and s.layout.recommended_target == pb.SLOT_B
        finally:
            await s.disconnect(); await agent.stop()
    run(go())


def test_full_flash_reboot_confirm(tmp_path):
    async def go():
        agent, s = await connected()
        fc = FlashController(s)
        events, progress = [], []
        fc.installEvent.connect(events.append)
        fc.uploadProgress.connect(lambda a, b, c: progress.append((a, b)))
        try:
            pkg_id, verdict = await fc.upload_and_inspect(make_pkg(tmp_path))
            assert verdict.signature_valid and verdict.compatible and verdict.package_version == "1.5.0"
            assert progress and progress[-1][0] == progress[-1][1]
            final = await fc.install(pkg_id, expected_version="1.4.0")
            assert final.phase == pb.PHASE_DONE_AWAITING_REBOOT and final.percent == 100
            phases = [e.phase for e in events]
            assert pb.PHASE_WRITING_ROOTFS in phases and phases == sorted(phases)
            assert s.layout is not None
            lay = await fc.reboot_and_wait(timeout=20)
            assert s.state == State.CONNECTED
            assert lay.slot_b.running and lay.slot_b.health == pb.SLOT_HEALTH_TRIAL
            assert lay.recommended_target == pb.SLOT_UNSPECIFIED
            r = await fc.confirm()
            assert r.confirmed
            assert s.layout.slot_b.health == pb.SLOT_HEALTH_CONFIRMED
        finally:
            await s.disconnect(); await agent.stop()
    run(go())


def test_upload_resumes_after_drop(tmp_path):
    async def go():
        agent, s = await connected()
        fc = FlashController(s)
        pkg = make_pkg(tmp_path, size=2_000_000)
        # first attempt "drops" after the device received part of the file
        fc.upload_id = "a" * 32
        fc._file = str(pkg)
        up = agent.state.uploads
        import hashlib
        up["a" * 32] = {"size": 512 * 1024, "done": False, "sha": hashlib.sha256(), "name": pkg.name}
        try:
            pkg_id, verdict = await fc.upload_and_inspect(pkg)
            assert pkg_id == "a" * 32 and up[pkg_id]["done"]
            assert up[pkg_id]["size"] == 2_000_000          # only the remainder was sent again
        finally:
            await s.disconnect(); await agent.stop()
    run(go())


@pytest.mark.parametrize("name,code", [("x-unsigned.swu", 1001), ("x-wronghw.swu", 1002), ("x-old.swu", 1003)])
def test_refused_installs(tmp_path, name, code):
    async def go():
        agent, s = await connected()
        fc = FlashController(s)
        try:
            pkg_id, verdict = await fc.upload_and_inspect(make_pkg(tmp_path, name))
            with pytest.raises(OtaError) as e:
                await fc.install(pkg_id)
            assert e.value.code == code
        finally:
            await s.disconnect(); await agent.stop()
    run(go())


def test_failed_install_reports_error(tmp_path):
    async def go():
        agent, s = await connected()
        fc = FlashController(s)
        try:
            pkg_id, _ = await fc.upload_and_inspect(make_pkg(tmp_path, "x-fail.swu"))
            final = await fc.install(pkg_id)
            assert final.phase == pb.PHASE_FAILED and final.error_code == 1009 and "write error" in final.error
            assert s.layout is not None and s.layout.slot_a.running
        finally:
            await s.disconnect(); await agent.stop()
    run(go())


def test_connection_loss_and_reconnect():
    async def go():
        agent, s = await connected()
        lost = []
        s.lost.connect(lost.append)
        try:
            s.expect_reboot(15)
            await agent.stop()
            assert await s.wait_lost(10)
            await asyncio.sleep(0.2)
            assert s.state == State.RECONNECTING and lost
            await agent.start()
            assert await s.wait_connected(15)
            assert s.state == State.CONNECTED
        finally:
            await s.disconnect(); await agent.stop()
    run(go())
