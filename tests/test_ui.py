"""Offscreen interaction tests. No system services or real files are touched."""

import os
import unittest
from pathlib import Path

os.environ["QT_QPA_PLATFORMTHEME"] = "basic"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_QUICK_BACKEND", "software")
from PySide6.QtCore import Property, QObject, QPoint, Qt, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest


class Fake(QObject):
    changed = Signal()
    message = Signal(str)

    def __init__(self):
        super().__init__()
        self.calls = []
        self.data = dict(
            busy=False,
            legacy=False,
            download=False,
            game=False,
            profile=1,
            waiting=0,
            monitor=True,
            current={},
            reports=[],
            hits=[],
            vault=[],
            valid=True,
            db="Test",
            auto=True,
            version="ClamAV",
            hour=-1,
        )

    @Property("QVariantMap", notify=changed)
    def state(self):
        return self.data

    @Slot(str, str)
    def action(self, op, arg):
        self.calls.append((op, arg))


class Interface(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        self.api = Fake()
        self.engine = QQmlApplicationEngine()
        self.engine.rootContext().setContextProperty("api", self.api)
        self.engine.load(str(Path(__file__).resolve().parents[1] / "Main.qml"))
        self.window = self.engine.rootObjects()[0]
        self.assertIsInstance(self.window, QQuickWindow)
        QTest.qWait(50)

    def tearDown(self):
        self.window.close()
        del self.window, self.engine

    def click(self, x, y):
        QTest.mouseClick(self.window, Qt.LeftButton, Qt.NoModifier, QPoint(x, y))
        QTest.qWait(45)

    def test_navigation(self):
        self.click(310, 261)
        self.assertEqual(self.window.property("page"), 1)
        self.assertFalse(self.api.calls)
        self.click(947, 665)
        self.assertEqual(self.api.calls, [("quick", "")])
        for i in [2, 3, 4, 0]:
            self.click(96, 132 + 53 * i)
            self.assertEqual(self.window.property("page"), i)

    def test_selection_and_game(self):
        self.window.selectPath("file:///tmp/test%20file")
        QTest.qWait(40)
        self.assertFalse(self.api.calls)
        self.click(941, 666)
        self.assertEqual(self.api.calls, [("custom", "file:///tmp/test%20file")])
        self.click(941, 54)
        self.assertEqual(self.api.calls[-1], ("game", "on"))

    def test_usb_setting_and_confirmation(self):
        self.api.data.update(usb="ask", pending=[{"id": "123", "path": "/media/USB"}])
        self.api.changed.emit()
        QTest.qWait(170)
        self.assertEqual(self.api.calls, [])
        self.click(959, 131)
        self.assertEqual(self.api.calls, [("usb_start", "123")])
        self.click(825, 131)
        self.assertEqual(self.api.calls[-1], ("usb_ignore", "123"))
        self.click(80, 344)
        self.assertEqual(self.window.property("page"), 4)
        for x, mode in [(340, "ask"), (535, "auto"), (650, "off")]:
            self.click(x, 165)
            self.assertEqual(self.api.calls[-1], ("usb", mode))

    def test_tray_close(self):
        self.window.setProperty("trayActive", True)
        self.window.close()
        QTest.qWait(60)
        self.assertFalse(self.window.isVisible())
        self.window.setProperty("trayActive", False)

    def test_continue(self):
        self.api.data.update(resume="Полная проверка")
        self.api.changed.emit()
        self.window.setProperty("page", 1)
        QTest.qWait(70)
        self.click(955, 130)
        self.assertEqual(self.api.calls, [("resume", "")])

    def test_select_appimage(self):
        self.window.selectPath("file:///tmp/test.AppImage")
        QTest.qWait(70)
        self.click(945, 665)
        self.assertEqual(self.api.calls, [("appimage", "file:///tmp/test.AppImage")])

    def test_vault_recheck(self):
        self.api.data.update(
            vault=[
                dict(
                    signature="Veyera.Demo",
                    key="fixture",
                    path="/tmp/file",
                    identity=[1, 2, 123],
                )
            ]
        )
        self.api.changed.emit()
        self.window.setProperty("page", 3)
        QTest.qWait(70)
        self.click(310, 387)
        self.assertEqual(self.api.calls, [("vault", "fixture")])

    def test_scan_only_appimage(self):
        self.window.selectPath("file:///tmp/test.AppImage")
        QTest.qWait(70)
        self.click(754, 665)
        self.assertEqual(self.api.calls, [("custom", "file:///tmp/test.AppImage")])

    def test_event_center(self):
        self.api.data.update(
            unread=1,
            activity=[dict(title="Test", date="Today", detail="demo", unread=True)],
        )
        self.api.changed.emit()
        self.click(77, 397)
        self.assertEqual(self.window.property("page"), 5)
        self.click(802, 51)
        self.assertIn(("read", ""), self.api.calls)

    def test_wizard(self):
        import localize

        self.api.data.update(
            welcome=True, language="en", catalog=localize.CATALOG, light=True
        )
        self.api.changed.emit()
        QTest.qWait(120)
        self.assertTrue(self.window.property("light"))
        self.assertTrue(self.window.property("english"))
        self.click(493, 483)
        self.assertIn(("welcome", ""), self.api.calls)
