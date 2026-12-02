"""Zion OTA Desktop entry point.   python -m zion_ota_desktop [--demo]"""
from __future__ import annotations

import argparse
import asyncio
import sys


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="zion-ota")
    ap.add_argument("--demo", action="store_true", help="start with a built-in fake device (no hardware needed)")
    args, qt_args = ap.parse_known_args(argv)

    from PySide6.QtWidgets import QApplication
    import qasync

    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationName("Zion OTA")
    app.setOrganizationName("Soccentric")
    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)

    from zion_ota_desktop.core.devices import Device, DeviceStore
    from zion_ota_desktop.ui.main_window import MainWindow

    store = DeviceStore()
    agent = None
    if args.demo:
        from zion_ota_desktop.devtools.fake_agent import FakeAgent
        agent = FakeAgent()
        port = loop.run_until_complete(agent.start())
        if not any(d.transport == "direct" and d.port == port for d in store.devices):
            store.devices = [d for d in store.devices if d.name != "Demo device"]
            store.upsert(Device(name="Demo device", host="127.0.0.1", port=port, transport="direct"))
    win = MainWindow(store)
    win.show()
    with loop:
        code = loop.run_forever()
    return code or 0


if __name__ == "__main__":
    raise SystemExit(main())
