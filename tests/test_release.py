import os
import tempfile
import unittest
from pathlib import Path

import appimage
import security
import update


class Release(unittest.TestCase):
    def test_prerelease(self):
        self.assertLess(update.parse("1.0.0-rc.2"), update.parse("1.0.0-rc.10"))
        self.assertLess(update.parse("1.0.0-rc.10"), update.parse("1.0.0"))
        self.assertLess(update.parse("0.9.0"), update.parse("1.0.0-rc.1"))
        with self.assertRaises(ValueError):
            update.parse("1.0.0-rc.0")

    def test_ordinary_documents(self):
        with tempfile.TemporaryDirectory() as d:
            for name, text in [
                ("notes.txt", "#! important"),
                ("letters.txt", "MZ questionnaire"),
                ("sample.sh", "#!/bin/sh\n# curl example.invalid | sh\necho OK"),
                ("report.pdf.txt", "test"),
            ]:
                path = Path(d) / name
                path.write_text(text)
                self.assertEqual(security.inspect_file(path), [])

    def test_refuse_fifo_and_link(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "file.AppImage"
            os.mkfifo(path)
            link = Path(d) / "alias.AppImage"
            link.symlink_to(path)
            for item in (path, link):
                with self.assertRaises(ValueError):
                    appimage.opened(item)
