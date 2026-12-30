"""Integration with a harmless local signature and simulated mounted media."""

import os
import shutil
import signal
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import engine
import events
import preferences
import power


@unittest.skipUnless(shutil.which("clamscan"), "needs clamscan")
class TestWorker(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        state = home / "state"
        self.reports = state / "reports"
        self.drive = home / "Test USB"
        self.drive.mkdir()
        self.sample = self.drive / "file with spaces.txt"
        self.sample.write_text("safe fixture for the Veyera tests")
        self.db = home / "fixture.ndb"
        self.db.write_text(
            "Veyera.Diagnostic:0:*:" + b"Veyera benign diagnostic marker".hex() + "\n"
        )
        original = engine.arguments

        def local(*args):
            cmd = original(*args)
            return [cmd[0], "-d", str(self.db), *cmd[1:]]

        self.enterContext(
            patch.multiple(
                engine,
                ROOT=state,
                REPORTS=self.reports,
                VAULT=state / "vault",
                CURRENT=state / "current.json",
                arguments=local,
                legacy=lambda: False,
            )
        )
        self.enterContext(
            patch.object(events, "mounted", return_value={"42": str(self.drive)})
        )
        self.enterContext(patch.object(preferences, "ROOT", state))
        self.enterContext(patch.object(power, "paused", return_value=False))
        self.enterContext(patch.object(os, "nice"))
        self.enterContext(patch.object(engine.sp, "run"))
        self.addCleanup(signal.signal, signal.SIGTERM, signal.getsignal(signal.SIGTERM))
        self.addCleanup(os.umask, os.umask(0o077))

    def test_scan_usb_and_isolate(self):
        marker = self.drive / "проверка.txt"
        marker.write_bytes(b"Veyera benign diagnostic marker" + b" ." * 50)
        preferences.exception(str(self.sample), True)
        engine.run("usb", [str(self.drive), "42"])
        r = engine.read(next(self.reports.glob("*.json")))
        self.assertEqual(
            (r["total"], r["count"], r["done"], r["percent"], r["omitted"]),
            (1, 1, 1, 100, 1),
        )
        self.assertEqual(r["status"], "Обнаружения")
        self.assertEqual(r["hits"][0]["path"], str(marker))
        self.assertTrue(marker.exists())
        engine.isolate(r["hits"][0])
        engine.restore(next(engine.VAULT.glob("*.json")).stem)
        self.assertTrue(marker.exists())

    def test_all_excluded(self):
        preferences.exception(str(self.drive), True)
        engine.run("usb", [str(self.drive), "42"])
        r = engine.read(next(self.reports.glob("*.json")))
        self.assertEqual(r["status"], "Исключено из проверки")

    def test_gone_before_scan(self):
        with self.assertRaises(ValueError):
            engine.run("usb", [str(self.drive), "41"])
