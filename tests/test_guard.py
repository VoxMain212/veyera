import os
import select
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import engine
import guard
import power


class MonitorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        replacement = patch.object(guard, "DIRECTORY", self.root)
        replacement.start()
        self.addCleanup(replacement.stop)

    def test_completed_download(self):
        fd = guard.watch(self.root)
        self.addCleanup(os.close, fd)
        temp = self.root / "загрузка.part"
        temp.write_text("safe")
        dest = self.root / "файл с пробелами"
        temp.rename(dest)
        self.assertTrue(select.select([fd], [], [], 1)[0])
        names = list(guard.events(os.read(fd, 65536)))
        self.assertEqual(names, [temp.name, dest.name])
        self.assertTrue(guard.candidate(dest))

    def test_exclusions(self):
        child = self.root / "sub"
        child.mkdir()
        for path in [
            child / "file",
            self.root / "a.crdownload",
            self.root / "a.tmp",
            self.root / "a.part",
            self.root / "a\nfile",
        ]:
            path.touch()
            self.assertFalse(guard.candidate(path))
        (self.root / "link").symlink_to(child / "file")
        self.assertFalse(guard.candidate(self.root / "link"))

    def test_overflow(self):
        self.assertEqual(
            list(guard.events(guard.HEADER.pack(-1, 0x4000, 0, 0))), [None]
        )

    def test_session_switch(self):
        with patch.object(power, "GAME", self.root / "game"):
            power.game(True)
            self.assertTrue(power.GAME.exists())
            power.game(False)
            self.assertFalse(power.GAME.exists())

    def test_limits_are_not_malware(self):
        row = {"errors": 0, "hits": [], "warnings": []}
        engine.update(row, "/data: Heuristics.Limits.Exceeded.MaxFileSize FOUND")
        self.assertEqual(row["errors"], 1)
        self.assertEqual(row["hits"], [])

    def test_quotas(self):
        with (
            patch.object(power, "CONF", self.root / "quota.conf"),
            patch("power.sp.run") as cmd,
        ):
            cmd.return_value.returncode = 0
            for i, budget in enumerate((25, 60, 100)):
                power.profile(i)
                self.assertEqual(power.current(), i)
                self.assertIn(f"CPUQuota={budget}%", cmd.call_args.args[0])
            with self.assertRaises(ValueError):
                power.profile(-1)
