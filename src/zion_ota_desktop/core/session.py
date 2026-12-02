"""Session: one connected device. Owns the SSH tunnel, the gRPC client and a layout poller, and
reconnects automatically after a drop or a reboot."""
from __future__ import annotations

import asyncio
import enum
import time
from dataclasses import dataclass
from typing import Optional

from PySide6.QtCore import QObject, Signal

from .devices import Device
from .ota_client import OtaClient, OtaError
from .ssh_tunnel import (AskPassphrase, ConfirmHostKey, KnownHosts, SshTunnel, TunnelError)

POLL_SECONDS = 2.0


class State(str, enum.Enum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    RECONNECTING = "reconnecting"


@dataclass
class Hooks:
    confirm_host_key: Optional[ConfirmHostKey] = None
    ask_passphrase: Optional[AskPassphrase] = None


class Session(QObject):
    stateChanged = Signal(str)
    infoChanged = Signal(object)       # GetInfoResponse
    layoutChanged = Signal(object)     # GetLayoutResponse
    lost = Signal(str)                 # reason
    log = Signal(str)

    def __init__(self, hooks: Hooks | None = None, known_hosts: KnownHosts | None = None, parent=None):
        super().__init__(parent)
        self.hooks = hooks or Hooks()
        self.known_hosts = known_hosts or KnownHosts()
        self.state = State.DISCONNECTED
        self.device: Device | None = None
        self.client: OtaClient | None = None
        self.info = None
        self.layout = None
        self._tunnel: SshTunnel | None = None
        self._poll: asyncio.Task | None = None
        self._up = asyncio.Event()
        self._reconnect_deadline = 0.0
        self._want_connected = False
        self._lost_event = asyncio.Event()

    # --- state ---
    def _set(self, s: State) -> None:
        self.state = s
        self.stateChanged.emit(s.value)

    @property
    def connected(self) -> bool:
        return self.state == State.CONNECTED

    # --- connect / disconnect ---
    async def connect_device(self, device: Device) -> None:
        await self.disconnect()
        self.device = device
        self._want_connected = True
        self._set(State.CONNECTING)
        try:
            await self._open()
        except Exception:
            self._want_connected = False
            await self._teardown()
            self._set(State.DISCONNECTED)
            raise
        self._poll = asyncio.ensure_future(self._poll_loop())

    async def _open(self) -> None:
        d = self.device
        assert d is not None
        if d.transport == "direct":
            target = f"{d.host}:{d.port}"
        else:
            self._tunnel = SshTunnel(d.host, d.port, d.username, d.key_path, self.known_hosts,
                                     self.hooks.confirm_host_key, self.hooks.ask_passphrase)
            port = await self._tunnel.open()
            self._tunnel.on_lost(lambda: self._on_tunnel_lost())
            target = f"127.0.0.1:{port}"
        self.client = OtaClient(target)
        try:
            self.info = await self.client.get_info()
            self.layout = await self.client.get_layout()
        except OtaError:
            await self._teardown()
            raise
        self._up.set()
        self._lost_event.clear()
        self._set(State.CONNECTED)
        self.log.emit(f"Connected to {self.info.hostname or d.host} ({self.info.board}), agent {self.info.agent_version}")
        self.infoChanged.emit(self.info)
        self.layoutChanged.emit(self.layout)

    async def _teardown(self) -> None:
        self._up.clear()
        if self.client:
            await self.client.close()
            self.client = None
        if self._tunnel:
            await self._tunnel.close()
            self._tunnel = None

    async def disconnect(self) -> None:
        self._want_connected = False
        if self._poll:
            self._poll.cancel()
            self._poll = None
        await self._teardown()
        if self.state != State.DISCONNECTED:
            self._set(State.DISCONNECTED)

    # --- polling / reconnect ---
    def _on_tunnel_lost(self) -> None:
        if self._want_connected and self.state == State.CONNECTED:
            asyncio.ensure_future(self._handle_loss("SSH connection closed"))

    async def refresh(self):
        if self.client:
            self.layout = await self.client.get_layout()
            self.layoutChanged.emit(self.layout)
            return self.layout

    async def _poll_loop(self) -> None:
        while self._want_connected:
            try:
                await asyncio.sleep(POLL_SECONDS)
                if self.state == State.CONNECTED and self.client:
                    self.layout = await self.client.get_layout()
                    self.layoutChanged.emit(self.layout)
            except asyncio.CancelledError:
                return
            except OtaError as e:
                if e.is_connection_problem:
                    await self._handle_loss(str(e))
            except Exception as e:  # keep polling; surface in the log
                self.log.emit(f"poll error: {e}")

    async def _handle_loss(self, reason: str) -> None:
        if self.state != State.CONNECTED:
            return
        self._up.clear()
        self._lost_event.set()
        self._set(State.RECONNECTING)
        self.lost.emit(reason)
        self.log.emit(f"Connection lost: {reason}")
        await self._teardown()
        if time.monotonic() > self._reconnect_deadline:
            self._reconnect_deadline = time.monotonic() + 30   # default grace for blips
        delay = 1.0
        while self._want_connected and time.monotonic() < self._reconnect_deadline:
            try:
                await self._open()
                self.log.emit("Reconnected")
                return
            except (TunnelError, OtaError) as e:
                self.log.emit(f"Reconnect failed: {e}")
                await asyncio.sleep(delay)
                delay = min(delay * 1.5, 5.0)
        self._want_connected = False
        self._set(State.DISCONNECTED)
        self.log.emit("Gave up reconnecting")

    def expect_reboot(self, timeout: float = 300.0) -> None:
        """Extends the reconnect window so a reboot does not end the session."""
        self._reconnect_deadline = time.monotonic() + timeout
        self._lost_event.clear()

    async def wait_lost(self, timeout: float) -> bool:
        try:
            await asyncio.wait_for(self._lost_event.wait(), timeout)
            return True
        except asyncio.TimeoutError:
            return False

    async def wait_connected(self, timeout: float) -> bool:
        try:
            await asyncio.wait_for(self._up.wait(), timeout)
            return True
        except asyncio.TimeoutError:
            return False
