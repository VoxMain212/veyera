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
import power
import preferences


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

    def test_resume_across_restart(self):
        import threading

        import planner

        engine.setup()
        extra = self.drive / "extra"
        extra.write_text("changed later")
        saved = dict(mode="custom", paths=[str(self.drive)], key="checkpoint")
        engine.write(engine.ROOT / "resume.json", saved)
        with patch("planner.generation", return_value="fixture"):
            plan = planner.Plan(dict(saved, excluded=[]))
            plan.enable_resume(saved["key"])
            plan.prepare(lambda: None, threading.Event())
            for path in (self.sample, extra):
                plan.observe("Scanning " + str(path))
                plan.observe(str(path) + ": OK")
            plan.close(False)
            extra.write_text("changed content")
            engine.run("usb", [str(self.drive), "42"])
            self.assertEqual(engine.pending(), saved)
            engine.run("resume", [])
            row = engine.read(sorted(self.reports.glob("*.json"))[-1])
            self.assertEqual((row["resumed"], row["done"], row["count"]), (1, 1, 1))
            self.assertFalse(engine.pending())
            self.assertFalse((engine.ROOT / "resume.sqlite").exists())

    def test_archive_limit(self):
        import zipfile

        archive = self.drive / "demo.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for n in range(8):
                z.writestr(str(n) + ".txt", "Example clean fixture " + str(n) * 120)
        original = engine.arguments

        def reduced(*args):
            cmd = original(*args)
            cmd[cmd.index("--max-files=10000")] = "--max-files=2"
            return cmd

        with patch("engine.arguments", reduced):
            engine.run("custom", [str(archive)], manual=True)
        row = engine.read(next(self.reports.glob("*.json")))
        self.assertIn("Heuristics.Limits.Exceeded.MaxFiles", row.get("limits", {}), row)
        self.assertEqual(row["hits"], [])
        engine.run("retry", row["retry"])
        retry = engine.read(sorted(self.reports.glob("*.json"))[-1])
        self.assertEqual(retry["status"], "Угроз не найдено")

    def test_manual_stop_then_resume(self):
        import planner

        second = self.drive / "second.txt"
        second.write_text("Another ordinary file to scan")
        original = planner.Plan.observe
        interrupted = False

        def stop_after_one(plan, line):
            nonlocal interrupted
            original(plan, line)
            if plan.row["done"] == 1 and not interrupted:
                interrupted = True
                signal.raise_signal(signal.SIGTERM)

        with patch("planner.generation", return_value="fixture"):
            with patch.object(planner.Plan, "observe", stop_after_one):
                engine.run("custom", [str(self.drive)], manual=True)
            self.assertEqual(engine.pending()["mode"], "custom")
            self.assertEqual(
                engine.read(next(self.reports.glob("*.json")))["status"], "Остановлено"
            )
            engine.run("resume", [])
            row = engine.read(sorted(self.reports.glob("*.json"))[-1])
            self.assertGreaterEqual(row["resumed"], 1)
            self.assertEqual(row["resumed"] + row["done"], 2)
            self.assertFalse(engine.pending())

    def test_vault_recheck_and_purge(self):
        hit = dict(
            path=str(self.sample),
            signature="Fixture",
            identity=engine.identity(self.sample),
        )
        engine.setup()
        engine.isolate(hit)
        meta = next(engine.VAULT.glob("*.json"))
        engine.run("vault", [meta.stem])
        row = engine.read(next(self.reports.glob("*.json")))
        self.assertEqual(row["done"], 1, row)
        self.assertEqual(engine.read(meta)["result"], "Угроз не найдено")
        self.assertFalse(self.sample.exists())
        self.assertTrue(meta.with_suffix("").is_file())
        engine.purge(meta.stem)
        self.assertFalse(meta.exists())
        self.assertFalse(meta.with_suffix("").exists())

    def test_appimage_gate(self):
        import appimage

        image = self.drive / "sample.AppImage"
        image.write_bytes(
            b"\x7fELF" + bytes(4) + b"AI\x02" + b"Example safe fixture " * 10
        )
        image.chmod(0o700)
        with (
            patch("planner.generation", return_value="fixture") as gen,
            patch("os.execve") as execute,
        ):
            engine.run("appimage", [str(image)])
            row = engine.read(next(self.reports.glob("*.json")))
            self.assertIn("appimage", row, row)
            appimage.launch(row["key"])
            self.assertEqual(execute.call_count, 1)
            gen.return_value = "different"
            with self.assertRaises(ValueError):
                appimage.launch(row["key"])
            gen.return_value = "fixture"
            with patch("appimage.time.time", return_value=row["verified"] + 601):
                with self.assertRaises(ValueError):
                    appimage.launch(row["key"])
            image.write_bytes(image.read_bytes() + b"changed")
            with self.assertRaises(ValueError):
                appimage.launch(row["key"])
            self.assertEqual(execute.call_count, 1)

    def test_appimage_hit(self):
        image = self.drive / "sample.AppImage"
        image.write_bytes(
            b"\x7fELF"
            + bytes(4)
            + b"AI\x02"
            + b"Veyera benign diagnostic marker"
            + b"." * 70
        )
        with patch("planner.generation", return_value="fixture"):
            engine.run("appimage", [str(image)])
        row = engine.read(next(self.reports.glob("*.json")))
        self.assertTrue(row["hits"], row)
        self.assertNotIn("appimage", row)

    def test_auto_quarantine_detection(self):
        preferences.put("reaction", "quarantine")
        self.sample.write_bytes(b"Veyera benign diagnostic marker" + b" ." * 50)
        engine.run("downloads", [str(self.sample)])
        row = engine.read(next(self.reports.glob("*.json")))
        self.assertTrue(row["hits"][0].get("isolated"), row)
        self.assertFalse(self.sample.exists())
        engine.restore(next(engine.VAULT.glob("*.json")).stem)
        self.assertTrue(self.sample.exists())

    def test_request_decision(self):
        preferences.put("reaction", "ask")
        self.sample.write_bytes(b"Veyera benign diagnostic marker" + b" ." * 50)
        engine.run("downloads", [str(self.sample)])
        row = engine.read(next(self.reports.glob("*.json")))
        self.assertTrue(row["hits"][0]["ask"])
        self.assertTrue(self.sample.exists())

    def test_risk_only(self):
        preferences.put("reaction", "quarantine")
        file = self.drive / "invoice.pdf.exe"
        file.write_bytes(b"MZ" + b" ." * 100)
        engine.run("downloads", [str(file)])
        row = engine.read(next(self.reports.glob("*.json")))
        self.assertTrue(row["analysis"])
        self.assertFalse(row["hits"])
        self.assertTrue(file.exists())

    def test_empty_files_count_toward_progress(self):
        (self.drive / "empty").touch()
        engine.run("custom", [str(self.drive)])
        row = engine.read(next(self.reports.glob("*.json")))
        self.assertEqual(
            (row["done"], row["total"], row["count"], row["empty"]), (2, 2, 1, 1)
        )
        self.assertEqual(row["errors"], 0)
