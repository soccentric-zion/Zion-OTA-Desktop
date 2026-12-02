from __future__ import annotations

import time

from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QPlainTextEdit, QVBoxLayout, QWidget

from zion_ota_desktop.ui.widgets.basic import button, label


class LogPage(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("page")
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(16)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(label("Log", "title"))
        head.addStretch(1)
        head.addWidget(button("Copy", "", self.copy))
        head.addWidget(button("Save…", "", self.save))
        head.addWidget(button("Clear", "", lambda: self.view.clear()))
        root.addLayout(head)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setMaximumBlockCount(5000)
        self.view.setAccessibleName("Application log")
        root.addWidget(self.view, 1)

    def add(self, msg: str) -> None:
        self.view.appendPlainText(f"{time.strftime('%H:%M:%S')}  {msg}")

    def copy(self) -> None:
        self.view.selectAll()
        self.view.copy()
        c = self.view.textCursor()
        c.clearSelection()
        self.view.setTextCursor(c)

    def save(self) -> None:
        p, _ = QFileDialog.getSaveFileName(self, "Save log", "zion-ota.log")
        if p:
            with open(p, "w") as f:
                f.write(self.view.toPlainText())
