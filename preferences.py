"""Private per-user options. One file per key avoids lost updates."""

import json
import os
import tempfile
from pathlib import Path

ROOT = Path.home() / ".local/state/veyra"
DEFAULTS = {
    "language": "ru",
    "light": False,
    "welcome": True,
    "updates": False,
    "checked": 0,
    "latest": "",
    "watch_system": False,
    "system_snapshot": {},
    "yara": False,
    "adaptive": False,
    "battery": False,
    "extended": False,
    "days": list(range(7)),
    "minute": 0,
    "burst": True,
    "startup": False,
    "startup_snapshot": {},
    "read_until": "",
    "reaction": "notify",
    "analysis": True,
    "folders": [str(Path.home() / "Downloads")],
    "recursive": False,
    "smart": True,
    "exclude": [],
    "usb": "ask",
    "game_auto": True,
    "tray": True,
}


def get(key):
    try:
        value = json.loads((ROOT / (key + ".json")).read_text())
        if type(value) is type(DEFAULTS[key]):
            return value
    except (OSError, ValueError):
        pass
    return DEFAULTS[key]


def put(key, value):
    if key not in DEFAULTS or type(value) is not type(DEFAULTS[key]):
        raise ValueError("Неверное значение")
    if key == "reaction" and value not in ("notify", "ask", "quarantine"):
        raise ValueError("Недопустимое действие")
    if key == "usb" and value not in ("ask", "auto", "off"):
        raise ValueError("Неизвестный режим USB")
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=ROOT, delete=False) as out:
        json.dump(value, out)
    os.replace(out.name, ROOT / (key + ".json"))


def exception(path, add):
    items = get("exclude")
    if add:
        p = Path(path)
        if (
            not p.is_absolute()
            or p.is_symlink()
            or not p.exists()
            or p.resolve() in (Path("/"), Path.home())
        ):
            raise ValueError("Выберите отдельный файл или папку")
        items = sorted(set(items + [str(p.resolve())]))
    else:
        items = [s for s in items if s != path]
    put("exclude", items)
