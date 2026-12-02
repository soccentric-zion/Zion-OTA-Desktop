from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout

from zion_ota_desktop.ui.theme import repolish


def label(text: str = "", role: str = "", wrap: bool = False) -> QLabel:
    l = QLabel(text)
    if role:
        l.setProperty("role", role)
    l.setWordWrap(wrap)
    l.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return l


def button(text: str, role: str = "", slot=None) -> QPushButton:
    b = QPushButton(text)
    if role:
        b.setProperty("role", role)
    if slot:
        b.clicked.connect(slot)
    b.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
    return b


class Card(QFrame):
    """White surface with a border. Scoped by objectName so it never leaks onto child labels."""

    def __init__(self, parent=None, padding: int = 16, spacing: int = 12):
        super().__init__(parent)
        self.setObjectName("card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(padding, padding, padding, padding)
        self.body.setSpacing(spacing)


class Banner(QFrame):
    """Inline message: kind is info | ok | warn | error. Hidden when empty."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("banner")
        self.setProperty("kind", "info")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(16)
        self.text = QLabel()
        self.text.setObjectName("bannerText")
        self.text.setWordWrap(True)
        self.text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.text, 1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        lay.addLayout(self.actions)
        self.hide()

    def show_message(self, text: str, kind: str = "info") -> None:
        self.setProperty("kind", kind)
        repolish(self)
        self.text.setText(text)
        self.setVisible(bool(text))

    def clear(self) -> None:
        self.show_message("", "info")
        self.set_actions([])

    def set_actions(self, buttons: list[QPushButton]) -> None:
        while self.actions.count():
            w = self.actions.takeAt(0).widget()
            if w:
                w.hide()               # deleteLater alone leaves it painted until the event loop runs
                w.setParent(None)
                w.deleteLater()
        for b in buttons:
            self.actions.addWidget(b)


class DropZone(QFrame):
    fileDropped = Signal(str)
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("dropzone")
        self.setAcceptDrops(True)
        self.setProperty("active", False)
        self.setMinimumHeight(96)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(4)
        self.title = QLabel("Drop an OTA package (.swu) here")
        self.title.setProperty("role", "metric")
        self.title.setAlignment(Qt.AlignCenter)
        self.sub = QLabel("or click to choose a file")
        self.sub.setProperty("role", "muted")
        self.sub.setAlignment(Qt.AlignCenter)
        lay.addStretch(1)
        lay.addWidget(self.title)
        lay.addWidget(self.sub)
        lay.addStretch(1)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)

    def set_file(self, name: str, detail: str) -> None:
        self.title.setText(name)
        self.title.setToolTip(name)
        self.sub.setText(detail)

    def _active(self, on: bool) -> None:
        self.setProperty("active", on)
        repolish(self)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and any(u.toLocalFile().lower().endswith(".swu") for u in e.mimeData().urls()):
            e.acceptProposedAction()
            self._active(True)

    def dragLeaveEvent(self, e):
        self._active(False)

    def dropEvent(self, e):
        self._active(False)
        for u in e.mimeData().urls():
            if u.toLocalFile().lower().endswith(".swu"):
                self.fileDropped.emit(u.toLocalFile())
                return

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(e)
