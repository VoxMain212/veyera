import tempfile
import unittest
from pathlib import Path

import engine
import health
import power


class Tests(unittest.TestCase):
    def test_calendar(self):
        self.assertEqual(health.calendar([4, 0, 2], 8, 5), "Mon,Wed,Fri *-*-* 08:05:00")
        for args in [([], 1, 1), ([7], 1, 1), ([0], 24, 1), ([0], 10, 60)]:
            with self.assertRaises(ValueError):
                health.calendar(*args)

    def test_discharge(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            f = base / "BAT0/status"
            f.parent.mkdir()
            f.write_text("Discharging\n")
            self.assertTrue(power.discharging(base))
            f.write_text("Charging")
            self.assertFalse(power.discharging(base))

    def test_cpu(self):
        self.assertTrue(power.pressure((10, 5), (110, 15)))
        self.assertFalse(power.pressure((10, 5), (110, 41)))

    def test_deep(self):
        self.assertIn("--max-filesize=1024M", engine.arguments([], "retry"))
        self.assertIn("--max-recursion=30", engine.arguments([], "retry"))
