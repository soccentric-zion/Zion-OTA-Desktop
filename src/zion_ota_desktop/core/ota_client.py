"""Async gRPC client for zion.ota.v1 with deadlines and error mapping."""
from __future__ import annotations

import asyncio
import hashlib
import os
import re
import time
from pathlib import Path
from typing import AsyncIterator, Callable, Optional

import grpc
import grpc.aio

from .proto import pb, pb_grpc

API_VERSION = 1
CHUNK = 256 * 1024

_MESSAGES = {
    1001: "The package is not signed with this device's key.",
    1002: "The package is for different hardware.",
    1003: "The package is older than the running system (downgrade).",
    1004: "Not enough free space on the device.",
    1005: "The running system is still on trial. Confirm it or roll back first.",
    1006: "That slot is running; pick the other slot.",
    1007: "Another install is in progress.",
    1008: "The device changed since you looked at it. Refresh and try again.",
    1009: "swupdate failed.",
    1010: "The upload was corrupted (checksum mismatch).",
    1011: "Nothing is waiting for a reboot.",
    1012: "Only the running slot can be confirmed.",
    1013: "The device's health check is failing.",
    1014: "The upload was rejected.",
    1015: "The package is no longer staged on the device.",
    1016: "The package's own checks refused the install.",
    1017: "The update was written but could not be activated.",
    1018: "The update service (swupdate) on the device does not answer.",
    1019: "The device could not restart itself. It keeps trying; restart it by hand if it stays up.",
}


class OtaError(Exception):
    def __init__(self, message: str, code: Optional[int] = None, grpc_code: Optional[grpc.StatusCode] = None,
                 detail: str = ""):
        super().__init__(message)
        self.code, self.grpc_code, self.detail = code, grpc_code, detail

    @property
    def is_connection_problem(self) -> bool:
        return self.grpc_code in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED)


def _wrap(e: grpc.aio.AioRpcError) -> OtaError:
    details = e.details() or ""
    m = re.match(r"\[(\d+)\]\s*(.*)", details, re.S)
    code = int(m.group(1)) if m else None
    text = m.group(2) if m else details
    base = _MESSAGES.get(code or 0) or text or str(e.code())
    if e.code() == grpc.StatusCode.UNAVAILABLE:
        base = "The device is not reachable (agent not running or connection lost)."
    elif e.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
        base = "The device did not answer in time."
    return OtaError(base, code, e.code(), text)


class OtaClient:
    def __init__(self, target: str):
        self.channel = grpc.aio.insecure_channel(target, options=[("grpc.enable_http_proxy", 0),
                                                                  ("grpc.max_receive_message_length", 8 << 20)])
        self.stub = pb_grpc.OtaStub(self.channel)

    async def close(self) -> None:
        await self.channel.close()

    async def _call(self, coro, timeout: float = 10.0):
        try:
            return await coro
        except grpc.aio.AioRpcError as e:
            raise _wrap(e) from None

    async def get_info(self):
        info = await self._call(self.stub.GetInfo(pb.GetInfoRequest(), timeout=10))
        if info.api_version != API_VERSION:
            raise OtaError(f"The device agent speaks API v{info.api_version}; this app needs v{API_VERSION}. "
                           "Update the app or the device.")
        return info

    async def get_layout(self):
        return await self._call(self.stub.GetLayout(pb.GetLayoutRequest(), timeout=10))

    async def inspect(self, package_id: str):
        return await self._call(self.stub.InspectPackage(pb.InspectRequest(package_id=package_id), timeout=60))

    async def start_install(self, package_id: str, target=pb.SLOT_UNSPECIFIED, allow_downgrade=False,
                            expected_running_version: str = ""):
        return await self._call(self.stub.StartInstall(pb.StartInstallRequest(
            package_id=package_id, target=target, allow_downgrade=allow_downgrade,
            expected_running_version=expected_running_version), timeout=60))

    async def watch_install(self, install_id: str = "", from_sequence: int = 0) -> AsyncIterator:
        call = self.stub.WatchInstall(pb.WatchInstallRequest(install_id=install_id, from_sequence=from_sequence))
        try:
            async for ev in call:
                yield ev
        except grpc.aio.AioRpcError as e:
            raise _wrap(e) from None

    async def cancel_install(self, install_id: str):
        return await self._call(self.stub.CancelInstall(pb.CancelInstallRequest(install_id=install_id), timeout=10))

    async def reboot(self, delay: int = 2):
        return await self._call(self.stub.Reboot(pb.RebootRequest(delay_seconds=delay), timeout=10))

    async def confirm(self, slot, force: bool = False):
        return await self._call(self.stub.ConfirmSlot(pb.ConfirmSlotRequest(slot=slot, force=force), timeout=20))

    async def rollback(self):
        return await self._call(self.stub.Rollback(pb.RollbackRequest(), timeout=20))

    async def discard(self, package_id: str):
        return await self._call(self.stub.DiscardPackage(pb.DiscardRequest(package_id=package_id), timeout=10))

    async def upload_status(self, upload_id: str):
        return await self._call(self.stub.GetUploadStatus(pb.UploadStatusRequest(upload_id=upload_id), timeout=10))

    async def upload(self, path: str | Path, upload_id: str,
                     progress: Callable[[int, int, float], None] | None = None):
        """Uploads `path` under `upload_id`, resuming from whatever the device already holds.

        `progress(sent, total, bytes_per_second)`. Returns the UploadResponse.
        """
        path = Path(path)
        total = path.stat().st_size
        sha = await asyncio.get_running_loop().run_in_executor(None, _sha256, path)
        st = await self.upload_status(upload_id)
        offset = st.received_bytes if (st.exists and not st.complete) else 0
        if st.exists and st.complete:
            return pb.UploadResponse(package_id=upload_id, received_bytes=total, sha256_ok=True)
        t0 = time.monotonic()

        async def gen():
            yield pb.UploadRequest(header=pb.UploadHeader(filename=path.name, size_bytes=total, sha256=sha,
                                                         upload_id=upload_id, resume_offset=offset))
            sent = offset
            with open(path, "rb") as f:
                f.seek(offset)
                while True:
                    data = await asyncio.get_running_loop().run_in_executor(None, f.read, CHUNK)
                    if not data:
                        break
                    yield pb.UploadRequest(chunk=pb.UploadChunk(data=data))
                    sent += len(data)
                    if progress:
                        dt = max(time.monotonic() - t0, 1e-6)
                        progress(sent, total, (sent - offset) / dt)
        return await self._call(self.stub.UploadPackage(gen()))


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def new_upload_id() -> str:
    return os.urandom(16).hex()
