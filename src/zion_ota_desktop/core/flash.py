"""FlashController: the upload → install → reboot → confirm steps, resilient to tunnel drops."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal

from .ota_client import OtaError, new_upload_id
from .proto import pb
from .session import Session

TERMINAL = (pb.PHASE_DONE_AWAITING_REBOOT, pb.PHASE_FAILED, pb.PHASE_CANCELLED)


class FlashController(QObject):
    uploadProgress = Signal(int, int, float)   # sent, total, bytes/s
    installEvent = Signal(object)              # InstallEvent
    log = Signal(str)

    def __init__(self, session: Session, parent=None):
        super().__init__(parent)
        self.session = session
        self.install_id = ""
        self.upload_id = ""
        self.package_id = ""

    def _client(self):
        if not self.session.client:
            raise OtaError("Not connected to a device.")
        return self.session.client

    async def upload_and_inspect(self, path: str | Path, attempts: int = 3):
        """Uploads (resuming across drops) and returns (package_id, InspectResponse)."""
        self.upload_id = self.upload_id if self.upload_id and self._same_file(path) else new_upload_id()
        self._file = str(path)
        last: Exception | None = None
        for attempt in range(attempts):
            try:
                resp = await self._client().upload(
                    path, self.upload_id, lambda s, t, bps: self.uploadProgress.emit(s, t, bps))
                self.package_id = resp.package_id
                self.log.emit(f"Uploaded {Path(path).name} ({resp.received_bytes} bytes)")
                return resp.package_id, await self._client().inspect(resp.package_id)
            except OtaError as e:
                last = e
                if not e.is_connection_problem:
                    raise
                self.log.emit(f"Upload interrupted ({e}); waiting to resume…")
                if not await self.session.wait_connected(60):
                    break
        raise last or OtaError("Upload failed")

    def _same_file(self, path) -> bool:
        return getattr(self, "_file", None) == str(path)

    async def install(self, package_id: str, target=pb.SLOT_UNSPECIFIED, allow_downgrade=False,
                      expected_version: str = ""):
        """Starts the install and follows it to a terminal event. Survives tunnel drops."""
        start = await self._client().start_install(package_id, target, allow_downgrade, expected_version)
        self.install_id = start.install_id
        self.log.emit(f"Install {start.install_id} started into slot {'AB'[start.target - 1]}")
        seq = 0
        while True:
            try:
                async for ev in self._client().watch_install(self.install_id, seq):
                    seq = ev.sequence
                    self.installEvent.emit(ev)
                    if ev.phase in TERMINAL:
                        return ev
                # stream ended without a terminal event: loop and ask again
            except OtaError as e:
                if not e.is_connection_problem:
                    raise
                self.log.emit(f"Lost the progress stream ({e}); reconnecting…")
                if not await self.session.wait_connected(120):
                    raise OtaError("Lost the device during the install. Reconnect and check the layout.") from e

    async def cancel(self):
        if self.install_id:
            return await self._client().cancel_install(self.install_id)

    async def reboot_and_wait(self, timeout: float = 300.0):
        """Reboots the device and waits for it to come back. Returns the new layout."""
        s = self.session
        before = s.info.uptime_seconds if s.info else 0
        s.expect_reboot(timeout)
        await self._client().reboot()
        self.log.emit("Reboot requested; waiting for the device to go down…")
        if not await s.wait_lost(60):
            # A very fast reboot can fall between two polls: the uptime going backwards proves it.
            try:
                info = await self._client().get_info()
            except OtaError:
                info = None
            if info is None or info.uptime_seconds >= before + 60:
                raise OtaError("The device did not reboot.")
        else:
            self.log.emit("Device is rebooting; waiting for it to come back…")
            if not await s.wait_connected(timeout):
                raise OtaError("The device did not come back after the reboot.")
        await s.refresh()
        return s.layout

    async def confirm(self, force: bool = False):
        lay = self.session.layout
        slot = pb.SLOT_A if lay.slot_a.running else pb.SLOT_B
        r = await self._client().confirm(slot, force)
        await self.session.refresh()
        return r

    async def rollback(self):
        r = await self._client().rollback()
        await self.session.refresh()
        return r
