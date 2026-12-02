"""Saved devices. Records hold NO secrets: only the key *path*, never a passphrase."""
from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from zion_ota_desktop.util.paths import config_dir


@dataclass
class Device:
    name: str
    host: str
    port: int = 22
    username: str = "zion"
    key_path: str = ""            # empty = ssh-agent and default keys in ~/.ssh
    transport: str = "ssh"        # "ssh" (normal) or "direct" (developer: plain gRPC host:port)
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    last_seen: str = ""

    def label(self) -> str:
        return f"{self.name}  ({self.username}@{self.host}:{self.port})"


class DeviceStore:
    def __init__(self, path: Path | None = None):
        self.path = path or (config_dir() / "devices.json")
        self.devices: list[Device] = []
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text())
            self.devices = [Device(**d) for d in raw.get("devices", [])]
        except (OSError, ValueError, TypeError):
            self.devices = []

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"devices": [asdict(d) for d in self.devices]}, indent=2))
        tmp.replace(self.path)

    def upsert(self, dev: Device) -> None:
        for i, d in enumerate(self.devices):
            if d.id == dev.id:
                self.devices[i] = dev
                break
        else:
            self.devices.append(dev)
        self.save()

    def remove(self, dev_id: str) -> None:
        self.devices = [d for d in self.devices if d.id != dev_id]
        self.save()
