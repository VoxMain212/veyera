import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import localize
import preferences as pref
import security
import update


class Updates(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(pref, "ROOT", Path(tmp.name)))

    def test_opt_in(self):
        with (
            patch("update.VERSION", "0.9.0"),
            patch("urllib.request.urlopen") as web,
            patch("security.subprocess.run"),
        ):
            update.check()
            web.assert_not_called()
            pref.put("updates", True)
            web.return_value.__enter__.return_value.read.return_value = b"0.10.0\n"
            update.check()
            update.check()
            self.assertEqual(web.call_count, 1)
            self.assertEqual(pref.get("latest"), "0.10.0")
            self.assertEqual(security.journal()[0]["kind"], "update")

    def test_version_validation(self):
        self.assertGreater(update.parse("0.10.0"), update.parse("0.9.9"))
        with self.assertRaises(ValueError):
            update.parse("download script")

    def test_localize(self):
        state = localize.state(
            dict(reports=[dict(title="Полная проверка", paths=["/tmp/Настройки"])])
        )
        self.assertEqual(state["reports"][0]["title"], "Full scan")
        self.assertEqual(state["reports"][0]["paths"], ["/tmp/Настройки"])
