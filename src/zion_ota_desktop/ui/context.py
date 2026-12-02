from __future__ import annotations

from dataclasses import dataclass

from zion_ota_desktop.core.devices import DeviceStore
from zion_ota_desktop.core.flash import FlashController
from zion_ota_desktop.core.session import Session


@dataclass
class Ctx:
    window: object            # MainWindow (dialog parent, log sink)
    session: Session
    flash: FlashController
    devices: DeviceStore

    def log(self, msg: str) -> None:
        self.window.log_message(msg)
