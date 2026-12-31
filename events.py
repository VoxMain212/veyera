"""User-session event handling. Mount discovery never walks USB contents."""

import json
import os
import re
import subprocess as sp
import time
from pathlib import Path

import power
import preferences as pref

UNIT = "veyra-events.service"
STATE = pref.ROOT / "events.json"
GM = "com.feralinteractive.GameMode"


def usb_paths(nodes, usb=False):
    for node in nodes:
        external = usb or node.get("tran") == "usb"
        if external:
            for path in node.get("mountpoints") or []:
                if (
                    path
                    and path.startswith("/")
                    and path
                    not in (
                        "/",
                        "/home",
                        "/boot",
                        "/usr",
                        "/var",
                        "/tmp",
                        "/run",
                        "/etc",
                        str(Path.home()),
                    )
                ):
                    yield path
        yield from usb_paths(node.get("children", []), external)


def mount_ids():
    result = {}
    for line in Path("/proc/self/mountinfo").read_text(errors="replace").splitlines():
        fields = line.split()
        name = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), fields[4])
        result[name] = fields[0] + ":" + fields[2]
    return result


def mounted():
    disks = json.loads(
        sp.check_output(
            ["lsblk", "-J", "-o", "NAME,TRAN,TYPE,MOUNTPOINTS"], text=True, timeout=6
        )
    )
    ids = mount_ids()
    return {ids[path]: path for path in usb_paths(disks["blockdevices"]) if path in ids}


def game_count():
    try:
        import dbus

        bus = dbus.SessionBus()
        if not bus.name_has_owner(GM):
            return 0
        service = bus.get_object(GM, "/com/feralinteractive/GameMode", introspect=False)
        return int(
            service.Get(
                GM,
                "ClientCount",
                dbus_interface="org.freedesktop.DBus.Properties",
                timeout=2,
            )
        )
    except Exception:
        return -1


def steam_active(proc=Path("/proc"), home=Path.home()):
    # Inspect only the launch prefix of the current user's Steam reaper.
    launchers = {
        str((home / part / "ubuntu12_32/reaper").resolve())
        for part in (
            ".local/share/Steam",
            ".steam/steam",
            ".var/app/com.valvesoftware.Steam/.local/share/Steam",
        )
    }
    if not any(os.path.exists(p) for p in launchers):
        return False
    for pid in proc.iterdir():
        if not pid.name.isdecimal():
            continue
        try:
            if (
                os.readlink(pid / "exe") not in launchers
                or pid.stat().st_uid != os.getuid()
            ):
                continue
            with (pid / "cmdline").open("rb") as f:
                args = f.read(512).split(b"\0")
            if (
                len(args) > 2
                and args[1] == b"SteamLaunch"
                and re.fullmatch(rb"AppId=[0-9]+", args[2])
            ):
                return True
        except OSError:
            continue
    return False


def sync_game(enabled):
    active = game_count() if enabled else 0
    if enabled and active <= 0 and steam_active():
        active = 1
    if active > 0:
        power.AUTO.touch(mode=0o600)
    elif active == 0:
        power.AUTO.unlink(missing_ok=True)
    return active


def launch(key, path):
    if mounted().get(key) != path:
        raise ValueError("Накопитель отключён или заменён")
    result = sp.run(
        [
            "systemd-run",
            "--user",
            "--collect",
            "--unit=veyra-usb",
            "--slice=veyra.slice",
            "--property=IOSchedulingClass=idle",
            "--",
            "/usr/bin/python3",
            str(Path(__file__).with_name("engine.py")),
            "usb",
            path,
            key,
        ],
        capture_output=True,
        text=True,
        timeout=8,
    )
    if result.returncode:
        raise RuntimeError(result.stderr)


def actions(before, after, old_mode, mode):
    if mode == "off" or old_mode != mode:
        return {}
    return {k: p for k, p in after.items() if before.get(k) != p}


def notify(msg):
    if Path("/usr/bin/notify-send").exists():
        sp.run(["/usr/bin/notify-send", "Veyera", msg], timeout=5)


def configure():
    unit = Path.home() / ".config/systemd/user" / UNIT
    unit.parent.mkdir(parents=True, exist_ok=True)
    path = str(Path(__file__).resolve())
    if any(ch in path for ch in '%$"\\\n'):
        raise ValueError("Проверьте путь установки")
    unit.write_text(f"""[Unit]
Description=Veyera session events
[Service]
Type=exec
ExecStart=/usr/bin/python3 "{path}"
Restart=on-failure
RestartSec=10
NoNewPrivileges=yes
UMask=0077
[Install]
WantedBy=default.target
""")
    for args in [["daemon-reload"], ["enable", UNIT], ["restart", UNIT]]:
        sp.run(["systemctl", "--user", *args], check=True, timeout=10)


def monitor():
    import engine as e
    import security

    e.setup()
    import audit

    next_update = 0
    next_startup = 0
    last_mode = None
    last_mounts = None
    devices = {}
    pending = {}
    previous = None
    while True:
        if time.monotonic() >= next_update:
            next_update = time.monotonic() + 300
            if pref.get("updates") and time.time() - pref.get("checked") >= 86400:
                sp.Popen(
                    ["/usr/bin/python3", str(Path(__file__).with_name("update.py"))]
                )
        if time.monotonic() >= next_startup:
            next_startup = time.monotonic() + 15
            if pref.get("watch_system"):
                try:
                    audit.watch()
                except OSError as err:
                    security.record("Ошибка контроля файлов", str(err))
            if pref.get("startup"):
                try:
                    security.compare_startup(Path.home())
                except OSError as err:
                    security.record("Ошибка контроля автозагрузки", str(err))
        mode = pref.get("usb")
        gm = sync_game(pref.get("game_auto"))
        mounts = mount_ids() if mode != "off" else {}
        if mode != last_mode or mounts != last_mounts:
            fresh = mounted() if mode != "off" else {}
            if mode != last_mode:
                pending = {}
            added = actions(devices, fresh, last_mode, mode)
            pending.update(added)
            pending = {k: p for k, p in pending.items() if fresh.get(k) == p}
            devices = fresh
            last_mode = mode
            last_mounts = mounts
            if added:
                security.record("Подключён USB", ", ".join(added.values()), "usb")
            if added and mode == "ask":
                notify(
                    "Подключён USB-накопитель. Откройте Veyera и выберите «Проверить» или «Пропустить»."
                )
        dismissed = e.read(pref.ROOT / "dismissed.json", [])
        pending = {k: p for k, p in pending.items() if k not in dismissed}
        if mode == "auto" and pending and not power.paused():
            if not any(
                e.ctl("is-active", "--quiet", u).returncode == 0
                for u in ["veyra-scan", "veyra-usb", "veyra-quick", "clamview-full"]
            ) and not e.read(e.ROOT / "monitor.json", {}).get("scanning"):
                k = next(iter(pending))
                try:
                    launch(k, pending[k])
                except (ValueError, RuntimeError) as err:
                    notify(str(err)[:160])
                else:
                    del pending[k]
        data = dict(
            pid=os.getpid(), usb=mode, devices=devices, pending=pending, games=gm
        )
        if data != previous:
            e.write(STATE, data)
        previous = data
        time.sleep(3)


if __name__ == "__main__":
    monitor()
