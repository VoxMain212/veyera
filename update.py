"""Opt-in version check. No code download or execution."""

import re
import time
import urllib.request
from pathlib import Path

import preferences as pref
import security

VERSION = Path(__file__).with_name("BUILD_VERSION").read_text().strip()
URL = "https://raw.githubusercontent.com/VoxMain212/veyera/main/VERSION"


def parse(value):
    m = re.fullmatch(
        r"([0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4})(?:-rc\.([1-9][0-9]{0,3}))?", value
    )
    if not m:
        raise ValueError("Invalid version")
    return (*map(int, m[1].split(".")), m[2] is None, int(m[2] or 0))


def check(manual=False):
    now = int(time.time())
    if not manual and (not pref.get("updates") or now - pref.get("checked") < 86400):
        return
    pref.put("checked", now)
    try:
        with urllib.request.urlopen(URL, timeout=8) as response:
            version = response.read(40).decode("ascii").strip()
        newer = parse(version) > parse(VERSION)
        pref.put("latest", version)
        if newer or manual:
            security.record(
                "Обновление Veyera" if newer else "Нет новых стабильных версий",
                version,
                "update",
                newer,
            )
    except (OSError, ValueError) as err:
        security.record("Ошибка проверки обновлений", str(err), "update")


if __name__ == "__main__":
    import sys

    check("--manual" in sys.argv)
