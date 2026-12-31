"""Non-privileged scan worker. No GUI dependencies."""

import datetime as dt
import fcntl
import json
import os
import re
import signal
import sqlite3
import stat
import subprocess as sp
import sys
import threading
import time
import uuid
from pathlib import Path

import appimage
import planner
import power
import preferences as pref
import security

HOME = Path.home()
ROOT = HOME / ".local/state/veyra"
VAULT = ROOT / "vault"
REPORTS = ROOT / "reports"
CURRENT = ROOT / "current.json"
LEGACY = HOME / ".local/state/clamview"
TITLES = {
    "usb": "Проверка USB",
    "retry": "Повторная проверка",
    "downloads": "Фоновая проверка",
    "appimage": "Проверка AppImage",
    "vault": "Перепроверка карантина",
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
    if mode == "usb":
        import events

        if not paths or len(paths) != 1 or paths[0] not in events.mounted().values():
            raise ValueError("USB-накопитель отключён")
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
    if mode == "vault":
        if len(paths) != 1:
            raise ValueError("Выберите запись карантина")
        return [str(vault_item(paths[0])[0])]
    if mode == "appimage":
        if len(paths) != 1:
            raise ValueError("Выберите один AppImage")
        appimage.check(Path(paths[0]))
    if mode in ("custom", "retry", "appimage"):
        for path in paths:
            p = Path(path)
            if p.is_symlink():
                raise ValueError("Выберите исходный файл вместо символической ссылки")
            if not (p.is_file() or p.is_dir()):
                raise ValueError("Файл или папка недоступны")
            if p.resolve().is_relative_to(ROOT) or p.resolve().parts[1:2] in [
                (x,) for x in ("proc", "sys", "dev", "run", ".snapshots")
            ]:
                raise ValueError("Этот путь исключён из проверки")
    if not paths or not all(Path(p).is_absolute() and Path(p).exists() for p in paths):
        raise ValueError("Выберите существующий файл или папку")
    return paths


def private_tmp_dirs(folder=Path("/tmp")):
    """Only skip private service directories this user cannot enter."""
    try:
        return sorted(
            str(p)
            for p in folder.iterdir()
            if re.fullmatch(
                "systemd-private-[a-f0-9]{32}-[A-Za-z0-9_.@:-]+-[a-zA-Z0-9]+", p.name
            )
            and not p.is_symlink()
            and p.is_dir()
            and not os.access(p, os.R_OK | os.X_OK)
        )[:128]
    except OSError:
        return []


def arguments(paths, mode="full", excluded=()):
    return [
        "/usr/bin/clamscan",
        *(
            [
                "--database=/var/lib/clamav",
                "--database=" + str(pref.ROOT / "custom.yar"),
            ]
            if pref.get("yara")
            else []
        ),
        "--recursive",
        "--verbose",
        "--alert-exceeds-max=yes",
        "--max-filesize=1024M" if mode == "retry" else "--max-filesize=512M",
        "--max-recursion=30" if mode == "retry" else "--max-recursion=17",
        "--max-scansize=3584M" if mode == "retry" else "--max-scansize=1536M",
        "--max-files=30000" if mode == "retry" else "--max-files=10000",
        "--max-scantime=1800000" if mode == "retry" else "--max-scantime=900000",
        "--stdout",
        "--follow-dir-symlinks=0",
        "--follow-file-symlinks=0",
        (
            "--exclude-dir=^/(proc|sys|dev|run|[.]snapshots)(/|$)"
            if mode == "custom" or mode == "retry"
            else "--exclude-dir=^/(proc|sys|dev|run|mnt|media|[.]snapshots)(/|$)"
        ),
        "--exclude-dir=^" + re.escape(str(ROOT)) + "(/|$)",
        *["--exclude-dir=^" + re.escape(item) + "(/|$)" for item in excluded],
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
    if (
        not p.is_absolute()
        or p.resolve() != p
        or p.is_relative_to(VAULT)
        or identity(p) != hit.get("identity")
    ):
        raise ValueError("Файл изменился или недоступен")
    key = uuid.uuid4().hex
    dest = VAULT / key
    meta = dest.with_suffix(".json")
    # Keep the verified inode open through the move. Never chmod a replacement.
    with os.fdopen(
        os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as handle:
        st = os.fstat(handle.fileno())
        if not os.path.samestat(st, p.lstat()) or identity(p) != hit["identity"]:
            raise ValueError("Файл изменился")
        info = dict(
            hit,
            isolated=dt.datetime.now().strftime("%d.%m.%Y %H:%M"),
            mode=stat.S_IMODE(st.st_mode) & 0o777,
            key=key,
        )
        write(meta, info)
        try:
            p.rename(dest)
        except OSError:
            meta.unlink()
            raise
        if (
            not os.path.samestat(st, dest.lstat())
            or identity(dest)[:4] != hit["identity"][:4]
        ):
            raise ValueError("Файл изменился во время изоляции")
        os.fchmod(handle.fileno(), 0o600)
        info["stored"] = identity(dest)
        write(meta, info)


def vault_item(key):
    if not re.fullmatch("[a-f0-9]{32}", key):
        raise ValueError("Неверный идентификатор")
    src = VAULT / key
    meta = src.with_suffix(".json")
    info = read(meta)
    current = identity(src)
    if (
        meta.is_symlink()
        or not isinstance(info, dict)
        or info.get("key") != key
        or not isinstance(info.get("identity"), list)
        or current[:4] != info["identity"][:4]
        or ("stored" in info and current != info["stored"])
        or type(info.get("mode")) is not int
        or not 0 <= info["mode"] <= 0o777
        or not isinstance(info.get("path"), str)
    ):
        raise ValueError("Содержимое карантина изменилось")
    return src, meta, info


def purge(key):
    src, meta, _ = vault_item(key)
    src.unlink()
    meta.unlink()


def restore(key):
    src, meta, info = vault_item(key)
    dest = Path(info["path"])
    if not dest.is_absolute() or dest.resolve() != dest or dest.is_relative_to(VAULT):
        raise ValueError("Путь изменён")
    with os.fdopen(
        os.open(src, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as handle:
        st = os.fstat(handle.fileno())
        if not os.path.samestat(st, src.lstat()) or vault_item(key)[2] != info:
            raise ValueError("Содержимое карантина изменилось")
        os.link(src, dest, follow_symlinks=False)
        try:
            os.fchmod(handle.fileno(), info["mode"])
            src.unlink()
        except OSError:
            if os.path.samestat(st, dest.lstat()):
                dest.unlink()
            os.fchmod(handle.fileno(), 0o600)
            info["stored"] = identity(src)
            write(meta, info)
            raise
    meta.unlink()


def update(row, line):
    if line.startswith("Scanning /"):
        row["file"] = line.removeprefix("Scanning ")
        return
    if line.endswith(" FOUND"):
        path, _, sig = line[:-6].rpartition(": ")
        if sig.startswith("Heuristics.Limits.Exceeded"):
            limits = row.setdefault("limits", {})
            limits[sig] = limits.get(sig, 0) + 1
            row["last_limit"] = path
            retry = row.setdefault("retry", [])
            if len(retry) < 30 and path not in retry:
                retry.append(path)
            row["errors"] += 1
            if len(row["warnings"]) < 30:
                reason = {
                    "MaxFiles": "число вложенных файлов",
                    "EmailHeaderBytes": "размер заголовков письма",
                    "EmailHeaders": "число заголовков письма",
                    "EmailLineFoldCnt": "переносы строк письма",
                    "EmailMIMEArguments": "параметры MIME",
                    "EmailMIMEPartsPerMessage": "число частей MIME",
                    "MaxFileSize": "размер файла",
                    "MaxScanSize": "объём распакованных данных",
                    "MaxRecursion": "глубина архива",
                    "MaxScanTime": "время анализа",
                }.get(sig.split(".")[-1], sig)
                row["warnings"].append(f"Проверен частично ({reason}): {path}")
            return
        hit = {"path": path, "signature": sig}
        try:
            hit["identity"] = identity(Path(path))
        except (ValueError, OSError):
            pass
        row["hits"].append(hit)
    elif line.endswith(" OK"):
        row["count"] += 1
    elif line.startswith("Scanned files:") and line[14:].strip().isdigit():
        row["count"] = int(line[14:])
    elif line.endswith(
        (": Can't open directory.", ": Can't access file", ": Can't access file.")
    ):
        row["skipped"] = row.get("skipped", 0) + 1
        if len(row.setdefault("unavailable", [])) < 30:
            row["unavailable"].append(line.rsplit(": ", 1)[0])
    elif line.startswith("Total errors:") and line.split(":")[-1].strip().isdigit():
        row["engine_errors"] = int(line.split(":")[-1])
        row["errors"] = max(row["errors"], row["engine_errors"] - row.get("skipped", 0))
    elif line.endswith(": Virus(es) detected ERROR") and (
        line.removesuffix(": Virus(es) detected ERROR") == row.get("last_limit")
        or any(line == h["path"] + ": Virus(es) detected ERROR" for h in row["hits"])
    ):
        return
    elif line.endswith(" ERROR") or line.startswith(
        ("ERROR:", "WARNING:", "LibClamAV Warning:", "LibClamAV Error:")
    ):
        row["errors"] += 1
        if len(row["warnings"]) < 30:
            row["warnings"].append(line[:500])


def verdict(row, rc, stopped=False):
    if stopped:
        return "Остановлено"
    if row["hits"]:
        return "Обнаружения"
    if (
        rc not in (0, 1, 2)
        or rc == 1
        and not row.get("last_limit")
        and not row.get("retry")
        or rc == 2
        and not (row["errors"] or row.get("skipped"))
    ):
        return "Ошибка сканера"
    if row["errors"] or row.get("skipped"):
        return "Проверено частично" if row["count"] else "Не удалось проверить"
    if not row["count"] and (row.get("cached") or row.get("resumed")):
        return "Без изменений"
    if not row["count"] and row.get("omitted"):
        return "Исключено из проверки"
    if not row["count"]:
        return "Нет файлов для проверки"
    return "Угроз не найдено"


def display_report(data):
    # Older builds recorded the scan-limit notice and its companion error separately.
    warnings = data.get("warnings", [])
    if "retry" not in data:
        retry = [
            w.split(": ", 1)[1]
            for w in warnings
            if w.startswith("Проверен частично (") and ": /" in w
        ]
        if retry:
            return dict(data, retry=retry)
    prefix = "Превышен лимит ClamAV: "
    if (
        data.get("status") != "Ошибка"
        or data.get("hits")
        or not warnings
        or len(warnings) != data.get("errors")
        or len(warnings) % 2
    ):
        return data
    for first, second in zip(warnings[::2], warnings[1::2]):
        if (
            not first.startswith(prefix)
            or second != first[len(prefix) :] + ": Virus(es) detected ERROR"
        ):
            return data
    return dict(
        data,
        status="Проверено частично",
        warnings=warnings[::2],
        retry=[w[len(prefix) :] for w in warnings[::2]],
        errors=len(warnings) // 2,
    )


MANUAL = ("quick", "full", "custom")


def pending():
    data = read(ROOT / "resume.json")
    if (
        isinstance(data, dict)
        and data.get("mode") in MANUAL
        and isinstance(data.get("key"), str)
        and isinstance(data.get("paths"), list)
        and all(isinstance(p, str) for p in data["paths"])
    ):
        return data
    return {}


def clear_progress():
    (ROOT / "resume.json").unlink(missing_ok=True)
    (ROOT / "resume.sqlite").unlink(missing_ok=True)


def run(mode, paths, manual=False):
    setup()
    with (ROOT / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit(75)
        previous = signal.getsignal(signal.SIGTERM)
        try:
            if mode == "discard":
                clear_progress()
                return
            return scan_locked(mode, paths, manual)
        finally:
            signal.signal(signal.SIGTERM, previous)


def react(row, hit, observed):
    action = pref.get("reaction")
    path = hit["path"]
    if (
        action == "quarantine"
        and not hit["signature"].startswith("YARA.")
        and row["mode"] == "downloads"
        and path in row["paths"]
        and observed
        and observed[0] == path
    ):
        try:
            if planner.fingerprint(path) != observed[1]:
                raise ValueError("Файл изменился во время проверки")
            isolate(hit)
            hit["isolated"] = True
            security.record("Автоматический карантин", path, "vault", True)
            return
        except (ValueError, OSError) as exc:
            security.record("Не удалось изолировать", str(exc), "warning")
            action = "ask"
    if action == "ask":
        hit["ask"] = True
    security.record("ClamAV · " + hit["signature"], path, "hit")


def scan_locked(mode, paths, manual=False):
    saved = pending()
    continuing = mode == "resume"
    if continuing:
        if not saved:
            raise ValueError("Нет незавершённой проверки")
        mode, paths = saved["mode"], saved["paths"]
    checkpoint = continuing or (manual and mode in MANUAL and not saved)
    if legacy():
        raise RuntimeError("Идёт другая проверка")
    if mode == "downloads":
        paths = [p for p in paths if Path(p).is_file() and not Path(p).is_symlink()]
        if not paths:
            return
    if mode == "usb":
        import events

        if len(paths) != 2 or events.mounted().get(paths[1]) != paths[0]:
            raise ValueError("USB-накопитель отключён или заменён")
        paths = paths[:1]
    vault_key = paths[0] if mode == "vault" and paths else None
    paths = targets(mode, paths)
    os.nice(12)
    start = time.monotonic()
    key = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    row = dict(
        excluded=private_tmp_dirs() if mode in ("full", "quick") else [],
        started=time.time(),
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
    plan = planner.Plan(row)
    done = threading.Event()
    proc = None

    def publish():
        row["seconds"] = int(time.monotonic() - start)
        write(CURRENT, row)

    def stop(*_):
        done.set()
        if proc is not None:
            proc.send_signal(signal.SIGCONT)
            proc.terminate()

    signal.signal(signal.SIGTERM, stop)
    publish()
    rc = 0
    try:
        if mode == "appimage":
            stamp = appimage.snapshot(Path(paths[0]))
        if checkpoint:
            if not continuing:
                saved = dict(mode=mode, paths=paths, key=key)
                write(ROOT / "resume.json", saved)
            plan.enable_resume(saved["key"])
        plan.prepare(publish, done)
        if row["total"] and not done.is_set():
            cmd = arguments([], mode)[:-1]
            cmd.remove("--recursive")
            if mode in ("usb", "vault"):
                cmd = [arg for arg in cmd if not arg.startswith("--exclude-dir=")]
            cmd.append("--file-list=" + str(plan.list))
            if Path("/usr/bin/stdbuf").is_file():
                cmd = ["/usr/bin/stdbuf", "-oL", *cmd]
            proc = sp.Popen(
                cmd,
                stdout=sp.PIPE,
                stderr=sp.STDOUT,
                text=True,
                errors="replace",
                env=dict(os.environ, LC_ALL="C"),
            )
            if done.is_set():
                stop()
            threading.Thread(
                target=power.supervise, args=(proc, done, plan.pause), daemon=True
            ).start()
            # Publish the newest filename even when clamscan becomes silent
            # halfway through a burst of progress lines (large installers).
            dirty = threading.Event()
            finished = threading.Event()
            lock = threading.Lock()
            failures = []

            def refresh_progress():
                while not finished.wait(1):
                    if dirty.is_set():
                        with lock:
                            try:
                                publish()
                            except OSError as exc:
                                failures.append(exc)
                                return
                            dirty.clear()

            reporter = threading.Thread(target=refresh_progress, daemon=True)
            reporter.start()
            inspect_enabled = pref.get("analysis") and mode in (
                "custom",
                "quick",
                "appimage",
                "downloads",
                "usb",
                "retry",
            )

            try:
                with proc:
                    for line in proc.stdout:
                        line = line.rstrip("\r\n")
                        with lock:
                            observed = plan.current
                            plan.observe(line)
                            if (
                                inspect_enabled
                                and line.startswith("Scanning /")
                                and plan.current
                            ):
                                path = plan.current[0]
                                flags = security.inspect_file(Path(path))
                                if flags:
                                    note = ", ".join(flags) + " — " + path
                                    if len(row.setdefault("analysis", [])) < 30:
                                        row["analysis"].append(note)
                                        security.record(
                                            "Требует внимания",
                                            note,
                                            "analysis",
                                            len(row["analysis"]) == 1,
                                        )
                            count = len(row["hits"])
                            update(row, line)
                            if mode != "vault" and len(row["hits"]) > count:
                                react(row, row["hits"][-1], observed)
                            dirty.set()
                    rc = proc.wait()
            finally:
                finished.set()
                reporter.join()
            if failures:
                raise failures[0]
        row.pop("last_limit", None)
        row["exit_code"] = rc
        if not done.is_set() and rc == 0 and row["done"] < row["total"]:
            missing = row["total"] - row["done"]
            row["warnings"].append(f"Без результата ClamAV: {missing}")
            row["errors"] += missing
        row["status"] = verdict(row, rc, done.is_set())
        if row.get("analysis") and row["status"] == "Угроз не найдено":
            row["status"] = "Есть признаки риска"
        if row["status"] == "Ошибка сканера":
            row["warnings"].append(
                f"ClamAV завершился с кодом {rc}. Проверьте базы и лимит памяти."
            )
            row["errors"] += 1
        if not done.is_set() and rc in (0, 1, 2):
            row["percent"] = 100
    except (OSError, sqlite3.Error, ValueError) as exc:
        row["status"] = "Ошибка запуска"
        row["warnings"].append(str(exc))
        row["errors"] += 1
    finally:
        if proc and proc.poll() is None:
            proc.terminate()
        success = not done.is_set() and row["status"] == "Угроз не найдено"
        done.set()
        try:
            plan.close(success)
        except (sqlite3.Error, OSError) as exc:
            row["warnings"].append(f"Ошибка записи кэша: {exc}")
            row["errors"] += 1
    row["seconds"] = int(time.monotonic() - start)
    if mode == "appimage" and appimage.approved(row):
        try:
            if appimage.snapshot(Path(paths[0])) != stamp:
                raise ValueError("Файл или базы изменились во время проверки")
            row.update(appimage=stamp, verified=time.time())
        except (ValueError, OSError) as exc:
            row["warnings"].append(str(exc))
            row["errors"] += 1
            row["status"] = "Проверено частично"
    if mode == "vault":
        row["vault_key"] = vault_key
        try:
            src, meta, info = vault_item(vault_key)
            info.update(last_check=row["date"], result=row["status"])
            write(meta, info)
            row["original"] = info["path"]
        except (ValueError, OSError) as exc:
            row["errors"] += 1
            row["warnings"].append(str(exc))
            row["status"] = "Проверено частично"
    row.pop("file", None)
    write(REPORTS / (key + ".json"), row)
    if (
        checkpoint
        and row.get("exit_code") in (0, 1, 2)
        and row["status"] not in ("Остановлено", "Ошибка сканера", "Ошибка запуска")
    ):
        clear_progress()
    if mode != "downloads" or row["hits"] or row["errors"] or row.get("analysis"):
        security.record(
            row["title"], row["status"] + " · " + str(row["count"]) + " файлов", "scan"
        )
    CURRENT.unlink(missing_ok=True)
    if (
        mode != "downloads"
        or row["status"]
        not in ("Угроз не найдено", "Без изменений", "Исключено из проверки")
    ) and Path("/usr/bin/notify-send").exists():
        sp.run(["/usr/bin/notify-send", "Veyera", row["status"]])


if __name__ == "__main__":
    manual = sys.argv[1] == "--manual"
    args = sys.argv[2:] if manual else sys.argv[1:]
    run(args[0], args[1:], manual)
