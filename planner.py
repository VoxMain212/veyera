"""Build a file list on disk, keeping only verified clean results for smart scans."""

import os
import sqlite3
import stat
import time
from pathlib import Path

import power
import preferences as pref


def fingerprint(path):
    s = os.lstat(path)
    return ":".join(
        str(i) for i in (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    )


def generation(base=Path("/var/lib/clamav")):
    try:
        entries = sorted(
            p
            for p in base.iterdir()
            if p.is_file() and p.suffix not in (".dat", ".sign")
        )
        if not all(
            any(p.stem == name for p in entries)
            for name in ("main", "daily", "bytecode")
        ):
            return None
        return repr(
            [
                (p.name, fingerprint(p))
                for p in [
                    Path("/usr/bin/clamscan"),
                    Path(__file__),
                    Path(__file__).with_name("engine.py"),
                    *entries,
                ]
            ]
        )
    except OSError:
        return None


def excluded(path, items):
    return any(path == item or path.startswith(item + "/") for item in items)


def paths(roots, mode, row, ignore):
    def inaccessible(path):
        row["skipped"] = row.get("skipped", 0) + 1
        if len(row.setdefault("unavailable", [])) < 30:
            row["unavailable"].append(path)

    stack = list(roots)
    usb_dev = os.stat(stack[0]).st_dev if mode == "usb" else None
    protected = [
        str(pref.ROOT),
        "/proc",
        "/sys",
        "/dev",
        "/.snapshots",
        *row["excluded"],
    ]
    if mode != "usb":
        protected.append("/run")
    if mode == "full":
        protected += ["/mnt", "/media"]
    seen = set()
    while stack:
        path = stack.pop()
        if excluded(path, protected):
            continue
        if excluded(path, ignore):
            row["omitted"] += 1
            continue
        try:
            if not os.fsdecode(os.fsencode(path)).isprintable():
                inaccessible(path)
                continue
            s = os.lstat(path)
            if usb_dev is not None and s.st_dev != usb_dev:
                inaccessible(path)
                continue
            if stat.S_ISDIR(s.st_mode):
                ident = (s.st_dev, s.st_ino)
                if ident in seen:
                    continue
                seen.add(ident)
                with os.scandir(path) as iterator:
                    for entry in iterator:
                        stack.append(entry.path)
            elif stat.S_ISREG(s.st_mode):
                if not os.access(path, os.R_OK):
                    inaccessible(path)
                else:
                    yield path, s.st_size
        except OSError:
            inaccessible(path)


class Plan:
    def __init__(self, row):
        self.row = row
        self.list = pref.ROOT / "scan.files"
        self.db = None
        self.gen = None
        self.current = None
        self.clean = None
        self.last = 0
        self.start = 0
        self.paused = 0
        self.pause_start = None
        row.update(
            phase="Подготовка",
            total=0,
            cached=0,
            omitted=0,
            done=0,
            bytes_total=0,
            bytes_done=0,
            percent=0,
            eta=-1,
        )

    def prepare(self, publish, stop):
        r = self.row
        smart = r["mode"] in ("quick", "downloads") and pref.get("smart")
        self.gen = generation() if smart else None
        if self.gen:
            self.db = sqlite3.connect(pref.ROOT / "clean.sqlite", timeout=3)
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS clean(path TEXT PRIMARY KEY,identity TEXT)"
            )
            if self.db.execute("PRAGMA user_version").fetchone()[0] != 1:
                self.db.execute("PRAGMA user_version=1")
            self.db.execute("CREATE TABLE IF NOT EXISTS version(value TEXT)")
            if self.db.execute("SELECT value FROM version").fetchone() != (self.gen,):
                self.db.execute("DELETE FROM clean")
                self.db.execute("DELETE FROM version")
                self.db.execute("INSERT INTO version VALUES(?)", (self.gen,))
                self.db.commit()
        ignore = pref.get("exclude")
        r["exceptions"] = ignore
        with self.list.open("w") as stream:
            for path, size in paths(r["paths"], r["mode"], r, ignore):
                if stop.is_set():
                    break
                while power.paused() and not stop.wait(0.5):
                    pass
                if stop.is_set():
                    break
                if time.monotonic() - self.last > 1:
                    self.last = time.monotonic()
                    publish()
                if self.db:
                    saved = self.db.execute(
                        "SELECT identity FROM clean WHERE path=?", (path,)
                    ).fetchone()
                    if saved:
                        try:
                            if saved[0] == fingerprint(path):
                                r["cached"] += 1
                                continue
                        except OSError:
                            pass
                stream.write(path + "\n")
                r["total"] += 1
                r["bytes_total"] += size
        r["phase"] = "Проверка"
        self.start = time.monotonic()
        publish()

    def observe(self, line):
        if line.startswith("Scanning /"):
            p = line[9:]
            try:
                self.current = (
                    p,
                    fingerprint(p),
                    os.stat(p, follow_symlinks=False).st_size,
                )
            except OSError:
                self.current = None
            return
        if not self.current:
            return
        p, before, size = self.current
        if not line.startswith(p + ": ") or not line.endswith(
            (" OK", " FOUND", " ERROR", ": Empty file")
        ):
            return
        self.current = None
        r = self.row
        r["done"] += 1
        r["bytes_done"] += size
        r["percent"] = min(99, int(100 * r["done"] / max(1, r["total"])))
        elapsed = time.monotonic() - self.start
        if r["done"] >= 3 and elapsed >= 3:
            r["eta"] = round(elapsed * (r["total"] - r["done"]) / r["done"])
        if self.db and line == p + ": OK" and size <= 512 * 1024**2:
            try:
                if fingerprint(p) == before:
                    self.db.execute(
                        "INSERT OR REPLACE INTO clean VALUES (?,?)", (p, before)
                    )
            except OSError:
                pass

    def close(self, success):
        self.list.unlink(missing_ok=True)
        if self.db:
            if success and self.gen == generation():
                self.db.commit()
            else:
                self.db.rollback()
            self.db.close()
