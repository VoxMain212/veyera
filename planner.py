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
                    Path(__file__).with_name("security.py"),
                    *([pref.ROOT / "custom.yar"] if pref.get("yara") else []),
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

    stack = [iter(roots)]
    usb_dev = os.stat(roots[0]).st_dev if mode == "usb" else None
    protected = [
        *([] if mode == "vault" else [str(pref.ROOT)]),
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
    try:
        while stack:
            try:
                item = next(stack[-1])
                path = item.path if isinstance(item, os.DirEntry) else item
            except (StopIteration, OSError) as exc:
                stack.pop()
                if isinstance(exc, OSError):
                    inaccessible(exc.filename or "Каталог")
                continue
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
                    stack.append(os.scandir(path))
                elif stat.S_ISREG(s.st_mode):
                    if not os.access(path, os.R_OK):
                        inaccessible(path)
                    else:
                        yield path, s.st_size
            except OSError:
                inaccessible(path)
    finally:
        for iterator in stack[1:]:
            iterator.close()


class Plan:
    def __init__(self, row):
        self.row = row
        self.list = pref.ROOT / "scan.files"
        self.db = None
        self.gen = None
        self.current = None
        self.last = 0
        self.start = 0
        self.checkpoint = None
        self.weight = self.processed = self.paused_time = 0
        self.pause_start = None
        row.update(
            phase="Подготовка",
            total=0,
            cached=0,
            resumed=0,
            omitted=0,
            done=0,
            bytes_total=0,
            bytes_done=0,
            percent=0,
            eta=-1,
        )

    def pause(self, active):
        if active and self.pause_start is None:
            self.pause_start = time.monotonic()
        elif not active and self.pause_start is not None:
            self.paused_time += time.monotonic() - self.pause_start
            self.pause_start = None

    def enable_resume(self, key):
        db = self.checkpoint = sqlite3.connect(pref.ROOT / "resume.sqlite")
        db.execute(
            "CREATE TABLE IF NOT EXISTS completed(path TEXT PRIMARY KEY,identity TEXT)"
        )
        db.execute("CREATE TABLE IF NOT EXISTS session(id TEXT, generation TEXT)")
        self.resume_gen = generation()
        if not self.resume_gen or db.execute("SELECT * FROM session").fetchone() != (
            key,
            self.resume_gen,
        ):
            db.execute("DELETE FROM completed")
            db.execute("DELETE FROM session")
            db.execute("INSERT INTO session VALUES(?,?)", (key, self.resume_gen))
            db.commit()
        self.flushed = time.monotonic()

    @staticmethod
    def cost(size):
        # Include per-file overhead and cap size at the scanner's file limit.
        return 65536 + min(size, 512 * 1024**2)

    def prepare(self, publish, stop):
        r = self.row
        smart = pref.get("smart") and (
            r["mode"] in ("quick", "downloads")
            or (pref.get("extended") and r["mode"] in ("full", "usb", "custom"))
        )
        self.gen = generation() if smart else None
        if self.gen:
            self.db = sqlite3.connect(pref.ROOT / "clean.sqlite", timeout=3)
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS clean(path TEXT PRIMARY KEY,identity TEXT)"
            )
            self.db.execute("CREATE TABLE IF NOT EXISTS version(value TEXT)")
            if self.db.execute("SELECT value FROM version").fetchone() != (self.gen,):
                self.db.execute("DELETE FROM clean")
                self.db.execute("DELETE FROM version")
                self.db.execute("INSERT INTO version VALUES(?)", (self.gen,))
                self.db.commit()
        ignore = [] if r["mode"] == "vault" else pref.get("exclude")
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
                if self.checkpoint and self.resume_gen:
                    previous = self.checkpoint.execute(
                        "SELECT identity FROM completed WHERE path=?", (path,)
                    ).fetchone()
                    if previous:
                        try:
                            if previous[0] == fingerprint(path):
                                r["resumed"] += 1
                                continue
                        except OSError:
                            pass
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
                self.weight += self.cost(size)
                stream.write(path + "\n")
                r["total"] += 1
                r["bytes_total"] += size
        r["phase"] = "Проверка"
        self.start = time.monotonic()
        publish()

    def observe(self, line):
        # ClamAV reports empty files without a preceding Scanning line.
        if line.startswith("/") and line.endswith(": Empty file"):
            path = line.removesuffix(": Empty file")
            try:
                if os.lstat(path).st_size == 0:
                    self.current = (path, fingerprint(path), 0)
                    self.row["empty"] = self.row.get("empty", 0) + 1
            except OSError:
                return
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
        self.processed += self.cost(size)
        elapsed = time.monotonic() - self.start - self.paused_time
        if r["done"] >= 3 and elapsed >= 3:
            r["eta"] = round(
                elapsed * max(0, self.weight - self.processed) / self.processed
            )
        if (
            (self.db or self.checkpoint)
            and line == p + ": OK"
            and size <= 512 * 1024**2
        ):
            try:
                if fingerprint(p) == before:
                    if self.db:
                        self.db.execute(
                            "INSERT OR REPLACE INTO clean VALUES (?,?)", (p, before)
                        )
                    if self.checkpoint and self.resume_gen:
                        self.checkpoint.execute(
                            "INSERT OR REPLACE INTO completed VALUES (?,?)", (p, before)
                        )
                        if time.monotonic() - self.flushed >= 2 or r["done"] % 256 == 0:
                            self.checkpoint.commit()
                            self.flushed = time.monotonic()
            except OSError:
                pass

    def close(self, success):
        if self.checkpoint:
            try:
                self.checkpoint.commit()
            finally:
                self.checkpoint.close()
        self.list.unlink(missing_ok=True)
        if self.db:
            try:
                if success and self.gen == generation():
                    self.db.commit()
                else:
                    self.db.rollback()
            finally:
                self.db.close()
