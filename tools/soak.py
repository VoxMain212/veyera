"""Repeat a harmless file-event workload in an isolated profile."""

import select
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import guard
import security


def run(seconds):
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp).resolve()
        roots = [base / "a", base / "b"]
        for folder in roots:
            folder.mkdir()
        (roots[1] / "nested").mkdir()
        watcher = guard.Watches(roots, True)
        start = time.monotonic()
        cycles = 0
        fd_count = lambda: len(list(Path("/proc/self/fd").iterdir()))
        fds = fd_count()
        try:
            while time.monotonic() - start < seconds:
                expected = set()
                for i in range(32):
                    dest = (
                        roots[0] if i % 2 else roots[1] / "nested"
                    ) / f"document {i}.txt"
                    temp = dest.with_suffix(".part")
                    temp.write_text(f"Document {cycles} / {i}")
                    temp.replace(dest)
                    expected.add(str(dest))
                seen = set()
                while select.select([watcher.fd], [], [], 0.05)[0]:
                    watcher.drain(seen)
                if expected != seen or any(
                    security.inspect_file(Path(f)) for f in seen
                ):
                    raise RuntimeError("Unexpected event or warning")
                if fd_count() != fds:
                    raise RuntimeError("Descriptor count changed")
                cycles += 1
                time.sleep(0.45)
        finally:
            watcher.close()
        print(
            f"{cycles} cycles, {cycles * 32} writes, {fds} descriptors, {time.monotonic() - start:.1f} seconds"
        )


if __name__ == "__main__":
    run(int(sys.argv[1]) if len(sys.argv) > 1 else 180)
