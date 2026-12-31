"""Explicit launch of a single recently scanned AppImage, without a shell."""

import hashlib
import os
import re
import stat
import subprocess
import sys
import time
from pathlib import Path

import planner


def validate(path):
    if (
        path.suffix.lower() != ".appimage"
        or not path.is_absolute()
        or path.resolve() != path
    ):
        raise ValueError("Выберите AppImage без ссылок")
    st = path.lstat()
    if (
        not stat.S_ISREG(st.st_mode)
        or st.st_nlink != 1
        or not 11 <= st.st_size <= 512 * 1024**2
    ):
        raise ValueError("Нужен обычный AppImage до 512 МиБ")
    return st


def opened(path):
    st = validate(path)
    f = os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb")
    try:
        if not os.path.samestat(st, os.fstat(f.fileno())):
            raise ValueError("Файл изменился")
        check_header(f.read(11))
        f.seek(0)
        return f
    except BaseException:
        f.close()
        raise


def check(path):
    with opened(path):
        pass


def check_header(header):
    if header[:4] != b"\x7fELF" or header[8:11] not in (b"AI\x01", b"AI\x02"):
        raise ValueError("Заголовок AppImage не найден")


def snapshot(path):
    with opened(path) as f:
        return stamp(path, f)


def stamp(path, f):
    before = planner.fingerprint(path)
    digest = hashlib.file_digest(f, "sha256").hexdigest()
    gen = planner.generation()
    if not gen or planner.fingerprint(path) != before:
        raise ValueError("Проверьте базы и неизменность файла")
    return dict(
        identity=before,
        sha256=digest,
        generation=hashlib.sha256(gen.encode()).hexdigest(),
    )


def approved(row):
    return (
        row.get("mode") == "appimage"
        and row.get("exit_code") == 0
        and row.get("status") == "Угроз не найдено"
        and not row.get("hits")
        and not any(
            row.get(k)
            for k in (
                "errors",
                "warnings",
                "analysis",
                "skipped",
                "omitted",
                "limits",
                "engine_errors",
            )
        )
        and row.get("count") == row.get("done") == row.get("total") == 1
        and len(row.get("paths", [])) == 1
    )


def launch(key):
    import engine

    if not re.fullmatch(r"\d{8}-\d{6}-\d{6}", key):
        raise ValueError("Неверный отчёт")
    row = engine.read(engine.REPORTS / (key + ".json"), {})
    if not approved(row) or not 0 <= time.time() - row.get("verified", 0) <= 600:
        raise ValueError("Сначала проверьте AppImage заново")
    path = Path(row["paths"][0])
    if not os.access(path, os.X_OK):
        raise ValueError(
            "Нет права на запуск. После изменения прав проверьте файл заново."
        )
    with opened(path) as f:
        st = os.fstat(f.fileno())
        if (
            stamp(path, f) != row.get("appimage")
            or not os.path.samestat(st, path.lstat())
            or st.st_ctime_ns != os.fstat(f.fileno()).st_ctime_ns
            or planner.fingerprint(path) != row["appimage"]["identity"]
        ):
            raise ValueError("Файл или базы изменились. Повторите проверку.")
        os.execve(f.fileno(), [str(path)], dict(os.environ))


if __name__ == "__main__":
    try:
        launch(sys.argv[1])
    except (ValueError, OSError, KeyError, TypeError) as exc:
        subprocess.run(["/usr/bin/notify-send", "Veyera", str(exc)])
        sys.exit(1)
