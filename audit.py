"""Read-only local checks and change notifications."""

import hashlib
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

import preferences as pref
import security

FILES = (
    "passwd",
    "group",
    "hosts",
    "fstab",
    "ld.so.preload",
    "sudoers",
    "ssh/sshd_config",
    "resolv.conf",
    "crontab",
)


def snapshot(base=Path("/etc")):
    result = {}
    for name in FILES:
        path = base / name
        try:
            st = path.lstat()
            if stat.S_ISLNK(st.st_mode):
                value = os.readlink(path)
            elif stat.S_ISREG(st.st_mode) and st.st_size <= 4194304:
                value = hashlib.sha256(path.read_bytes()).hexdigest()
            else:
                value = "metadata"
            result[name] = [st.st_mode, st.st_uid, st.st_gid, st.st_mtime_ns, value]
        except FileNotFoundError:
            result[name] = None
        except OSError:
            result[name] = "unavailable"
    return result


def watch(base=Path("/etc")):
    previous = pref.get("system_snapshot")
    current = snapshot(base)
    if current == previous:
        return
    if previous:
        changes = [
            str(base / key) for key in current if current[key] != previous.get(key)
        ]
        if changes:
            security.record(
                "Изменения системных файлов", "\n".join(changes), "system", True
            )
    pref.put("system_snapshot", current)


def processes(base=Path("/proc")):
    findings = []
    for pid in base.iterdir():
        if not pid.name.isdecimal():
            continue
        try:
            if pid.stat().st_uid != os.getuid():
                continue
            path = os.readlink(pid / "exe")
            if path.endswith(" (deleted)") or path.startswith(
                ("/tmp/", "/var/tmp/", "/dev/shm/")
            ):
                findings.append(f"PID {pid.name} · {path}")
        except OSError:
            continue
    return findings


def system():
    lines = []
    for key, value in snapshot().items():
        if value == "unavailable":
            lines.append("Нет доступа · /etc/" + key)
        elif value and value[0] & stat.S_IWOTH and not stat.S_ISLNK(value[0]):
            lines.append("Запись для всех · /etc/" + key)
    for folder in os.get_exec_path():
        try:
            if not os.path.isabs(folder) or Path(folder).stat().st_mode & stat.S_IWOTH:
                lines.append("Проверьте PATH · " + folder)
        except OSError:
            pass
    for folder in (Path.home() / ".ssh", Path.home() / ".config/autostart"):
        if folder.is_dir() and folder.stat().st_mode & 0o022:
            lines.append("Групповая или общая запись · " + str(folder))
    return lines


def package_command(kind):
    for tool, verify, updates in (
        ("pacman", ["-Qkk"], ["-Qu"]),
        ("dpkg", ["--verify"], ["list", "--upgradable"]),
        (
            "rpm",
            ["-Va", "--noscripts"],
            ["--cacheonly", "updateinfo", "list", "--security"],
        ),
    ):
        if Path("/usr/bin", tool).exists():
            exe = (
                tool
                if kind == "packages"
                else {"dpkg": "apt", "rpm": "dnf"}.get(tool, tool)
            )
            return ["/usr/bin/" + exe, *(verify if kind == "packages" else updates)]
    raise ValueError("Нет поддерживаемого менеджера пакетов")


def packages(kind):
    cmd = package_command(kind)
    with tempfile.TemporaryFile() as f:
        proc = subprocess.run(
            cmd,
            stdout=f,
            stderr=subprocess.STDOUT,
            timeout=600,
            env=dict(os.environ, LC_ALL="C"),
        )
        f.seek(0)
        lines = []
        for raw in f:
            text = raw.decode(errors="replace").strip()
            if not text or text.endswith(", 0 altered files") or text == "Listing...":
                continue
            if len(lines) >= 60:
                lines.append("…")
                break
            lines.append(text[:240])
    return [" ".join(cmd) + f" · exit {proc.returncode}", *lines]


def run(kind):
    titles = {
        "system": "Аудит настроек",
        "processes": "Процессы для проверки",
        "packages": "Целостность пакетов",
        "updates": "Доступные исправления",
    }
    try:
        if kind == "processes":
            lines = processes()
        elif kind == "system":
            lines = system()
        elif kind in ("packages", "updates"):
            lines = packages(kind)
        else:
            raise ValueError("Неизвестная проверка")
        security.record(
            titles[kind],
            "\n".join(lines[:64]) or "Нет замечаний по доступным данным",
            "audit",
        )
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        security.record("Ошибка аудита", str(err), "audit")
        return 1
    return 0


def import_rule(source):
    if (
        source.is_symlink()
        or not source.is_file()
        or source.suffix.lower() not in (".yar", ".yara")
        or source.stat().st_size > 1048576
    ):
        raise ValueError("Выберите правило YARA до 1 МиБ")
    data = source.read_bytes()
    if b"include" in data or b"import " in data:
        raise ValueError("Используйте автономное правило без импортов")
    pref.ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=pref.ROOT) as folder:
        rule = Path(folder) / "check.yar"
        rule.write_bytes(data)
        sample = Path(folder) / "sample"
        sample.write_text("Veyera rule validation sample")
        r = subprocess.run(
            ["/usr/bin/clamscan", "-d", str(rule), str(sample)],
            timeout=12,
            capture_output=True,
            env=dict(os.environ, LC_ALL="C"),
        )
        if (
            r.returncode not in (0, 1)
            or b"WARNING" in r.stderr.upper()
            or b"ERROR" in r.stderr.upper()
        ):
            raise ValueError("ClamAV отклонил правило YARA")
        rule.replace(pref.ROOT / "custom.yar")
    pref.put("yara", True)


if __name__ == "__main__":
    os.nice(10)
    if sys.argv[1] == "rule":
        try:
            import_rule(Path(sys.argv[2]))
            security.record("YARA", "Правило установлено", "audit")
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            security.record("Ошибка YARA", str(exc), "audit")
            sys.exit(1)
    else:
        sys.exit(run(sys.argv[1]))
