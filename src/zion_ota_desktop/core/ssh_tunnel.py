"""SSH tunnel to the agent's Unix socket.

The agent listens only on /run/zion-ota/agent.sock. We authenticate with the operator's SSH key
and forward a loopback port (127.0.0.1, ephemeral) to that socket; gRPC then talks to the
loopback port. Host keys are pinned per device: a changed key is a hard error.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Awaitable, Callable, Optional

import asyncssh

from zion_ota_desktop.util.paths import config_dir

REMOTE_SOCKET = "/run/zion-ota/agent.sock"


class TunnelError(Exception):
    """Base class; str() is safe to show to the user."""


class HostKeyChanged(TunnelError):
    def __init__(self, host: str, old: str, new: str):
        super().__init__(f"The host key of {host} has changed.\nExpected {old}\nGot      {new}\n"
                         "This could be a different device or an attack. Remove the saved key only "
                         "if you re-flashed the device.")
        self.old, self.new = old, new


class HostKeyRejected(TunnelError):
    pass


class AuthFailed(TunnelError):
    pass


class Unreachable(TunnelError):
    pass


class AgentUnavailable(TunnelError):
    pass


class KnownHosts:
    """App-owned host key pins (the user's ~/.ssh/known_hosts is left alone)."""

    def __init__(self, path: Path | None = None):
        self.path = path or (config_dir() / "known_hosts.json")
        try:
            self._d = json.loads(self.path.read_text())
        except (OSError, ValueError):
            self._d = {}

    @staticmethod
    def _k(host: str, port: int) -> str:
        return f"{host}:{port}"

    def get(self, host: str, port: int) -> Optional[dict]:
        return self._d.get(self._k(host, port))

    def set(self, host: str, port: int, fingerprint: str, public_key: str) -> None:
        self._d[self._k(host, port)] = {"fingerprint": fingerprint, "key": public_key}
        self.path.write_text(json.dumps(self._d, indent=2))

    def forget(self, host: str, port: int) -> None:
        self._d.pop(self._k(host, port), None)
        self.path.write_text(json.dumps(self._d, indent=2))


# (host, port, fingerprint) -> "remember" | "once" | None
ConfirmHostKey = Callable[[str, int, str], Awaitable[Optional[str]]]
# path -> passphrase | None
AskPassphrase = Callable[[str], Awaitable[Optional[str]]]


def default_key_paths() -> list[str]:
    ssh = Path.home() / ".ssh"
    return [str(ssh / n) for n in ("id_ed25519", "id_ecdsa", "id_rsa") if (ssh / n).exists()]


class SshTunnel:
    def __init__(self, host: str, port: int, username: str, key_path: str = "",
                 known_hosts: KnownHosts | None = None,
                 confirm_host_key: ConfirmHostKey | None = None,
                 ask_passphrase: AskPassphrase | None = None,
                 remote_socket: str = REMOTE_SOCKET):
        self.host, self.port, self.username = host, port, username
        self.key_path = key_path
        self.known_hosts = known_hosts or KnownHosts()
        self.confirm_host_key = confirm_host_key
        self.ask_passphrase = ask_passphrase
        self.remote_socket = remote_socket
        self._conn: asyncssh.SSHClientConnection | None = None
        self._listener = None
        self.local_port = 0

    async def _load_keys(self) -> list:
        keys = []
        paths = [self.key_path] if self.key_path else default_key_paths()
        for p in paths:
            try:
                keys.append(asyncssh.read_private_key(p))
            except (asyncssh.KeyImportError, asyncssh.KeyEncryptionError):
                pw = await self.ask_passphrase(p) if self.ask_passphrase else None
                if pw is None:
                    continue
                try:
                    keys.append(asyncssh.read_private_key(p, pw))
                except (asyncssh.KeyImportError, asyncssh.KeyEncryptionError) as e:
                    raise AuthFailed(f"Wrong passphrase for {p}") from e
            except OSError as e:
                raise AuthFailed(f"Cannot read key {p}: {e.strerror or e}") from e
        return keys

    async def _pin_host_key(self):
        try:
            server_key = await asyncio.wait_for(asyncssh.get_server_host_key(self.host, self.port), 10)
        except (OSError, asyncio.TimeoutError, asyncssh.Error) as e:
            raise Unreachable(f"Cannot reach {self.host}:{self.port}: {e}") from e
        if server_key is None:
            raise Unreachable(f"No host key from {self.host}:{self.port}")
        fp = server_key.get_fingerprint("sha256")
        pinned = self.known_hosts.get(self.host, self.port)
        if pinned is None:
            answer = await self.confirm_host_key(self.host, self.port, fp) if self.confirm_host_key else None
            if answer is None:
                raise HostKeyRejected(f"Host key of {self.host} was not trusted ({fp})")
            if answer == "remember":
                self.known_hosts.set(self.host, self.port, fp, server_key.export_public_key().decode())
        elif pinned["fingerprint"] != fp:
            raise HostKeyChanged(self.host, pinned["fingerprint"], fp)
        return server_key

    async def open(self) -> int:
        """Connects and returns the local loopback port that reaches the agent."""
        server_key = await self._pin_host_key()
        keys = await self._load_keys()
        try:
            self._conn = await asyncssh.connect(
                self.host, self.port, username=self.username,
                client_keys=keys or None, known_hosts=([server_key], [], []),
                connect_timeout=10, keepalive_interval=10, keepalive_count_max=3)
        except asyncssh.PermissionDenied as e:
            raise AuthFailed(f"{self.username}@{self.host} refused the key. Is your public key in "
                             f"~{self.username}/.ssh/authorized_keys on the device?") from e
        except (OSError, asyncssh.Error) as e:
            raise Unreachable(f"SSH connection to {self.host}:{self.port} failed: {e}") from e
        try:
            self._listener = await self._conn.forward_local_port_to_path("127.0.0.1", 0, self.remote_socket)
        except (OSError, asyncssh.Error) as e:
            await self.close()
            raise AgentUnavailable(f"Cannot open the agent socket: {e}") from e
        self.local_port = self._listener.get_port()
        return self.local_port

    def on_lost(self, callback: Callable[[], None]) -> None:
        """Calls `callback` (from the event loop) when the SSH connection drops."""
        async def watch():
            if self._conn:
                await self._conn.wait_closed()
                callback()
        self._watch = asyncio.ensure_future(watch())

    async def close(self) -> None:
        if getattr(self, "_watch", None):
            self._watch.cancel()
        if self._listener:
            self._listener.close()
            self._listener = None
        if self._conn:
            self._conn.close()
            try:
                await self._conn.wait_closed()
            except Exception:
                pass
            self._conn = None
