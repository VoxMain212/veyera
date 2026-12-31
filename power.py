"""Per-user scan budget and session-only pause."""

import os
import signal
import subprocess as sp
import time
from pathlib import Path

import preferences as pref

_next = 0
_battery = False
SLICE = "veyra.slice"
QUOTAS = (25, 60, 100)
GAME = (
    Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "veyra-game"
)
CONF = Path.home() / ".config/systemd/user/veyra.slice.d/50-veyra.conf"


AUTO = GAME.with_name("veyra-game-detected")
RAM_CONF = CONF.with_name("60-memory.conf")


def automatic():
    try:
        return time.time() - AUTO.stat().st_mtime < 18
    except OSError:
        return False


def paused():
    return GAME.exists() or automatic() or battery_pause()


def ram():
    try:
        return int(RAM_CONF.read_text().split("MemoryMax=")[1].split("G")[0])
    except (ValueError, OSError, IndexError):
        return 0


def memory(gib):
    if gib not in (0, 3, 4, 6):
        raise ValueError("Недопустимый лимит памяти")
    setting = "MemoryMax=" + (str(gib) + "G" if gib else "infinity")
    RAM_CONF.parent.mkdir(parents=True, exist_ok=True)
    for args in [("start", SLICE), ("set-property", "--runtime", SLICE, setting)]:
        result = sp.run(
            ["systemctl", "--user", *args], capture_output=True, text=True, timeout=8
        )
        if result.returncode:
            raise RuntimeError(result.stderr)
    tmp = RAM_CONF.with_suffix(".tmp")
    tmp.write_text("[Slice]\n" + setting + "\n")
    tmp.replace(RAM_CONF)


def current():
    try:
        percent = int(CONF.read_text().split("CPUQuota=")[1].split("%")[0])
        return QUOTAS.index(percent)
    except (OSError, ValueError, IndexError):
        return -1


def profile(index):
    if index not in range(len(QUOTAS)):
        raise ValueError("Неизвестный профиль")
    quota = f"CPUQuota={QUOTAS[index]}%"
    CONF.parent.mkdir(parents=True, exist_ok=True)
    for args in [("start", SLICE), ("set-property", "--runtime", SLICE, quota)]:
        result = sp.run(
            ["systemctl", "--user", *args], capture_output=True, text=True, timeout=8
        )
        if result.returncode:
            raise RuntimeError(result.stderr)
    tmp = CONF.with_suffix(".tmp")
    tmp.write_text("[Slice]\n" + quota + "\n")
    tmp.replace(CONF)


def game(active):
    if active:
        GAME.touch(mode=0o600)
    else:
        GAME.unlink(missing_ok=True)


def supervise(proc, done, on_pause=None):
    sample = load_sample()
    suspended = False
    while not done.is_set() and proc.poll() is None:
        desired = paused()
        if desired != suspended:
            proc.send_signal(signal.SIGSTOP if desired else signal.SIGCONT)
            suspended = desired
            if on_pause:
                on_pause(desired)
        if not desired and pref.get("adaptive"):
            now = load_sample()
            if pressure(sample, now):
                proc.send_signal(signal.SIGSTOP)
                try:
                    done.wait(0.45)
                finally:
                    proc.send_signal(signal.SIGCONT)
            sample = now
        done.wait(0.6)


if __name__ == "__main__":
    import sys

    game(sys.argv[1] == "on")


def discharging(base=Path("/sys/class/power_supply")):
    for status in base.glob("*/status"):
        try:
            if status.read_text().strip() == "Discharging":
                return True
        except OSError:
            pass
    return False


def battery_pause():
    global _next, _battery
    if time.monotonic() >= _next:
        _next = time.monotonic() + 3
        _battery = pref.get("battery") and discharging()
    return _battery


def load_sample():
    try:
        with open("/proc/stat") as stream:
            v = list(map(int, stream.readline().split()[1:9]))
        return sum(v), v[3] + v[4]
    except (OSError, ValueError, IndexError):
        return 0, 0


def pressure(old, new):
    total = new[0] - old[0]
    return total > 0 and (new[1] - old[1]) < total * 0.25


def resources():
    uid = os.getuid()
    group = Path(
        f"/sys/fs/cgroup/user.slice/user-{uid}.slice/user@{uid}.service/veyra.slice"
    )
    try:
        usage = int((group / "cpu.stat").read_text().split("usage_usec ")[1].split()[0])
        memory = int((group / "memory.current").read_text()) // 1048576
        return time.monotonic(), usage, memory
    except (OSError, ValueError, IndexError):
        return None
