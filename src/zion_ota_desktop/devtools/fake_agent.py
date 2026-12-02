"""A fake Zion OTA agent for UI development and tests (no device needed).

    python -m zion_ota_desktop.devtools.fake_agent --port 50051

Then add a device with transport "direct", host 127.0.0.1, port 50051. Package behaviour is
chosen by file name: *unsigned*, *wronghw*, *old* (downgrade), *fail* (install fails), else fine.
The fake "reboots" by stopping and restarting its gRPC server.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import time

import grpc
import grpc.aio

from zion_ota_desktop.core.proto import pb, pb_grpc

GIB = 1 << 30


class FakeState:
    def __init__(self, speed: float = 1.0):
        self.speed = speed
        self.running = pb.SLOT_A
        self.versions = {pb.SLOT_A: "1.4.0", pb.SLOT_B: "1.3.2"}
        self.health = {pb.SLOT_A: pb.SLOT_HEALTH_CONFIRMED, pb.SLOT_B: pb.SLOT_HEALTH_UNKNOWN}
        self.next_boot = pb.SLOT_A
        self.pending = False
        self.tries = 3
        self.boot_time = time.monotonic()
        self.phase = pb.PHASE_IDLE
        self.events: list = []
        self.seq = 0
        self.uploads: dict[str, dict] = {}
        self.install_id = ""
        self.pending_version = ""
        self.fail_install = False
        self.cancel = False

    def other(self, s):
        return pb.SLOT_B if s == pb.SLOT_A else pb.SLOT_A


class FakeOta(pb_grpc.OtaServicer):
    def __init__(self, st: FakeState, restart):
        self.st = st
        self.restart = restart

    async def GetInfo(self, req, ctx):
        s = self.st
        return pb.GetInfoResponse(agent_version="fake-0.1", api_version=1, hostname="zion-fake", os_name="Zion OS",
                                  os_version=s.versions[s.running], board="Xilinx Kria KR260 (fake)",
                                  hardware_revision="1.0", kernel="6.12.0-fake", machine_id="fake",
                                  uptime_seconds=int(time.monotonic() - s.boot_time),
                                  capabilities=["upload-resume", "cancel", "rollback"])

    def _slot(self, slot, label):
        s = self.st
        return pb.SlotInfo(slot=slot, running=slot == s.running, next_boot=slot == s.next_boot,
                           os_version=s.versions[slot] if slot == s.running else "",
                           health=s.health[slot],
                           partition=pb.Partition(label=label, device="/dev/fake", size_bytes=2 * GIB,
                                                  used_bytes=int(0.9 * GIB) if slot == s.running else 0,
                                                  mountpoint="/" if slot == s.running else "", fstype="ext4"))

    async def GetLayout(self, req, ctx):
        s = self.st
        trial = s.health[s.running] == pb.SLOT_HEALTH_TRIAL
        return pb.GetLayoutResponse(
            slot_a=self._slot(pb.SLOT_A, "rootfs-a"), slot_b=self._slot(pb.SLOT_B, "rootfs-b"),
            boot=pb.Partition(label="boot", size_bytes=512 << 20, used_bytes=90 << 20, mountpoint="/boot", fstype="vfat"),
            home=pb.Partition(label="home", size_bytes=24 * GIB, used_bytes=1 * GIB, mountpoint="/home", fstype="ext4"),
            boot_state=pb.BootState(upgrade_pending=s.pending or trial, tries_remaining=s.tries, confirmed=not trial),
            recommended_target=pb.SLOT_UNSPECIFIED if trial else s.other(s.running),
            target_blocked_reason="running slot is in trial: confirm or roll back first" if trial else "",
            staging_free_bytes=20 * GIB, install_phase=s.phase)

    async def GetUploadStatus(self, req, ctx):
        u = self.st.uploads.get(req.upload_id)
        return pb.UploadStatusResponse(exists=bool(u), received_bytes=u["size"] if u else 0, complete=bool(u and u["done"]))

    async def UploadPackage(self, request_iterator, ctx):
        first = True
        u = None
        h = None
        async for r in request_iterator:
            if first:
                h = r.header
                u = self.st.uploads.setdefault(h.upload_id, {"size": 0, "done": False, "sha": hashlib.sha256(), "name": h.filename})
                if h.resume_offset != u["size"]:
                    await ctx.abort(grpc.StatusCode.ABORTED, f"[1014] resume offset mismatch (device has {u['size']} bytes)")
                first = False
            else:
                u["size"] += len(r.chunk.data)
                u["sha"].update(r.chunk.data)
                await asyncio.sleep(0.002 / self.st.speed)
        if u["size"] != h.size_bytes:
            await ctx.abort(grpc.StatusCode.CANCELLED, "[1014] upload incomplete")
        u["done"] = True
        return pb.UploadResponse(package_id=h.upload_id, received_bytes=u["size"], sha256_ok=True)

    def _verdict(self, pid):
        u = self.st.uploads.get(pid)
        name = (u["name"] if u else "").lower()
        r = pb.InspectResponse(signature_valid="unsigned" not in name, signature_detail="RSA-SHA256 signature valid" if "unsigned" not in name else "package is unsigned",
                               package_version="1.0.0" if "old" in name else "1.5.0", hardware_compat=["1.0"],
                               compatible="wronghw" not in name, compat_detail="matches hardware revision 1.0" if "wronghw" not in name else "package supports [9.9], device is 1.0",
                               images=["rootfs.ext4.gz", "Image", "system.dtb", "pre-install.sh", "post-install.sh"],
                               installed_size_bytes=int(1.2 * GIB))
        if "old" in name:
            r.warnings.append("downgrade: package 1.0.0 is older than running " + self.st.versions[self.st.running])
        return r

    async def InspectPackage(self, req, ctx):
        if req.package_id not in self.st.uploads or not self.st.uploads[req.package_id]["done"]:
            await ctx.abort(grpc.StatusCode.NOT_FOUND, "[1015] no such staged package")
        return self._verdict(req.package_id)

    def _emit(self, phase, pct, step="", spct=0, log="", err="", code=0):
        s = self.st
        s.seq += 1
        s.phase = phase
        s.events.append(pb.InstallEvent(sequence=s.seq, phase=phase, percent=pct, step_name=step, step_percent=spct,
                                        log_line=log, error=err, error_code=code))

    async def StartInstall(self, req, ctx):
        s = self.st
        v = self._verdict(req.package_id) if req.package_id in s.uploads else None
        if v is None:
            await ctx.abort(grpc.StatusCode.NOT_FOUND, "[1015] no such staged package")
        if s.phase not in (pb.PHASE_IDLE, pb.PHASE_FAILED, pb.PHASE_CANCELLED):
            await ctx.abort(grpc.StatusCode.ABORTED, "[1007] another install is in progress")
        if s.health[s.running] == pb.SLOT_HEALTH_TRIAL:
            await ctx.abort(grpc.StatusCode.FAILED_PRECONDITION, "[1005] running slot is in trial")
        if not v.signature_valid:
            await ctx.abort(grpc.StatusCode.FAILED_PRECONDITION, "[1001] " + v.signature_detail)
        if not v.compatible:
            await ctx.abort(grpc.StatusCode.FAILED_PRECONDITION, "[1002] " + v.compat_detail)
        if v.warnings and "downgrade" in v.warnings[0] and not req.allow_downgrade:
            await ctx.abort(grpc.StatusCode.FAILED_PRECONDITION, "[1003] downgrade refused")
        target = req.target or s.other(s.running)
        if target == s.running:
            await ctx.abort(grpc.StatusCode.FAILED_PRECONDITION, "[1006] cannot install into the running slot")
        s.events.clear()
        s.install_id = f"inst-{int(time.time())}"
        s.cancel = False
        s.fail_install = "fail" in s.uploads[req.package_id]["name"].lower()
        s.pending_version = v.package_version
        self._emit(pb.PHASE_VERIFYING, 0, log="package verified")
        asyncio.ensure_future(self._run(target))
        return pb.StartInstallResponse(install_id=s.install_id, target=target)

    async def _run(self, target):
        s = self.st
        d = 0.25 / s.speed
        await asyncio.sleep(d)
        self._emit(pb.PHASE_PREPARING, 2, "pre-install.sh", 100, "backing up kernel")
        await asyncio.sleep(d)
        for pct in range(0, 101, 10):
            if s.cancel:
                self._emit(pb.PHASE_CANCELLED, 0)
                return
            self._emit(pb.PHASE_WRITING_ROOTFS, 5 + int(pct * 0.8), "rootfs.ext4.gz", pct)
            await asyncio.sleep(d)
            if s.fail_install and pct >= 40:
                self._emit(pb.PHASE_FAILED, 0, err="write error on /dev/mmcblk1p3", code=1009)
                return
        self._emit(pb.PHASE_WRITING_BOOT, 88, "Image", 100)
        await asyncio.sleep(d)
        self._emit(pb.PHASE_FINALIZING, 96, "post-install.sh", 100)
        await asyncio.sleep(d)
        s.pending, s.next_boot, s.health[target] = True, target, pb.SLOT_HEALTH_PENDING_BOOT
        s.versions[target] = s.pending_version
        self._emit(pb.PHASE_DONE_AWAITING_REBOOT, 100)

    async def WatchInstall(self, req, ctx):
        s = self.st
        if req.install_id and req.install_id != s.install_id:
            await ctx.abort(grpc.StatusCode.NOT_FOUND, "no such install")
        seq = req.from_sequence
        while True:
            for e in [e for e in s.events if e.sequence > seq]:
                yield e
                seq = e.sequence
                if e.phase in (pb.PHASE_DONE_AWAITING_REBOOT, pb.PHASE_FAILED, pb.PHASE_CANCELLED):
                    return
            await asyncio.sleep(0.05)

    async def CancelInstall(self, req, ctx):
        s = self.st
        if s.phase in (pb.PHASE_PREPARING, pb.PHASE_VERIFYING):
            s.cancel = True
            return pb.CancelInstallResponse(cancelled=True, detail="cancelling")
        return pb.CancelInstallResponse(cancelled=False, detail="too late to cancel")

    async def Reboot(self, req, ctx):
        if self.st.phase != pb.PHASE_DONE_AWAITING_REBOOT:
            await ctx.abort(grpc.StatusCode.FAILED_PRECONDITION, "[1011] no finished install is waiting for a reboot")
        asyncio.ensure_future(self.restart(booted=True))
        return pb.RebootResponse(scheduled=True)

    async def ConfirmSlot(self, req, ctx):
        s = self.st
        if req.slot != s.running:
            await ctx.abort(grpc.StatusCode.INVALID_ARGUMENT, "[1012] only the running slot can be confirmed")
        s.health[s.running] = pb.SLOT_HEALTH_CONFIRMED
        s.pending = False
        return pb.ConfirmSlotResponse(confirmed=True, detail="slot confirmed")

    async def Rollback(self, req, ctx):
        s = self.st
        if s.health[s.running] != pb.SLOT_HEALTH_TRIAL and not s.pending:
            await ctx.abort(grpc.StatusCode.FAILED_PRECONDITION, "[1011] nothing to roll back")
        trial = s.health[s.running] == pb.SLOT_HEALTH_TRIAL
        s.pending = False
        s.next_boot = s.other(s.running) if trial else s.running
        s.health[s.running] = pb.SLOT_HEALTH_CONFIRMED
        s.phase = pb.PHASE_IDLE
        if trial:
            asyncio.ensure_future(self.restart(booted=False))
        return pb.RollbackResponse(scheduled=trial, detail="rolled back")

    async def DiscardPackage(self, req, ctx):
        self.st.uploads.pop(req.package_id, None)
        return pb.DiscardResponse()


class FakeAgent:
    """Runs the fake gRPC server and simulates reboots by restarting it."""

    def __init__(self, port: int = 0, speed: float = 1.0, reboot_seconds: float = 1.5):
        self.state = FakeState(speed)
        self.port = port
        self.reboot_seconds = reboot_seconds
        self.server: grpc.aio.Server | None = None

    async def start(self) -> int:
        self.server = grpc.aio.server()
        pb_grpc.add_OtaServicer_to_server(FakeOta(self.state, self.restart), self.server)
        self.port = self.server.add_insecure_port(f"127.0.0.1:{self.port}")
        await self.server.start()
        return self.port

    async def stop(self) -> None:
        if self.server:
            await self.server.stop(0)
            self.server = None

    async def restart(self, booted: bool) -> None:
        await asyncio.sleep(0.3)
        await self.stop()
        await asyncio.sleep(self.reboot_seconds)
        s = self.state
        if booted:  # switch to the slot the bootloader selected; it starts on trial
            s.running = s.next_boot
            if s.pending:
                s.health[s.running] = pb.SLOT_HEALTH_TRIAL
        else:
            s.running = s.next_boot
        s.phase = pb.PHASE_IDLE
        s.boot_time = time.monotonic()
        await self.start()


async def _main(port: int) -> None:
    a = FakeAgent(port)
    p = await a.start()
    print(f"fake zion-ota-agent on 127.0.0.1:{p} (transport: direct)", flush=True)
    while True:
        await asyncio.sleep(3600)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=50051)
    asyncio.run(_main(ap.parse_args().port))
