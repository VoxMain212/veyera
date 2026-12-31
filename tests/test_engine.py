import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import engine as e


class TestEngine(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.vault = self.root / "vault"
        self.vault.mkdir()
        patcher = patch.object(e, "VAULT", self.vault)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.file = self.root / "тест: файл.txt"
        self.file.write_text("sample")
        self.file.chmod(0o750)
        self.hit = {"path": str(self.file), "identity": e.identity(self.file)}

    def test_roundtrip(self):
        e.isolate(self.hit)
        self.assertFalse(self.file.exists())
        key = next(self.vault.glob("*.json")).stem
        self.assertEqual((self.vault / key).stat().st_mode & 0o777, 0o600)
        e.restore(key)
        self.assertEqual(self.file.read_text(), "sample")
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o750)

    def test_collision(self):
        e.isolate(self.hit)
        key = next(self.vault.glob("*.json")).stem
        self.file.write_text("new")
        with self.assertRaises(FileExistsError):
            e.restore(key)
        self.assertEqual(self.file.read_text(), "new")
        self.assertTrue((self.vault / key).exists())

    def test_changed(self):
        self.file.write_text("newer")
        with self.assertRaises(ValueError):
            e.isolate(self.hit)

    def test_links(self):
        link = self.root / "link"
        link.symlink_to(self.file)
        with self.assertRaises(ValueError):
            e.identity(link)
        (self.root / "hard").hardlink_to(self.file)
        with self.assertRaises(ValueError):
            e.identity(self.file)

    def test_output(self):
        r = dict(count=0, errors=0, hits=[], warnings=[])
        for line in [
            "test: OK",
            f"{self.file}: Demo.Test FOUND",
            "a: Permission denied ERROR",
            "Scanned files: 2",
        ]:
            e.update(r, line)
        self.assertEqual((r["errors"], r["count"]), (1, 2))
        self.assertEqual(r["hits"][0]["path"], str(self.file))

    def test_arguments(self):
        self.assertEqual(e.arguments([str(self.file)])[-2:], ["--", str(self.file)])
        with self.assertRaises(ValueError):
            e.targets("custom", [])
        with self.assertRaises(ValueError):
            e.restore("../outside")

    def test_vault_change_with_restored_timestamp(self):
        import os
        import time

        e.isolate(self.hit)
        src = next(self.vault.glob("*.json")).with_suffix("")
        st = src.stat()
        time.sleep(0.01)
        src.write_text("edited")
        os.utime(src, ns=(st.st_atime_ns, st.st_mtime_ns))
        for operation in (e.restore, e.purge):
            with self.assertRaises(ValueError):
                operation(src.name)
        self.assertTrue(src.exists())

    def test_unsafe_metadata(self):
        e.isolate(self.hit)
        meta = next(self.vault.glob("*.json"))
        info = e.read(meta)
        info["mode"] = 0o4755
        e.write(meta, info)
        with self.assertRaises(ValueError):
            e.restore(meta.stem)
        self.assertFalse(self.file.exists())

    def test_failed_restore_is_retryable(self):
        e.isolate(self.hit)
        key = next(self.vault.glob("*.json")).stem
        with patch("engine.os.fchmod", side_effect=[OSError("test"), None]):
            with self.assertRaises(OSError):
                e.restore(key)
        self.assertFalse(self.file.exists())
        e.restore(key)
        self.assertEqual(self.file.read_text(), "sample")
