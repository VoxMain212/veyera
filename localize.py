"""Translate UI-facing values while leaving report keys and filesystem paths intact."""

import json
from pathlib import Path

CATALOG = json.loads(Path(__file__).with_name("en.json").read_text())


def text(value):
    return CATALOG.get(value, value)


def state(data):
    out = dict(data, catalog=CATALOG)
    for k in ("resume", "db", "version"):
        if k in out:
            out[k] = text(out[k])

    def item(source):
        row = source.copy()
        for k in ("title", "status", "result"):
            if k in row:
                row[k] = text(row[k])
        if "detail" in row:
            row["detail"] = "\n".join(text(s) for s in row["detail"].splitlines())
        return row

    for k in ("activity", "reports", "vault"):
        out[k] = [item(row) for row in data.get(k, [])]
    out["current"] = item(data.get("current", {}))
    return out
