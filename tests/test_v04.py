"""Offline v0.4 fixtures. No mounted disks, production databases or services changed."""

import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import engine
import events
import planner
import power
import preferences as pref


class V04(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "state"
        self.root.mkdir()
        for mod, field, value in [
            (pref, "ROOT", self.root),
            (power, "GAME", self.base / "manual"),
            (power, "AUTO", self.base / "auto"),
            (power, "RAM_CONF", self.root / "ram.conf"),
        ]:
            self.enterContext(patch.object(mod, field, value))
        self.files = self.base / "sample"
        self.files.mkdir()
        self.target = self.files / "report 1.txt"
        self.target.write_text("sample")
        self.gen = self.enterContext(
            patch("planner.generation", return_value="database-one")
        )

    def plan(self, mode="quick"):
        row = {"mode": mode, "paths": [str(self.files)], "excluded": []}
        p = planner.Plan(row)
        p.prepare(lambda: None, threading.Event())
        return p

    def clean(self, success=True):
        p = self.plan()
        p.observe("Scanning " + str(self.target))
        p.observe(str(self.target) + ": OK")
        p.close(success)

    def test_smart_and_database(self):
        self.clean()
        p = self.plan()
        self.assertEqual((p.row["total"], p.row["cached"]), (0, 1))
        p.close(True)
        self.gen.return_value = "database-two"
        p = self.plan()
        self.assertEqual(p.row["total"], 1)
        p.close(False)

    def test_change_and_manual(self):
        self.clean()
        p = self.plan("custom")
        self.assertEqual(p.row["total"], 1)
        p.close(True)
        self.target.write_text("edited")
        p = self.plan()
        self.assertEqual(p.row["cached"], 0)
        p.close(True)

    def test_interrupted_scan_not_cached(self):
        self.clean(False)
        p = self.plan()
        self.assertEqual(p.row["cached"], 0)
        p.close(False)

    def test_changed_during_analysis(self):
        p = self.plan()
        p.observe("Scanning " + str(self.target))
        self.target.write_text("newer")
        p.observe(str(self.target) + ": OK")
        p.close(True)
        p = self.plan()
        self.assertEqual(p.row["cached"], 0)
        p.close(False)

    def test_exclusion_boundary(self):
        sub = self.files / "foo"
        sub.mkdir()
        (sub / "hidden").touch()
        other = self.files / "foobar"
        other.mkdir()
        (other / "visible").touch()
        pref.exception(str(sub), True)
        pref.exception(str(self.target), True)
        p = self.plan()
        self.assertEqual(p.list.read_text().splitlines(), [str(other / "visible")])
        self.assertEqual(p.row["omitted"], 2)
        p.close(True)
        pref.exception(str(self.target), False)
        p = self.plan()
        self.assertEqual(p.row["total"], 2)
        p.close(True)

    def test_progress(self):
        for i in range(3):
            (self.files / str(i)).write_text("data")
        p = self.plan()
        p.start -= 5
        for path in p.list.read_text().splitlines()[:3]:
            p.observe("Scanning " + path)
            p.observe(path + ": OK")
        self.assertEqual(p.row["percent"], 75)
        self.assertGreater(p.row["eta"], 0)
        p.close(False)

    def test_usb_topology(self):
        fresh = [
            dict(
                tran="usb",
                children=[dict(mountpoints=["/run/media/john/USB drive", None])],
            ),
            dict(tran="nvme", mountpoints=["/", "/home"]),
        ]
        self.assertEqual(list(events.usb_paths(fresh)), ["/run/media/john/USB drive"])

    def test_usb_modes(self):
        device = {"1:8:1": "/media/USB"}
        self.assertEqual(pref.get("usb"), "ask")
        for mode in ["off", "auto", "ask"]:
            pref.put("usb", mode)
            self.assertEqual(pref.get("usb"), mode)
            self.assertEqual(
                events.actions({}, device, mode, mode), {} if mode == "off" else device
            )
            self.assertFalse(events.actions(device, device, mode, mode))
            self.assertFalse(events.actions(device, {}, mode, mode))
        self.assertFalse(events.actions({}, device, "ask", "auto"))
        with self.assertRaises(ValueError):
            pref.put("usb", "invalid")

    def test_usb_replaced(self):
        with (
            patch.object(events, "mounted", return_value={"new": "/media/USB"}),
            patch.object(subprocess, "run") as command,
        ):
            with self.assertRaises(ValueError):
                events.launch("old", "/media/USB")
            command.assert_not_called()
            command.return_value.returncode = 0
            events.launch("new", "/media/USB")
            self.assertEqual(
                command.call_args.args[0][-3:], ["usb", "/media/USB", "new"]
            )

    def test_gamemode_independence(self):
        with (
            patch.object(events, "game_count", side_effect=[2, 0]),
            patch.object(events, "steam_active", return_value=False),
        ):
            events.sync_game(True)
            self.assertTrue(power.paused())
            power.game(True)
            events.sync_game(True)
            self.assertFalse(power.automatic())
            self.assertTrue(power.paused())
            power.game(False)
            self.assertFalse(power.paused())

    def test_memory(self):
        with patch.object(subprocess, "run") as command:
            command.return_value.returncode = 0
            for value in [3, 4, 6, 0]:
                power.memory(value)
                self.assertEqual(power.ram(), value)
                self.assertIn(
                    "MemoryMax=" + ("infinity" if not value else str(value) + "G"),
                    command.call_args.args[0],
                )
            with self.assertRaises(ValueError):
                power.memory(1)

    def test_device_monitor_decisions(self):
        for mode in ("ask", "off", "auto"):
            pref.put("usb", mode)
            device = {"4:8:2": "/run/media/test/USB"}
            with (
                patch.object(engine, "setup"),
                patch.object(engine, "ROOT", self.root),
                patch.object(events, "STATE", self.root / "events.json"),
                patch.object(events, "sync_game", return_value=0),
                patch.object(events, "mount_ids", side_effect=[{}, device, device]),
                patch.object(events, "mounted", side_effect=[{}, device]),
                patch.object(events, "launch") as launch,
                patch.object(events, "notify") as notify,
                patch.object(engine, "ctl") as ctl,
                patch.object(
                    events.time, "sleep", side_effect=[None, None, StopIteration]
                ),
            ):
                ctl.return_value.returncode = 3
                with self.assertRaises(StopIteration):
                    events.monitor()
                self.assertEqual(launch.call_count, int(mode == "auto"))
                self.assertEqual(notify.call_count, int(mode == "ask"))
                self.assertEqual(
                    engine.read(events.STATE)["pending"],
                    device if mode == "ask" else {},
                )

    def test_steam_game(self):
        launcher = self.base / ".local/share/Steam/ubuntu12_32/reaper"
        launcher.parent.mkdir(parents=True)
        launcher.touch()
        pid = self.base / "proc/123"
        pid.mkdir(parents=True)
        (pid / "exe").symlink_to(launcher)
        (pid / "cmdline").write_bytes(b"reaper\0SteamLaunch\0AppId=123\0")
        self.assertTrue(events.steam_active(pid.parent, self.base))
        (pid / "cmdline").write_bytes(b"reaper\0unrelated\0")
        self.assertFalse(events.steam_active(pid.parent, self.base))

    def test_checkpoint_invalidated(self):
        def start():
            p = planner.Plan(dict(mode="custom", paths=[str(self.files)], excluded=[]))
            p.enable_resume("id")
            p.prepare(lambda: None, threading.Event())
            return p

        for outcome in (" ERROR", " Test FOUND", " OK"):
            p = start()
            self.assertEqual(p.row["total"], 1)
            p.observe("Scanning " + str(self.target))
            p.observe(str(self.target) + ":" + outcome)
            p.close(False)
        self.gen.return_value = "updated"
        p = start()
        self.assertEqual(p.row["total"], 1)
        p.close(True)

    def test_eta_excludes_pause_and_weights_large_file(self):
        for i in range(2):
            (self.files / str(i)).write_text("data")
        big = self.files / "large"
        big.write_bytes(b"a" * 1024**2)
        p = self.plan("full")
        p.start = 10
        with patch("planner.time.monotonic", side_effect=[11, 71, 72, 73, 74]):
            p.pause(True)
            p.pause(False)
            for path in p.list.read_text().splitlines():
                if path != str(big):
                    p.observe("Scanning " + path)
                    p.observe(path + ": OK")
        self.assertAlmostEqual(p.row["eta"], 23, delta=1)
        p.close(False)

    def test_extended_cache(self):
        self.clean()
        pref.put("extended", True)
        for mode in ("full", "usb", "custom"):
            p = self.plan(mode)
            self.assertEqual(p.row["cached"], 1)
            p.close(True)
        for mode in ("appimage", "retry", "vault"):
            p = self.plan(mode)
            self.assertEqual(p.row["cached"], 0)
            p.close(True)
