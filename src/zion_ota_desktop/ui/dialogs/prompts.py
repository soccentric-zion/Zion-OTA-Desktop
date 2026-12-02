"""Themed, awaitable dialogs (no raw OS message boxes)."""
from __future__ import annotations

import asyncio
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLineEdit, QSpinBox,
                               QCheckBox, QVBoxLayout)

from zion_ota_desktop.core.devices import Device
from zion_ota_desktop.ui.widgets.basic import button, label


def _exec(dialog: QDialog) -> "asyncio.Future[int]":
    fut = asyncio.get_event_loop().create_future()
    dialog.finished.connect(lambda r: fut.done() or fut.set_result(r))
    dialog.open()
    return fut


class MessageDialog(QDialog):
    """Title, body and 1–3 buttons sized to their labels (never clipped)."""

    def __init__(self, parent, title: str, text: str, buttons: list[tuple[str, str, int]],
                 detail: str = ""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(16)
        lay.addWidget(label(title, "section"))
        body = label(text, "", wrap=True)
        lay.addWidget(body)
        if detail:
            d = label(detail, "muted", wrap=True)
            lay.addWidget(d)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        for text_, role, code in buttons:
            b = button(text_, role)
            b.clicked.connect(lambda _=False, c=code: self.done(c))
            row.addWidget(b)
        lay.addLayout(row)


async def ask(parent, title: str, text: str, ok: str = "OK", cancel: Optional[str] = "Cancel",
              role: str = "primary", detail: str = "") -> bool:
    btns = ([(cancel, "", 0)] if cancel else []) + [(ok, role, 1)]
    return await _exec(MessageDialog(parent, title, text, btns, detail)) == 1


async def confirm_host_key(parent, host: str, port: int, fingerprint: str) -> Optional[str]:
    dlg = MessageDialog(parent, "Trust this device?",
                        f"You are connecting to {host}:{port} for the first time. Check that this "
                        "fingerprint matches the device before trusting it.",
                        [("Cancel", "", 0), ("Trust once", "", 2), ("Trust and remember", "primary", 1)],
                        detail=fingerprint)
    r = await _exec(dlg)
    return {1: "remember", 2: "once"}.get(r)


async def ask_passphrase(parent, path: str) -> Optional[str]:
    dlg = QDialog(parent)
    dlg.setWindowTitle("SSH key passphrase")
    dlg.setMinimumWidth(440)
    lay = QVBoxLayout(dlg)
    lay.setContentsMargins(24, 24, 24, 24)
    lay.setSpacing(16)
    lay.addWidget(label("SSH key passphrase", "section"))
    lay.addWidget(label(f"Enter the passphrase for {path}. It is used once and never stored.", "", wrap=True))
    edit = QLineEdit()
    edit.setEchoMode(QLineEdit.Password)
    lay.addWidget(edit)
    row = QHBoxLayout()
    row.setSpacing(8)
    row.addStretch(1)
    c = button("Cancel", "", dlg.reject)
    ok = button("Unlock", "primary", dlg.accept)
    ok.setDefault(True)
    row.addWidget(c); row.addWidget(ok)
    lay.addLayout(row)
    edit.setFocus()
    r = await _exec(dlg)
    return edit.text() if r == QDialog.Accepted else None


class DeviceDialog(QDialog):
    def __init__(self, parent, device: Device | None = None):
        super().__init__(parent)
        self.setWindowTitle("Device" if device else "Add device")
        self.setModal(True)
        self.setMinimumWidth(480)
        self._id = device.id if device else None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(16)
        lay.addWidget(label("Edit device" if device else "Add device", "section"))
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(12)
        form.setLabelAlignment(Qt.AlignRight)
        self.name = QLineEdit(device.name if device else "")
        self.host = QLineEdit(device.host if device else "")
        self.host.setPlaceholderText("192.168.1.50 or kr260.local")
        self.port = QSpinBox(); self.port.setRange(1, 65535); self.port.setValue(device.port if device else 22)
        self.user = QLineEdit(device.username if device else "zion")
        key_row = QHBoxLayout(); key_row.setSpacing(8)
        self.key = QLineEdit(device.key_path if device else "")
        self.key.setPlaceholderText("Leave empty to use ssh-agent and ~/.ssh keys")
        browse = button("Browse…", "", self._browse)
        key_row.addWidget(self.key, 1); key_row.addWidget(browse)
        self.direct = QCheckBox("Developer: plain gRPC to host:port, no SSH (fake agent)")
        self.direct.setChecked(bool(device and device.transport == "direct"))
        form.addRow("Name", self.name)
        form.addRow("Host", self.host)
        form.addRow("Port", self.port)
        form.addRow("User", self.user)
        form.addRow("SSH key", key_row)
        form.addRow("", self.direct)
        lay.addLayout(form)
        self.error = label("", "muted", wrap=True)
        lay.addWidget(self.error)
        row = QHBoxLayout(); row.setSpacing(8); row.addStretch(1)
        row.addWidget(button("Cancel", "", self.reject))
        save = button("Save", "primary", self._save)
        save.setDefault(True)
        row.addWidget(save)
        lay.addLayout(row)

    def _browse(self):
        p, _ = QFileDialog.getOpenFileName(self, "Choose SSH private key")
        if p:
            self.key.setText(p)

    def _save(self):
        if not self.host.text().strip():
            self.error.setText("Enter a host name or IP address.")
            return
        self.accept()

    def device(self) -> Device:
        d = Device(name=self.name.text().strip() or self.host.text().strip(), host=self.host.text().strip(),
                   port=self.port.value(), username=self.user.text().strip() or "zion",
                   key_path=self.key.text().strip(), transport="direct" if self.direct.isChecked() else "ssh")
        if self._id:
            d.id = self._id
        return d
