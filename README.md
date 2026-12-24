# Zion-OTA-Desktop

PySide6 desktop app (macOS, Windows, Linux) to flash OTA artifacts to Zion devices. It connects to
the on-device [Zion-OTA-Agent](https://github.com/soccentric-zion/Zion-OTA-Agent) over gRPC through
an SSH tunnel (your `~/.ssh` keys / `ssh-agent`), shows the A/B layout graphically, uploads a signed
`.swu`, streams install progress, then asks to reboot and to confirm the new slot.

- `proto/` is a pinned copy of the agent's `ota.proto` (`proto/PROTO_VERSION` = agent commit)
- Full design, milestones and test plan: `Plan.md` in the Zion repo

## Status
Working end to end against the fake device and, through the SSH tunnel, an in-process SSH server
(`pytest`): connect with host-key pinning, A/B layout view, drag-and-drop `.swu`, resumable upload,
package verdict, install with live progress, reboot prompt, reconnect, confirm or roll back.
Not yet exercised on a real board (needs the agent in the image, see `Zion-OTA-Agent`).

## Build
```bash
make            # venv + gRPC stubs + standalone bundle in dist/ZionOTA/
make check      # lint + tests
make demo       # run from source with a built-in fake device
make help       # all targets
```
PyInstaller builds for the OS it runs on, so build on each of macOS, Windows (Git Bash) and Linux.

## Run from source
```bash
python -m venv .venv && . .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m zion_ota_desktop --demo               # built-in fake device, no hardware needed
python -m zion_ota_desktop                      # real use: add your device, connect over SSH
```
SSH is off on a new device: turn it on and add your public key in the SSH settings of the device's
web page. The first connection asks you to trust the device's host key; a changed key is refused.

## Test
```bash
pytest -q                          # core flow, SSH tunnel, UI smoke (headless)
ZION_OTA_SHOTS=/tmp/shots pytest tests/test_ui_smoke.py   # also save screenshots of every screen
```

## License

Dual licensed.

- **AGPL-3.0-only:** free for personal use, education, research and prototyping. You can also ship it if you publish your source as the [AGPL](LICENSE) requires.
- **Production license:** for products that keep their source closed, contact info@soccentric.com.

Third-party code in this repository keeps its own license.
