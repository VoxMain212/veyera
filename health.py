"""Local diagnostics. No network, service changes or production signatures needed."""

import os
import subprocess
import tempfile
from pathlib import Path

import planner
import preferences as pref
import security

DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def calendar(days, hour, minute):
    if (
        not days
        or not all(type(d) == int and d in range(7) for d in days)
        or not 0 <= hour < 24
        or not 0 <= minute < 60
    ):
        raise ValueError("Проверьте дни недели и время")
    return (
        ",".join(DAYS[d] for d in sorted(set(days)))
        + f" *-*-* {hour:02}:{minute:02}:00"
    )


def selftest():
    rows = []

    def check(title, ok):
        rows.append(("✓ " if ok else "⚠ ") + title)

    check("ClamAV", os.access("/usr/bin/clamscan", os.X_OK))
    check("Базы сигнатур", bool(planner.generation()))
    for name in ("veyra-events", "veyra-downloads"):
        check(
            name,
            subprocess.run(
                ["systemctl", "--user", "is-active", "--quiet", name], timeout=6
            ).returncode
            == 0,
        )
    check(
        "Папки мониторинга",
        all(os.access(p, os.R_OK | os.X_OK) for p in pref.get("folders")),
    )
    check("Хранилище", os.access(pref.ROOT, os.W_OK))
    check("Polkit", Path("/usr/bin/pkexec").exists())
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        marker = b"Veyera local diagnostics sample"
        db = base / "sample.ndb"
        db.write_text("Veyera.Demo:0:*:" + marker.hex() + "\n")
        f = base / "test.txt"
        for text, expected in [(b"plain text", 0), (marker + b" " * 100, 1)]:
            f.write_bytes(text)
            r = subprocess.run(
                ["/usr/bin/clamscan", "-d", str(db), str(f)],
                capture_output=True,
                timeout=20,
            )
            check(
                "ClamAV · " + ("тестовая сигнатура" if expected else "обычный файл"),
                r.returncode == expected
                and (not expected or b"Veyera.Demo" in r.stdout),
            )
    return rows


if __name__ == "__main__":
    try:
        results = selftest()
    except (OSError, subprocess.SubprocessError) as err:
        results = ["⚠ " + str(err)]
    security.record("Самодиагностика", "\n".join(results), "health")
