"""User-local activity journal, file inspection and opt-in reputation lookup."""

import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import time
import uuid
from pathlib import Path

import preferences as pref


def record(title, detail="", kind="info", alert=False):
    folder = pref.ROOT / "activity"
    try:
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        key = f"{time.time_ns()}-{uuid.uuid4().hex}"
        tmp = folder / (key + ".tmp")
        with tmp.open("x") as f:
            json.dump(
                dict(
                    key=key,
                    date=time.strftime("%d.%m %H:%M"),
                    title=title,
                    detail=detail,
                    kind=kind,
                ),
                f,
            )
        tmp.replace(folder / (key + ".json"))
        for old in sorted(folder.glob("*.json"), reverse=True)[300:]:
            old.unlink(missing_ok=True)
        if alert and Path("/usr/bin/notify-send").exists():
            subprocess.run(
                ["/usr/bin/notify-send", "Veyera", title],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
            )
    except (OSError, subprocess.TimeoutExpired):
        pass


def journal():
    items = []
    cursor = pref.get("read_until")
    for path in sorted((pref.ROOT / "activity").glob("*.json"), reverse=True)[:300]:
        try:
            row = json.loads(path.read_text())
            row["unread"] = row["key"] > cursor
            items.append(row)
        except (ValueError, OSError, KeyError, TypeError):
            continue
    return items


class Burst:
    """Count distinct paths in a rolling time window. Never modify user files."""

    def __init__(self):
        self.recent = {}
        self.cooldown = 0

    def observe(self, path, now):
        if now < self.cooldown:
            return False
        self.recent = {p: t for p, t in self.recent.items() if now - t < 10}
        self.recent[path] = now
        if len(self.recent) < 30:
            return False
        self.recent.clear()
        self.cooldown = now + 60
        record(
            "Массовое изменение файлов",
            "30 файлов за 10 секунд. Проверьте активные программы. Последний путь — "
            + str(path),
            "burst",
            True,
        )
        return True


def startup(home):
    roots = [
        home / ".config/autostart",
        home / ".config/systemd/user",
        home / ".local/share/systemd/user",
        Path("/etc/xdg/autostart"),
        Path("/etc/systemd/system"),
    ]
    result = {}
    for root in roots:
        for folder, dirs, files in os.walk(root, followlinks=False):
            for name in files + dirs:
                p = Path(folder) / name
                try:
                    st = p.lstat()
                    if stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode):
                        result[str(p)] = [
                            st.st_ino,
                            st.st_size,
                            st.st_mtime_ns,
                            st.st_ctime_ns,
                        ]
                except OSError:
                    continue
    return result


def compare_startup(home):
    previous = pref.get("startup_snapshot")
    current = startup(home)
    if previous.get("files") == current:
        return
    if "files" in previous:
        old = previous["files"]
        changes = [
            ("Добавлено" if p not in old else "Изменено", p)
            for p in current
            if old.get(p) != current[p]
        ]
        changes.extend(("Удалено", p) for p in old.keys() - current.keys())
        for i, (action, path) in enumerate(changes[:30]):
            record("Автозагрузка · " + action, path, "startup", i == 0)
        if len(changes) > 30:
            record("Другие изменения автозагрузки", str(len(changes) - 30), "startup")
    pref.put("startup_snapshot", {"files": current})


def inspect_file(p):
    # Bounded reads, no execution or archive extraction.
    suffix = p.suffix.lower()
    try:
        st = p.lstat()
        if not stat.S_ISREG(st.st_mode) or p.resolve() != p:
            return []
        fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            if not os.path.samestat(st, os.fstat(fd)):
                return []
            head = os.read(fd, 4096)
        finally:
            os.close(fd)
    except (OSError, RuntimeError):
        return []
    flags = []
    elf = head.startswith(b"\x7fELF")
    image = elf and head[8:11] in (b"AI\x01", b"AI\x02")
    script = bool(re.match(rb"^#![ \t]*/", head)) or suffix in (
        ".sh",
        ".py",
        ".bash",
        ".pl",
        ".js",
    )
    docs = {
        ".pdf",
        ".png",
        ".jpg",
        ".jpeg",
        ".doc",
        ".docx",
        ".txt",
        ".xlsx",
        ".mp3",
        ".mp4",
    }
    if suffix == ".appimage" and not image:
        flags.append("Некорректный заголовок AppImage")
    if image and suffix != ".appimage":
        flags.append("AppImage с другим расширением")
    if (
        elf or script or (head.startswith(b"MZ") and b"\0" in head[:64])
    ) and suffix in docs:
        flags.append("Исполняемый формат под видом документа")
    if Path(p.stem).suffix.lower() in docs and (
        elf or script or suffix in (".exe", ".desktop", ".appimage", ".run")
    ):
        flags.append("Двойное расширение")
    if elf and st.st_mode & (stat.S_ISUID | stat.S_ISGID):
        flags.append("ELF с особыми правами запуска")
    if script and re.search(
        rb"(?m)^[ \t]*(?:/usr/bin/)?(curl|wget)\b[^\n]{1,512}\|\s*(?:sudo\s+)?(?:ba)?sh\b",
        head,
    ):
        flags.append("Скрипт передаёт загруженные данные оболочке")
    return flags


def reputation(path):
    if not path.is_absolute() or path.resolve() != path:
        raise ValueError("Нужен обычный файл без ссылок")
    with os.fdopen(
        os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as f:
        before = os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ValueError("Нужен обычный файл")
        digest = hashlib.file_digest(f, "sha256").hexdigest()
        after = path.lstat()
        if (
            not os.path.samestat(before, after)
            or before.st_ctime_ns != after.st_ctime_ns
        ):
            raise ValueError("Файл изменился")
    return "https://www.virustotal.com/gui/file/" + digest


if __name__ == "__main__":
    try:
        print(reputation(Path(sys.argv[1])))
    except (ValueError, OSError, RuntimeError):
        sys.exit(1)
