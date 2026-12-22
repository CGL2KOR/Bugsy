"""System-tray icon (built into Qt, no extra package)."""
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QSystemTrayIcon

from . import avatar3d


class Tray:
    def __init__(self, app):
        self.app = app
        self.icon = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.icon = QSystemTrayIcon(QIcon(avatar3d.icon_pixmap(64)))
        self.icon.setToolTip("Bugsy")
        self.icon.activated.connect(self._activated)
        self.icon.show()

    def _activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.Context):
            self.app.show_menu(None)
        elif reason == QSystemTrayIcon.DoubleClick:
            self.app.open_settings()

    def stop(self):
        if self.icon:
            self.icon.hide()
