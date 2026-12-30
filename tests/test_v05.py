import select
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import access
import appimage
import engine
import guard
import preferences as pref


class V05(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.a = self.home / "a"
        self.b = self.home / "b"
        self.a.mkdir()
        self.b.mkdir()
        self.enterContext(patch.object(engine, "HOME", self.home))
        self.enterContext(patch.object(pref, "ROOT", self.home / "state"))
        self.enterContext(patch.object(engine, "ROOT", pref.ROOT))
        pref.put("folders", [str(self.a)])

    def test_folder_changes(self):
        guard.change_folder(str(self.b), True)
        self.assertEqual(pref.get("folders"), [str(self.a), str(self.b)])
        guard.change_folder(str(self.a), False)
        self.assertEqual(pref.get("folders"), [str(self.b)])
        link = self.home / "link"
        link.symlink_to(self.a)
        for folder in (link, self.home, self.home.parent, pref.ROOT):
            with self.assertRaises(ValueError):
                guard.change_folder(str(folder), True)
        with self.assertRaises(ValueError):
            guard.change_folder(str(self.b), False)

    def test_multiple_folders(self):
        sub = self.b / "nested"
        sub.mkdir()
        (self.a / "link").symlink_to(self.home)
        w = guard.Watches([self.a, self.b], True)
        self.addCleanup(w.close)
        self.assertEqual(len(w.dirs), 3)
        dest = self.a / "save.txt"
        dest.write_text("first")
        (self.a / "demo.part").write_text("temp")
        (sub / "sample").write_text("text")
        pending = set()
        self.assertTrue(select.select([w.fd], [], [], 1)[0])
        w.drain(pending)
        self.assertEqual(pending, {str(dest), str(sub / "sample")})
        pending.clear()
        incoming = self.home / "folder"
        incoming.mkdir()
        (incoming / "item").write_text("moved")
        incoming.rename(self.b / "folder")
        w.drain(pending)
        self.assertIn(str(self.b / "folder/item"), pending)
        (self.b / "folder/next").write_text("new")
        w.drain(pending)
        self.assertIn(str(self.b / "folder/next"), pending)

    def test_nonrecursive(self):
        w = guard.Watches([self.a, self.b], False)
        self.addCleanup(w.close)
        (self.a / "sub").mkdir()
        (self.a / "sub/ignored").write_text("hello")
        (self.b / "item").write_text("test")
        pending = set()
        w.drain(pending)
        self.assertEqual(pending, {str(self.b / "item")})

    def test_admin_config(self):
        with (
            patch.object(Path, "home", return_value=Path("/home/user")),
            patch.object(Path, "is_dir", return_value=True),
            patch("access.binary", side_effect=lambda n: "/usr/bin/" + n),
        ):
            commands = access.commands(["/home/user/a", "/home/user/b"])
            self.assertEqual(commands.count("OnAccessIncludePath "), 2)
            self.assertIn("OnAccessPrevention yes", commands)
            self.assertIn("--fdpass", commands)
            self.assertNotIn("--remove", commands)
            for bad in (
                "/",
                "/home/user",
                "/home/user/../b",
                "/home/user/a\nFake",
                "/home/user/$var",
                "/home/other/a",
            ):
                with self.assertRaises(ValueError):
                    access.commands([bad])

    def test_incomplete_gate(self):
        row = dict(
            paths=["x"],
            count=1,
            total=1,
            done=1,
            exit_code=0,
            status="Угроз не найдено",
            mode="appimage",
        )
        self.assertTrue(appimage.approved(row))
        for key in (
            "errors",
            "hits",
            "warnings",
            "skipped",
            "limits",
            "omitted",
            "exit_code",
        ):
            self.assertFalse(appimage.approved(dict(row, **{key: 1})))
        with self.assertRaises(ValueError):
            appimage.launch("../bad")
        with self.assertRaises(ValueError):
            engine.purge("../bad")

    def test_invalid_image(self):
        f = self.a / "broken.AppImage"
        f.write_text("plain text data")
        with self.assertRaises(ValueError):
            engine.targets("appimage", [str(f)])
