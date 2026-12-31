"""Event-driven folder monitor for completed writes and moves."""

import ctypes as c
import os
import select
import struct
import subprocess as sp
import time
from pathlib import Path

import engine as e
import power
import preferences as pref
import security

UNIT = "veyra-downloads.service"
DIRECTORY = e.HOME / "Downloads"
STATE = e.ROOT / "monitor.json"
QUEUE = e.ROOT / "pending.json"
MASK = 0x8 | 0x80 | 0x400 | 0x800  # CLOSE_WRITE, MOVED_TO, DELETE_SELF, MOVE_SELF
HEADER = struct.Struct("iIII")
LIB = c.CDLL(None, use_errno=True)


def watch(directory):
    if not directory.is_dir() or directory.resolve() != directory:
        raise ValueError("Нужна обычная папка без ссылок")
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


def candidate(path, roots=None, recursive=False):
    try:
        return (
            (
                path.parent == DIRECTORY
                if roots is None
                else any(
                    path.parent == r or (recursive and path.is_relative_to(r))
                    for r in roots
                )
            )
            and not path.is_relative_to(e.ROOT)
            and path.resolve() == path
            and path.is_file()
            and not path.name.lower().endswith(
                (".part", ".crdownload", ".download", ".tmp")
            )
            and "\n" not in path.name
            and "\r" not in path.name
            and os.fsdecode(os.fsencode(path)).isprintable()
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
    for folder in pref.get("folders"):
        os.close(watch(Path(folder)))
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


def change_folder(path, add):
    folders = set(pref.get("folders"))
    if add:
        folder = Path(path)
        if (
            not folder.is_absolute()
            or folder.resolve() != folder
            or folder == e.HOME
            or not folder.is_relative_to(e.HOME)
            or folder.is_relative_to(e.ROOT)
            or e.ROOT.is_relative_to(folder)
            or not path.isprintable()
        ):
            raise ValueError("Выберите отдельную папку в домашнем каталоге без ссылок")
        os.close(watch(folder))
        folders.add(path)
    else:
        folders.discard(path)
        if not folders:
            raise ValueError("Сначала добавьте другую папку или отключите мониторинг")
    pref.put("folders", sorted(folders))


class Watches:
    def __init__(self, roots, recursive):
        self.roots = roots
        self.recursive = recursive
        self.dirs = {}
        self.failed = set()
        self.fd = LIB.inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
        if self.fd < 0:
            raise OSError(c.get_errno(), "Не удалось запустить inotify")
        for root in roots:
            self.attach(root, None)

    def close(self):
        os.close(self.fd)

    def attach(self, root, pending):
        stack = [root]
        while stack:
            folder = stack.pop()
            try:
                if folder.resolve() != folder or folder.is_relative_to(e.ROOT):
                    self.failed.add(folder)
                    continue
                mask = MASK | 0x40 | 0x01000000 | 0x02000000  # ONLYDIR, DONT_FOLLOW
                if self.recursive:
                    mask |= 0x100 | 0x40  # CREATE, MOVED_FROM
                wd = LIB.inotify_add_watch(self.fd, os.fsencode(folder), mask)
                if wd < 0:
                    self.failed.add(folder)
                    continue
                self.dirs[wd] = folder
                if self.recursive or pending is not None:
                    with os.scandir(folder) as listing:
                        for item in listing:
                            if item.is_dir(follow_symlinks=False):
                                if self.recursive:
                                    stack.append(Path(item.path))
                            elif pending is not None and candidate(
                                Path(item.path), self.roots, self.recursive
                            ):
                                pending.add(item.path)
            except (OSError, RuntimeError):
                self.failed.add(folder)

    def drain(self, pending, burst=None):
        data = os.read(self.fd, 65536)
        pos = 0
        rebuild = False
        while pos < len(data):
            wd, mask, _, size = HEADER.unpack_from(data, pos)
            pos += HEADER.size
            name = os.fsdecode(data[pos : pos + size].split(b"\0", 1)[0])
            pos += size
            if mask & 0x4000:
                for root in self.roots:
                    self.attach(root, pending)
                rebuild = True
                continue
            if mask & (0x400 | 0x800 | 0x8000):
                rebuild = True
                continue
            if wd not in self.dirs or not name:
                continue
            path = self.dirs[wd] / name
            if (
                burst is not None
                and not mask & 0x40000000
                and mask & (0x8 | 0x80 | 0x40)
            ):
                burst.observe(path, time.monotonic())
            if mask & 0x40000000:
                if self.recursive and mask & (0x100 | 0x80):
                    self.attach(path, pending)
                elif mask & 0x40:
                    rebuild = True
            elif mask & (0x8 | 0x80) and candidate(path, self.roots, self.recursive):
                pending.add(str(path))
        return rebuild


def monitor():
    e.setup()
    pending = set(e.read(QUEUE, []))
    active = set()
    child = None
    due = time.monotonic() + 2
    watches = None
    burst = security.Burst()
    rebuild = True

    def save():
        e.write(QUEUE, sorted(pending | active))
        e.write(
            STATE,
            dict(
                pid=os.getpid(),
                waiting=len(pending),
                scanning=bool(child),
                watched=len(watches.dirs),
                failed=len(watches.failed),
            ),
        )

    while True:
        roots = [Path(f) for f in pref.get("folders")]
        recursive = pref.get("recursive")
        if rebuild or roots != watches.roots or recursive != watches.recursive:
            old = watches
            watches = Watches(roots, recursive)
            if old:
                if select.select([old.fd], [], [], 0)[0]:
                    old.drain(pending)
                old.close()
            rebuild = False
            retry = time.monotonic() + 30
            save()
        wait = 2 if child or not pending else min(2, max(0, due - time.monotonic()))
        if select.select([watches.fd], [], [], wait)[0]:
            if not pending:
                due = time.monotonic() + 2
            rebuild = watches.drain(pending, burst if pref.get("burst") else None)
            save()
        if watches.failed and time.monotonic() >= retry:
            rebuild = True
        if child and child.poll() is not None:
            if child.returncode:
                pending.update(active)
                due = time.monotonic() + 30
            active.clear()
            child = None
            save()
        if not child and pending and time.monotonic() >= due:
            if power.paused():
                due = time.monotonic() + 3
                continue
            pending = {p for p in pending if candidate(Path(p), roots, recursive)}
            if pending:
                active = set(sorted(pending)[:128])
                pending -= active
                child = sp.Popen(
                    ["/usr/bin/python3", e.__file__, "downloads", *sorted(active)]
                )
            save()


if __name__ == "__main__":
    monitor()
