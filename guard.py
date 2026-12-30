"""Non-recursive inotify monitor for completed downloads."""

import ctypes as c
import os
import select
import struct
import subprocess as sp
import time
from pathlib import Path

import engine as e
import power

UNIT = "veyra-downloads.service"
DIRECTORY = e.HOME / "Downloads"
STATE = e.ROOT / "monitor.json"
QUEUE = e.ROOT / "pending.json"
MASK = 0x8 | 0x80 | 0x400 | 0x800  # CLOSE_WRITE, MOVED_TO, DELETE_SELF, MOVE_SELF
HEADER = struct.Struct("iIII")
LIB = c.CDLL(None, use_errno=True)


def watch(directory):
    if not directory.is_dir() or directory.resolve() != directory:
        raise ValueError("Нужна обычная папка ~/Downloads")
    fd = LIB.inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
    if fd < 0 or LIB.inotify_add_watch(fd, os.fsencode(directory), MASK) < 0:
        err = c.get_errno()
        if fd >= 0:
            os.close(fd)
        raise OSError(err, os.strerror(err))
    return fd


def events(data):
    pos = 0
    while pos < len(data):
        _, mask, _, size = HEADER.unpack_from(data, pos)
        pos += HEADER.size
        name = os.fsdecode(data[pos : pos + size].split(b"\0", 1)[0])
        pos += size
        if mask & (0x400 | 0x800 | 0x8000):
            raise RuntimeError("Папка загрузок перемещена")
        if mask & 0x4000:
            yield None
        elif name and not mask & 0x40000000:
            yield name


def candidate(path):
    try:
        return (
            path.parent == DIRECTORY
            and path.resolve() == path
            and path.is_file()
            and not path.name.lower().endswith(
                (".part", ".crdownload", ".download", ".tmp")
            )
            and "\n" not in path.name
            and "\r" not in path.name
            and os.fsdecode(os.fsencode(path.name)).isprintable()
        )
    except (OSError, RuntimeError):
        return False


def configure(enable):
    unit = e.HOME / ".config/systemd/user" / UNIT
    if not enable:
        result = e.ctl("disable", "--now", UNIT)
        if result.returncode:
            raise RuntimeError(result.stderr)
        STATE.unlink(missing_ok=True)
        QUEUE.unlink(missing_ok=True)
        return
    os.close(watch(DIRECTORY))
    program = str(Path(__file__).resolve())
    if any(ch in program for ch in '%$"\\\n'):
        raise ValueError("Проверьте путь установки")
    unit.parent.mkdir(parents=True, exist_ok=True)
    unit.write_text(f"""[Unit]
Description=Veyera download monitor
[Service]
Type=exec
Slice=veyra.slice
ExecStart=/usr/bin/python3 "{program}"
Restart=on-failure
RestartSec=15
UMask=0077
NoNewPrivileges=yes
IOSchedulingClass=idle
[Install]
WantedBy=default.target
""")
    for args in [("daemon-reload",), ("enable", "--now", UNIT)]:
        result = e.ctl(*args)
        if result.returncode:
            raise RuntimeError(result.stderr)


def monitor():
    e.setup()
    fd = watch(DIRECTORY)
    pending = set(e.read(QUEUE, []))
    active = set()
    child = None
    due = time.monotonic() + 4

    def save():
        e.write(QUEUE, sorted(pending | active))
        e.write(
            STATE, dict(pid=os.getpid(), waiting=len(pending), scanning=bool(child))
        )

    save()
    while True:
        wait = 2 if child else max(0, due - time.monotonic()) if pending else None
        if select.select([fd], [], [], wait)[0]:
            for name in events(os.read(fd, 65536)):
                if name is None:
                    pending.update(str(p) for p in DIRECTORY.iterdir() if candidate(p))
                else:
                    p = DIRECTORY / name
                    if candidate(p):
                        if not pending:
                            due = time.monotonic() + 4
                        pending.add(str(p))
            save()
        if child and child.poll() is not None:
            if child.returncode:
                pending.update(active)
                due = time.monotonic() + 30
            active.clear()
            child = None
            save()
        if not child and pending and time.monotonic() >= due:
            if power.GAME.exists():
                due = time.monotonic() + 3
                continue
            pending = {p for p in pending if candidate(Path(p))}
            if pending:
                active = set(sorted(pending)[:128])
                pending -= active
                child = sp.Popen(
                    ["/usr/bin/python3", e.__file__, "downloads", *sorted(active)]
                )
            save()


if __name__ == "__main__":
    monitor()
