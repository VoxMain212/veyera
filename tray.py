import localize

"""Desktop tray and per-session launch routing."""

import os
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon


class Instance:
    def __init__(self):
        self.socket = str(
            Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
            / "veyera-gui"
        )
        self.lock = QLockFile(self.socket + ".lock")
        self.server = QLocalServer()

    def first(self):
        if not self.lock.tryLock(0):
            client = QLocalSocket()
            client.connectToServer(self.socket)
            if client.waitForConnected(500):
                client.disconnectFromServer()
                return False
            return True
        QLocalServer.removeServer(self.socket)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.server.listen(self.socket)
        return True


class Tray(QObject):
    def __init__(self, window, backend, instance):
        super().__init__(backend)
        self.win = window
        self.api = backend
        self.instance = instance
        self.icon = QSystemTrayIcon(QApplication.windowIcon(), self)
        self.menu = QMenu()
        self.menu.addAction("Открыть Veyera", self.show)
        self.quick = self.menu.addAction(
            "Быстрая проверка", lambda: self.api.action("quick", "")
        )
        self.pause = self.menu.addAction("Игровой режим", self.toggle)
        self.menu.addAction("История", self.history)
        self.menu.addSeparator()
        self.menu.addAction("Выйти из интерфейса", lambda: QApplication.exit(0))
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self.activate)
        self.api.changed.connect(self.refresh)
        self.api.message.connect(self.notice)
        self.instance.server.newConnection.connect(self.raise_instance)
        self.refresh()
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.refresh)
        self.poll.start(10000)

    def raise_instance(self):
        while self.instance.server.hasPendingConnections():
            self.instance.server.nextPendingConnection().deleteLater()
        self.show()

    def show(self):
        self.win.showNormal()
        self.win.raise_()
        self.win.requestActivate()

    def history(self):
        self.win.setProperty("page", 2)
        self.show()

    def notice(self, msg):
        if not self.win.isVisible():
            self.icon.showMessage("Veyera", msg)

    def toggle(self):
        self.api.action("game", "off" if self.api.data.get("manual") else "on")

    def activate(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.show()

    def refresh(self):
        d = self.api.data
        enabled = d.get("tray", True) and QSystemTrayIcon.isSystemTrayAvailable()
        if not enabled and self.icon.isVisible() and not self.win.isVisible():
            self.show()
        self.icon.setVisible(enabled)
        self.win.setProperty("trayActive", enabled)
        self.quick.setEnabled(not (d.get("busy") or d.get("game")))
        tr = localize.text if d.get("language") == "en" else str
        for action, title in zip(
            self.menu.actions(),
            [
                "Открыть Veyera",
                "Быстрая проверка",
                "Игровой режим",
                "История",
                "",
                "Выйти из интерфейса",
            ],
        ):
            if title:
                action.setText(tr(title))
        self.pause.setText(
            tr(
                "Отключить ручную паузу"
                if d.get("manual")
                else "Включить игровой режим"
            )
        )
        progress = d.get("current", {}).get("percent")
        text = (
            tr("Пауза")
            if d.get("game")
            else (
                tr("Проверка ") + (str(progress) + "%" if progress is not None else "")
            )
            if d.get("busy")
            else tr("Готово")
        )
        self.icon.setToolTip("Veyera · " + text)
