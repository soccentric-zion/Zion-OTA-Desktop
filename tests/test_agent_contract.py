"""Contract test: the desktop client against the REAL agent binary (fake device root).
Skipped unless the agent is built: set ZION_OTA_AGENT_DIR to a Zion-OTA-Agent checkout."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from conftest import run
from zion_ota_desktop.core.ota_client import OtaClient, OtaError, new_upload_id
from zion_ota_desktop.core.proto import pb

AGENT_DIR = Path(os.environ.get("ZION_OTA_AGENT_DIR", Path(__file__).resolve().parents[2] / "Zion-OTA-Agent"))
AGENT = AGENT_DIR / "build" / "zion-ota-agent"
pytestmark = pytest.mark.skipif(not AGENT.exists(), reason="agent binary not built")


@pytest.fixture()
def agent():
    base = Path(tempfile.mkdtemp(prefix="zo-c-"))
    root = base / "root"
    subprocess.run([sys.executable, str(AGENT_DIR / "tools" / "make_fake_root.py"), str(root), "--slot", "a"],
                   check=True, capture_output=True)
    sock = base / "a.sock"
    p = subprocess.Popen([str(AGENT), "--socket", str(sock), "--root", str(root), "--group", "no-such-group",
                          "--no-commands"], stderr=subprocess.DEVNULL)
    for _ in range(50):
        if sock.exists():
            break
        time.sleep(0.1)
    yield f"unix:{sock}", root
    p.terminate()
    p.wait(5)


def test_info_layout_upload_status_and_error_codes(agent, tmp_path):
    target, root = agent

    async def go():
        c = OtaClient(target)
        try:
            info = await c.get_info()
            assert info.api_version == 1 and info.board.startswith("Xilinx Kria")
            lay = await c.get_layout()
            assert lay.slot_a.running and lay.recommended_target == pb.SLOT_B
            st = await c.upload_status(new_upload_id())
            assert not st.exists
            # a garbage package uploads fine but is refused with a stable, mapped error
            junk = tmp_path / "junk.swu"
            junk.write_bytes(os.urandom(50_000))
            uid = new_upload_id()
            resp = await c.upload(junk, uid)
            assert resp.package_id == uid
            ins = await c.inspect(uid)
            assert not ins.signature_valid
            with pytest.raises(OtaError) as e:
                await c.start_install(uid)
            assert e.value.code == 1001 and "signed" in str(e.value)
            with pytest.raises(OtaError) as e:
                await c.reboot()
            assert e.value.code == 1011
        finally:
            await c.close()
    run(go())
