from __future__ import annotations

import asyncio

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QSizePolicy, QStackedWidget,
                               QToolButton, QVBoxLayout, QWidget)

from zion_ota_desktop import __version__
from zion_ota_desktop.core.devices import DeviceStore
from zion_ota_desktop.core.flash import FlashController
from zion_ota_desktop.core.session import Hooks, Session
from zion_ota_desktop.ui import icons
from zion_ota_desktop.ui.context import Ctx
from zion_ota_desktop.ui.dialogs import prompts
from zion_ota_desktop.ui.pages.devices import DevicesPage
from zion_ota_desktop.ui.pages.flash import FlashPage
from zion_ota_desktop.ui.pages.layout import LayoutPage
from zion_ota_desktop.ui.pages.log import LogPage
from zion_ota_desktop.ui.theme import Theme

PAGES = [("Devices", "device"), ("Layout", "layout"), ("Flash", "flash"), ("Log", "log")]


class MainWindow(QMainWindow):
    def __init__(self, devices: DeviceStore | None = None):
        super().__init__()
        self.setWindowTitle("Zion OTA")
        self.setMinimumSize(960, 640)
        self.resize(1120, 780)

        hooks = Hooks(confirm_host_key=lambda h, p, fp: prompts.confirm_host_key(self, h, p, fp),
                      ask_passphrase=lambda path: prompts.ask_passphrase(self, path))
        self.session = Session(hooks)
        self.flash = FlashController(self.session)
        self.ctx = Ctx(self, self.session, self.flash, devices or DeviceStore())
        self.log_page = LogPage()
        self.session.log.connect(self.log_message)
        self.flash.log.connect(self.log_message)

        central = QWidget()
        central.setObjectName("content")
        self.setCentralWidget(central)
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        # --- sidebar ---
        self.sidebar = QWidget()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(224)
        sb = QVBoxLayout(self.sidebar)
        sb.setContentsMargins(16, 24, 16, 16)
        sb.setSpacing(8)
        brand = QLabel("Zion OTA")
        brand.setProperty("role", "section")
        sb.addWidget(brand)
        sb.addSpacing(16)
        self.nav: list[QToolButton] = []
        for i, (title, _) in enumerate(PAGES):
            b = QToolButton()
            b.setObjectName("navButton")
            b.setText(title)
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setFocusPolicy(Qt.TabFocus)           # keyboard users get a ring; mouse clicks do not
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setIconSize(QSize(24, 24))
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setToolTip(f"{title}  (Ctrl+{i + 1})")
            b.clicked.connect(lambda _=False, n=i: self._switch_page(n))
            sb.addWidget(b)
            self.nav.append(b)
        sb.addStretch(1)
        self.conn_label = QLabel("Not connected")
        self.conn_label.setProperty("role", "muted")
        self.conn_label.setWordWrap(True)
        sb.addWidget(self.conn_label)
        row.addWidget(self.sidebar)

        # --- pages ---
        self.stack = QStackedWidget()
        self.devices_page = DevicesPage(self.ctx)
        self.layout_page = LayoutPage(self.ctx)
        self.flash_page = FlashPage(self.ctx)
        for p in (self.devices_page, self.layout_page, self.flash_page, self.log_page):
            self.stack.addWidget(p)
        row.addWidget(self.stack, 1)

        self.status_label = QLabel("Not connected")
        self.statusBar().addWidget(self.status_label, 1)
        self.session.stateChanged.connect(self._on_state)
        self.session.infoChanged.connect(lambda i: self.conn_label.setText(f"{i.hostname or 'device'}\n{i.board}"))

        self._build_menus()
        self.apply_theme()
        self._switch_page(0)
        self.setFocus()

    # ---- central page switch: sidebar, menu and stack all follow this one method ----
    def _switch_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, b in enumerate(self.nav):
            b.setChecked(i == index)
        for i, a in enumerate(self.page_actions):
            a.setChecked(i == index)

    def _build_menus(self) -> None:
        mb = self.menuBar()
        file_m = mb.addMenu("&File")
        self.connect_action = QAction("&Connect / Disconnect", self)
        self.connect_action.setShortcut("Ctrl+Shift+K")
        self.connect_action.triggered.connect(lambda: (self._switch_page(0), self.devices_page.toggle_connection()))
        file_m.addAction(self.connect_action)
        open_a = QAction("&Open Package…", self)
        open_a.setShortcut(QKeySequence.Open)
        open_a.triggered.connect(lambda: (self._switch_page(2), self.flash_page._choose()))
        file_m.addAction(open_a)
        file_m.addSeparator()
        quit_a = QAction("&Quit", self)
        quit_a.setShortcut(QKeySequence.Quit)
        quit_a.setMenuRole(QAction.QuitRole)
        quit_a.triggered.connect(self.close)
        file_m.addAction(quit_a)

        edit_m = mb.addMenu("&Edit")
        for text, std, meth in (("&Copy", QKeySequence.Copy, "copy"), ("Select &All", QKeySequence.SelectAll, "selectAll")):
            a = QAction(text, self)
            a.setShortcut(std)
            a.triggered.connect(lambda _=False, m=meth: self._route_edit(m))   # every shortcut has a handler
            edit_m.addAction(a)

        view_m = mb.addMenu("&View")
        self.page_actions: list[QAction] = []
        for i, (title, _) in enumerate(PAGES):
            a = QAction(title, self)
            a.setCheckable(True)
            a.setShortcut(f"Ctrl+{i + 1}")
            a.triggered.connect(lambda _=False, n=i: self._switch_page(n))
            view_m.addAction(a)
            self.page_actions.append(a)
        view_m.addSeparator()
        theme_m = view_m.addMenu("&Appearance")
        grp = QActionGroup(self)
        for text, mode in (("&System", "system"), ("&Light", "light"), ("&Dark", "dark")):
            a = QAction(text, self)
            a.setCheckable(True)
            a.setChecked(mode == Theme.mode)
            a.triggered.connect(lambda _=False, m=mode: self.apply_theme(m))
            grp.addAction(a)
            theme_m.addAction(a)

        help_m = mb.addMenu("&Help")
        about = QAction("&About Zion OTA", self)
        about.setMenuRole(QAction.AboutRole)
        about.triggered.connect(self._about)
        help_m.addAction(about)

    def _route_edit(self, method: str) -> None:
        w = QApplication.focusWidget()
        m = getattr(w, method, None)
        if callable(m):
            m()

    def _about(self) -> None:
        QMessageBox.about(self, "About Zion OTA", f"Zion OTA Desktop {__version__}\n\nFlash signed OTA packages "
                          "to Zion devices over an SSH tunnel.")

    def apply_theme(self, mode: str | None = None) -> None:
        Theme.apply(QApplication.instance(), mode)
        t = Theme.t
        for b, (_, name) in zip(self.nav, PAGES):
            b.setIcon(icons.icon_states(name, t["icon"], t["accent"]))
        for w in (self.layout_page.diagram, self.flash_page.diagram, self.flash_page.timeline):
            w.update()

    def log_message(self, msg: str) -> None:
        self.log_page.add(msg)

    def _on_state(self, state: str) -> None:
        names = {"connected": "Connected", "connecting": "Connecting…", "reconnecting": "Reconnecting…",
                 "disconnected": "Not connected"}
        text = names.get(state, state)
        d = self.session.device
        if state in ("connected", "reconnecting") and d:
            text += f" — {d.name}"
        self.status_label.setText(text)
        if state == "disconnected":
            self.conn_label.setText("Not connected")

    def closeEvent(self, e):
        asyncio.ensure_future(self.session.disconnect())
        super().closeEvent(e)
