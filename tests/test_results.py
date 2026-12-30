"""Integration with clamscan using a tiny test-only signature and harmless text."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import engine


class TestReports(unittest.TestCase):
    def test_legacy_warning_pairs(self):
        old = {
            "status": "Ошибка",
            "errors": 2,
            "warnings": ["Превышен лимит ClamAV: /x", "/x: Virus(es) detected ERROR"],
            "hits": [],
        }
        view = engine.display_report(old)
        self.assertEqual(view["status"], "Проверено частично")
        self.assertEqual(view["errors"], 1)
        self.assertEqual(old["status"], "Ошибка")
        old["warnings"][1] = "Permission denied"
        self.assertEqual(engine.display_report(old)["status"], "Ошибка")

    def test_extended_retry(self):
        old = {"warnings": ["Проверен частично (время анализа): /tmp/sample.exe"]}
        self.assertEqual(engine.display_report(old)["retry"], ["/tmp/sample.exe"])
        normal = engine.arguments(["/tmp/sample.exe"], "custom")
        retry = engine.arguments(["/tmp/sample.exe"], "retry")
        self.assertIn("--max-scantime=900000", normal)
        self.assertIn("--max-scantime=1800000", retry)
        self.assertIn("--alert-exceeds-max=yes", retry)
        self.assertNotIn("--remove", retry)

    def test_closed_service_directories(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            private = root / ("systemd-private-" + "0" * 32 + "-test.service-X1")
            private.mkdir()
            ordinary = root / "public"
            ordinary.mkdir()
            self.assertEqual(engine.private_tmp_dirs(root), [])
            with patch("engine.os.access", return_value=False):
                self.assertEqual(engine.private_tmp_dirs(root), [str(private)])
            self.assertNotIn(str(ordinary), engine.private_tmp_dirs(root))

    def test_unavailable_is_reported_once(self):
        row = {"errors": 0, "count": 3, "hits": [], "warnings": []}
        engine.update(row, "/tmp/example: Can't open directory.")
        engine.update(row, "Total errors: 1")
        self.assertEqual(row["unavailable"], ["/tmp/example"])
        self.assertEqual(row["skipped"], 1)
        self.assertEqual(row["errors"], 0)
        self.assertEqual(engine.verdict(row, 2), "Проверено частично")

    def test_crash_and_cancel(self):
        row = {"count": 1, "errors": 0, "hits": []}
        self.assertEqual(engine.verdict(row, -9), "Ошибка сканера")
        self.assertEqual(engine.verdict(row, 2), "Ошибка сканера")
        self.assertEqual(engine.verdict(row, 0, True), "Остановлено")
        row["count"] = 0
        self.assertNotEqual(engine.verdict(row, 0), "Угроз не найдено")

    @unittest.skipUnless(shutil.which("clamscan"), "clamscan is not installed")
    def test_real_scanner(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            marker = b"Veyera diagnostic benign fixture"
            db = root / "demo.ndb"
            db.write_text("Veyera.UnitTest:0:*:" + marker.hex() + "\n")
            clean = root / "clean.txt"
            clean.write_text("Hello world")
            sample = root / "sample.txt"
            sample.write_bytes(marker + b" *" * 50)
            large = root / "large.bin"
            with large.open("wb") as out:
                out.truncate(2 * 1024 * 1024)
            for paths, expected, errors, hits in [
                ([clean], "Угроз не найдено", 0, 0),
                ([sample], "Обнаружения", 0, 1),
                ([clean, large], "Проверено частично", 1, 0),
                ([large], "Не удалось проверить", 1, 0),
                ([large, sample], "Обнаружения", 1, 1),
            ]:
                with self.subTest(paths=paths):
                    args = engine.arguments(list(map(str, paths)))
                    args[args.index("--max-filesize=512M")] = "--max-filesize=1M"
                    proc = subprocess.run(
                        [args[0], "-d", str(db), *args[1:]],
                        text=True,
                        capture_output=True,
                        timeout=10,
                    )
                    row = {"count": 0, "hits": [], "errors": 0, "warnings": []}
                    for line in proc.stdout.splitlines():
                        engine.update(row, line)
                    self.assertEqual(
                        (
                            engine.verdict(row, proc.returncode),
                            row["errors"],
                            len(row["hits"]),
                        ),
                        (expected, errors, hits),
                        proc.stdout,
                    )
