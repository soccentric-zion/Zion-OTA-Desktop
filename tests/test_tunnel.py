"""SSH tunnel against an in-process asyncssh server that forwards stream-local connections to the
fake agent (the way sshd forwards to /run/zion-ota/agent.sock on a device)."""
import asyncio

import asyncssh
import pytest

from conftest import run
from zion_ota_desktop.core.devices import Device
from zion_ota_desktop.core.session import Hooks, Session
from zion_ota_desktop.core.ssh_tunnel import (AuthFailed, HostKeyChanged, HostKeyRejected, KnownHosts,
                                              SshTunnel, Unreachable)
from zion_ota_desktop.devtools.fake_agent import FakeAgent


class Server(asyncssh.SSHServer):
    agent_port = 0

    def unix_connection_requested(self, dest_path):
        port = self.agent_port

        async def handler(reader, writer):
            r2, w2 = await asyncio.open_connection("127.0.0.1", port)

            async def pipe(a, b):
                try:
                    while data := await a.read(65536):
                        b.write(data)
                        await b.drain()
                except Exception:
                    pass
                finally:
                    b.close()
            await asyncio.gather(pipe(reader, w2), pipe(r2, writer))
        return handler


async def ssh_fixture(tmp_path, agent_port):
    host_key = asyncssh.generate_private_key("ssh-ed25519")
    client_key = asyncssh.generate_private_key("ssh-ed25519")
    other_key = asyncssh.generate_private_key("ssh-ed25519")
    kp = tmp_path / "id_test"
    kp.write_bytes(client_key.export_private_key())
    kp.chmod(0o600)
    auth = tmp_path / "authorized_keys"
    auth.write_bytes(client_key.export_public_key())
    op = tmp_path / "id_other"
    op.write_bytes(other_key.export_private_key())
    Server.agent_port = agent_port
    server = await asyncssh.listen("127.0.0.1", 0, server_factory=Server, server_host_keys=[host_key],
                                   authorized_client_keys=str(auth))
    return server, server.sockets[0].getsockname()[1], str(kp), str(op)


async def confirm_remember(host, port, fp):
    return "remember"


def test_connect_through_ssh_tunnel_and_pin_host_key(tmp_path):
    async def go():
        agent = FakeAgent(speed=20)
        aport = await agent.start()
        server, port, key, _ = await ssh_fixture(tmp_path, aport)
        kh = KnownHosts(tmp_path / "kh.json")
        asked = []

        async def confirm(host, p, fp):
            asked.append(fp)
            return "remember"
        s = Session(Hooks(confirm_host_key=confirm), kh)
        dev = Device(name="t", host="127.0.0.1", port=port, username="zion", key_path=key)
        try:
            await s.connect_device(dev)
            assert s.info.hostname == "zion-fake" and len(asked) == 1
            assert kh.get("127.0.0.1", port)["fingerprint"].startswith("SHA256:")
            await s.disconnect()
            await s.connect_device(dev)         # second connect: pinned, no prompt
            assert len(asked) == 1 and s.connected
        finally:
            await s.disconnect(); server.close(); await agent.stop()
    run(go())


def test_changed_host_key_is_refused(tmp_path):
    async def go():
        agent = FakeAgent()
        aport = await agent.start()
        server, port, key, _ = await ssh_fixture(tmp_path, aport)
        kh = KnownHosts(tmp_path / "kh.json")
        kh.set("127.0.0.1", port, "SHA256:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "x")
        t = SshTunnel("127.0.0.1", port, "zion", key, kh, confirm_remember)
        try:
            with pytest.raises(HostKeyChanged):
                await t.open()
        finally:
            server.close(); await agent.stop()
    run(go())


def test_rejected_unknown_host_key(tmp_path):
    async def go():
        agent = FakeAgent()
        aport = await agent.start()
        server, port, key, _ = await ssh_fixture(tmp_path, aport)

        async def no(host, p, fp):
            return None
        t = SshTunnel("127.0.0.1", port, "zion", key, KnownHosts(tmp_path / "kh.json"), no)
        try:
            with pytest.raises(HostKeyRejected):
                await t.open()
        finally:
            server.close(); await agent.stop()
    run(go())


def test_wrong_key_is_auth_failed(tmp_path):
    async def go():
        agent = FakeAgent()
        aport = await agent.start()
        server, port, _, other = await ssh_fixture(tmp_path, aport)
        t = SshTunnel("127.0.0.1", port, "zion", other, KnownHosts(tmp_path / "kh.json"), confirm_remember)
        try:
            with pytest.raises(AuthFailed):
                await t.open()
        finally:
            server.close(); await agent.stop()
    run(go())


def test_unreachable_host(tmp_path):
    async def go():
        t = SshTunnel("127.0.0.1", 1, "zion", "", KnownHosts(tmp_path / "kh.json"), confirm_remember)
        with pytest.raises(Unreachable):
            await t.open()
    run(go())


def test_encrypted_key_asks_for_passphrase(tmp_path):
    async def go():
        agent = FakeAgent()
        aport = await agent.start()
        server, port, key, _ = await ssh_fixture(tmp_path, aport)
        k = asyncssh.read_private_key(key)
        enc = tmp_path / "id_enc"
        enc.write_bytes(k.export_private_key(passphrase="hunter2"))
        enc.chmod(0o600)
        asked = []

        async def pw(path):
            asked.append(path)
            return "hunter2"
        t = SshTunnel("127.0.0.1", port, "zion", str(enc), KnownHosts(tmp_path / "kh.json"), confirm_remember, pw)
        try:
            lp = await t.open()
            assert lp > 0 and asked == [str(enc)]
        finally:
            await t.close(); server.close(); await agent.stop()
    run(go())
