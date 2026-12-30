"""Per-user scan budget and session-only pause."""

import os
import signal
import subprocess as sp
from pathlib import Path

SLICE = "veyra.slice"
QUOTAS = (25, 60, 100)
GAME = (
    Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "veyra-game"
)
CONF = Path.home() / ".config/systemd/user/veyra.slice.d/50-veyra.conf"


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


def supervise(proc, done):
    paused = False
    while not done.is_set() and proc.poll() is None:
        desired = GAME.exists()
        if desired != paused:
            proc.send_signal(signal.SIGSTOP if desired else signal.SIGCONT)
            paused = desired
        done.wait(0.6)


if __name__ == "__main__":
    import sys

    game(sys.argv[1] == "on")
