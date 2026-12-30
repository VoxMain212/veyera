"""Non-privileged scan worker. No GUI dependencies."""

import datetime as dt
import fcntl
import json
import os
import re
import signal
import stat
import subprocess as sp
import sys
import threading
import time
import uuid
from pathlib import Path

import power

HOME = Path.home()
ROOT = HOME / ".local/state/veyra"
VAULT = ROOT / "vault"
REPORTS = ROOT / "reports"
CURRENT = ROOT / "current.json"
LEGACY = HOME / ".local/state/clamview"
TITLES = {
    "downloads": "Проверка загрузок",
    "quick": "Быстрая проверка",
    "full": "Полная проверка",
    "custom": "Выборочная проверка",
}


def setup():
    os.umask(0o077)
    for p in (ROOT, VAULT, REPORTS):
        p.mkdir(mode=0o700, parents=True, exist_ok=True)


def write(path, data):
    temp = path.with_name(uuid.uuid4().hex + ".tmp")
    with temp.open("x") as out:
        json.dump(data, out, ensure_ascii=False, indent=2)
    temp.replace(path)


def read(p, default=None):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return default


def ctl(*args):
    return sp.run(
        ["systemctl", "--user", *args], capture_output=True, text=True, timeout=10
    )


def legacy():
    return ctl("is-active", "--quiet", "clamview-full.service").returncode == 0


def targets(mode, paths):
    if mode == "full":
        return ["/"]
    if mode == "quick":
        folders = [
            "Downloads",
            "Загрузки",
            "Applications",
            "Application",
            ".local/bin",
            ".config/autostart",
            ".config/systemd/user",
            ".local/share/applications",
        ]
        return [str(HOME / p) for p in folders if (HOME / p).is_dir()] + ["/tmp"]
    if not paths or not all(Path(p).is_absolute() and Path(p).exists() for p in paths):
        raise ValueError("Выберите существующий файл или папку")
    return paths


def arguments(paths):
    return [
        "/usr/bin/clamscan",
        "--recursive",
        "--alert-exceeds-max=yes",
        "--stdout",
        "--follow-dir-symlinks=0",
        "--follow-file-symlinks=0",
        "--exclude-dir=^/(proc|sys|dev|run|mnt|media|[.]snapshots)(/|$)",
        "--exclude-dir=^" + re.escape(str(ROOT)) + "(/|$)",
        "--",
        *paths,
    ]


def identity(path):
    s = path.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1:
        raise ValueError("Нужен обычный файл без ссылок")
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns]


def isolate(hit):
    p = Path(hit["path"])
    if not p.is_absolute() or p.resolve() != p or identity(p) != hit.get("identity"):
        raise ValueError("Файл изменился или недоступен")
    key = uuid.uuid4().hex
    dest = VAULT / key
    meta = dest.with_suffix(".json")
    info = dict(hit, mode=stat.S_IMODE(p.stat().st_mode) & 0o777, key=key)
    write(meta, info)
    try:
        p.rename(dest)
    except OSError:
        meta.unlink()
        raise
    with dest.open("rb") as handle:
        if os.fstat(handle.fileno()).st_ino != hit["identity"][1]:
            raise ValueError("Файл изменился")
        os.fchmod(handle.fileno(), 0o600)


def restore(key):
    if not re.fullmatch("[a-f0-9]{32}", key):
        raise ValueError("Неверный идентификатор")
    src = VAULT / key
    meta = src.with_suffix(".json")
    info = read(meta)
    dest = Path(info["path"])
    if dest.resolve() != dest:
        raise ValueError("Путь изменён")
    if identity(src)[:4] != info["identity"][:4]:
        raise ValueError("Содержимое карантина изменилось")
    with src.open("rb") as handle:
        os.link(src, dest, follow_symlinks=False)
        os.fchmod(handle.fileno(), info["mode"])
        src.unlink()
    meta.unlink()


def update(row, line):
    if line.endswith(" FOUND"):
        path, _, sig = line[:-6].rpartition(": ")
        if sig.startswith("Heuristics.Limits.Exceeded"):
            row["errors"] += 1
            if len(row["warnings"]) < 30:
                row["warnings"].append("Превышен лимит ClamAV: " + path)
            return
        hit = dict(path=path, signature=sig)
        try:
            hit["identity"] = identity(Path(path))
        except (ValueError, OSError):
            pass
        row["hits"].append(hit)
    elif line.endswith(" OK"):
        row["count"] += 1
    elif line.startswith("Scanned files:") and line[14:].strip().isdigit():
        row["count"] = int(line[14:])
    elif "ERROR" in line or "WARNING:" in line or "Permission denied" in line:
        row["errors"] += 1
        if len(row["warnings"]) < 30:
            row["warnings"].append(line[:500])


def run(mode, paths):
    setup()
    lock = (ROOT / "lock").open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(75)
    if legacy():
        raise RuntimeError("Идёт другая проверка")
    if mode == "downloads":
        paths = [p for p in paths if Path(p).is_file() and not Path(p).is_symlink()]
        if not paths:
            return
    paths = targets(mode, paths)
    os.nice(12)
    start = time.monotonic()
    key = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    row = dict(
        key=key,
        date=dt.datetime.now().strftime("%d.%m.%Y  %H:%M"),
        mode=mode,
        title=TITLES[mode],
        paths=paths,
        hits=[],
        errors=0,
        warnings=[],
        count=0,
        status="Идёт проверка",
        seconds=0,
    )
    write(CURRENT, row)
    stopped = False
    done = threading.Event()

    def stop(*_):
        nonlocal stopped
        stopped = True
        done.set()
        proc.send_signal(signal.SIGCONT)
        proc.terminate()

    try:
        while power.GAME.exists():
            time.sleep(1)
        proc = sp.Popen(
            arguments(paths),
            stdout=sp.PIPE,
            stderr=sp.STDOUT,
            text=True,
            errors="replace",
            env=dict(os.environ, LC_ALL="C"),
        )
        signal.signal(signal.SIGTERM, stop)
        threading.Thread(target=power.supervise, args=(proc, done), daemon=True).start()
        last = start
        with proc:
            for line in proc.stdout:
                update(row, line.rstrip())
                now = time.monotonic()
                if now - last >= 2:
                    last = now
                    row["seconds"] = int(now - start)
                    write(CURRENT, row)
            rc = proc.wait()
        row["status"] = (
            "Остановлено"
            if stopped
            else "Ошибка"
            if rc not in (0, 1)
            else "Обнаружения"
            if row["hits"] or (rc and not row["errors"])
            else "Есть пропуски"
            if row["errors"] or not row["count"]
            else "Угроз не найдено"
        )
    except OSError as e:
        row["status"] = "Ошибка запуска"
        row["warnings"].append(str(e))
    done.set()
    row["seconds"] = int(time.monotonic() - start)
    write(REPORTS / (key + ".json"), row)
    CURRENT.unlink(missing_ok=True)
    if (mode != "downloads" or row["status"] != "Угроз не найдено") and Path(
        "/usr/bin/notify-send"
    ).exists():
        sp.run(["/usr/bin/notify-send", "Veyra", row["status"]])


if __name__ == "__main__":
    run(sys.argv[1], sys.argv[2:])
