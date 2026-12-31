import shutil
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import audit
import engine
import preferences as pref
import security


class AuditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(pref, "ROOT", self.root / "state"))

    def test_monitor(self):
        f = self.root / "hosts"
        f.write_text("demo")
        audit.watch(self.root)
        self.assertEqual(security.journal(), [])
        f.write_text("changed")
        with patch("security.subprocess.run"):
            audit.watch(self.root)
        self.assertIn(str(f), security.journal()[0]["detail"])

    def test_process(self):
        f = self.root / "321"
        f.mkdir()
        (f / "exe").symlink_to("/tmp/demo")
        self.assertEqual(len(audit.processes(self.root)), 1)

    def test_permissions(self):
        with patch("audit.snapshot", return_value={"demo": [stat.S_IFREG | 0o666]}):
            self.assertTrue(any("demo" in text for text in audit.system()))

    def test_package_command(self):
        with patch.object(Path, "exists", return_value=True):
            self.assertEqual(
                audit.package_command("updates"), ["/usr/bin/pacman", "-Qu"]
            )
            self.assertEqual(
                audit.package_command("packages"), ["/usr/bin/pacman", "-Qkk"]
            )

    @unittest.skipUnless(shutil.which("clamscan"), "requires clamscan")
    def test_rule(self):
        f = self.root / "example.yar"
        f.write_text(
            'rule Demo { strings: $demo = "Veyera local rule fixture" condition: $demo }'
        )
        audit.import_rule(f)
        self.assertTrue(pref.get("yara"))
        self.assertIn(
            "--database=" + str(pref.ROOT / "custom.yar"), engine.arguments([])
        )
        f.write_text("include other")
        with self.assertRaises(ValueError):
            audit.import_rule(f)
        self.assertIn("rule Demo", (pref.ROOT / "custom.yar").read_text())
