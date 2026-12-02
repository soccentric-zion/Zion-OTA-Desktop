from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from zion_ota_desktop.core.session import State
from zion_ota_desktop.ui.async_utils import spawn
from zion_ota_desktop.ui.context import Ctx
from zion_ota_desktop.ui.dialogs.prompts import DeviceDialog, ask
from zion_ota_desktop.ui.widgets.basic import Banner, Card, button, label
from zion_ota_desktop.util import humanize


class DevicesPage(QWidget):
    def __init__(self, ctx: Ctx):
        super().__init__()
        self.setObjectName("page")
        self.ctx = ctx
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(16)
        root.addWidget(label("Devices", "title"))
        self.banner = Banner()
        root.addWidget(self.banner)

        cols = QHBoxLayout()
        cols.setSpacing(16)
        root.addLayout(cols, 1)

        # saved devices
        left = Card()
        left.body.addWidget(label("Saved devices", "section"))
        self.list = QListWidget()
        self.list.setAccessibleName("Saved devices")
        self.list.itemDoubleClicked.connect(lambda _: self.toggle_connection())
        self.list.currentRowChanged.connect(lambda _: self._sync_buttons())
        left.body.addWidget(self.list, 1)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.add_btn = button("Add…", "", self.add)
        self.edit_btn = button("Edit…", "", self.edit)
        self.rm_btn = button("Remove", "danger", self.remove)
        for b in (self.add_btn, self.edit_btn, self.rm_btn):
            row.addWidget(b)
        row.addStretch(1)
        self.connect_btn = button("Connect", "primary", self.toggle_connection)
        row.addWidget(self.connect_btn)
        left.body.addLayout(row)
        cols.addWidget(left, 1)

        # connected device
        right = Card()
        right.body.addWidget(label("Connected device", "section"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(12)
        self.fields: dict[str, object] = {}
        for i, (key, title) in enumerate([("name", "Hostname"), ("board", "Board"), ("os", "OS version"),
                                          ("kernel", "Kernel"), ("agent", "OTA agent"), ("hw", "Hardware revision"),
                                          ("uptime", "Uptime")]):
            grid.addWidget(label(title, "body2"), i, 0, Qt.AlignTop)
            v = label("—", "metric", wrap=True)
            self.fields[key] = v
            grid.addWidget(v, i, 1)
        grid.setColumnStretch(1, 1)
        right.body.addLayout(grid)
        right.body.addStretch(1)
        cols.addWidget(right, 1)

        ctx.session.stateChanged.connect(self._on_state)
        ctx.session.infoChanged.connect(self._on_info)
        self.refresh()

    # ---- list ----
    def refresh(self) -> None:
        cur = self._selected().id if self._selected() else None
        self.list.clear()
        for d in self.ctx.devices.devices:
            it = QListWidgetItem(d.label())
            it.setData(Qt.UserRole, d.id)
            it.setToolTip(d.label())
            self.list.addItem(it)
            if d.id == cur:
                self.list.setCurrentItem(it)
        if self.list.count() and self.list.currentRow() < 0:
            self.list.setCurrentRow(0)
        self._sync_buttons()

    def _selected(self):
        it = self.list.currentItem()
        if not it:
            return None
        return next((d for d in self.ctx.devices.devices if d.id == it.data(Qt.UserRole)), None)

    def _sync_buttons(self) -> None:
        st = self.ctx.session.state
        busy = st in (State.CONNECTING, State.RECONNECTING)
        has = self._selected() is not None
        self.connect_btn.setText("Disconnect" if st == State.CONNECTED else "Connecting…" if busy else "Connect")
        self.connect_btn.setEnabled(has and not busy or st == State.CONNECTED)
        self.edit_btn.setEnabled(has and st == State.DISCONNECTED)
        self.rm_btn.setEnabled(has and st == State.DISCONNECTED)
        self.add_btn.setEnabled(st == State.DISCONNECTED)

    def add(self) -> None:
        dlg = DeviceDialog(self.window())
        if dlg.exec() == DeviceDialog.Accepted:
            self.ctx.devices.upsert(dlg.device())
            self.refresh()

    def edit(self) -> None:
        d = self._selected()
        if not d:
            return
        dlg = DeviceDialog(self.window(), d)
        if dlg.exec() == DeviceDialog.Accepted:
            self.ctx.devices.upsert(dlg.device())
            self.refresh()

    def remove(self) -> None:
        d = self._selected()
        if not d:
            return
        async def go():
            if await ask(self.window(), "Remove device?", f"Remove “{d.name}” from the saved devices? The device itself is not changed.",
                         ok="Remove", role="danger"):
                self.ctx.devices.remove(d.id)
                self.refresh()
        spawn(go(), lambda m: self.banner.show_message(m, "error"))

    # ---- connection ----
    def toggle_connection(self) -> None:
        s = self.ctx.session
        if s.state == State.CONNECTED:
            spawn(s.disconnect(), lambda m: self.banner.show_message(m, "error"))
            return
        d = self._selected()
        if not d or s.state != State.DISCONNECTED:
            return
        self.banner.clear()
        self.ctx.log(f"Connecting to {d.host}:{d.port} as {d.username}…")
        spawn(s.connect_device(d), self._connect_failed)

    def _connect_failed(self, msg: str) -> None:
        self.banner.show_message(msg, "error")
        self.ctx.log(f"Connect failed: {msg}")

    def _on_state(self, state: str) -> None:
        self._sync_buttons()
        if state == State.RECONNECTING.value:
            self.banner.show_message("Connection lost. Trying to reconnect…", "warn")
        elif state == State.CONNECTED.value:
            self.banner.clear()
        elif state == State.DISCONNECTED.value:
            for v in self.fields.values():
                v.setText("—")

    def _on_info(self, info) -> None:
        f = self.fields
        f["name"].setText(info.hostname or "—")
        f["board"].setText(info.board or "—")
        f["os"].setText(f"{info.os_name} {info.os_version}".strip() or "—")
        f["kernel"].setText(info.kernel or "—")
        f["agent"].setText(f"{info.agent_version} (API v{info.api_version})")
        f["hw"].setText(info.hardware_revision or "—")
        f["uptime"].setText(humanize.duration(info.uptime_seconds))
