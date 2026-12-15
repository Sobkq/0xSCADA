#!/usr/bin/env python3
"""new-id: atomowo przydziela kolejny numer dla task|stream|session|adr."""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import NoReturn

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402

KINDS = ("task", "stream", "session", "adr")
COUNTERS = c.ROOT / "work" / "state" / "counters.json"
LOCK = c.ROOT / ".tools" / "id.lock"


def fail(msg: str) -> NoReturn:
    print(f"new-id: {msg}", file=sys.stderr)
    raise SystemExit(1)


def acquire_lock(timeout: float = 5.0) -> None:
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    while True:
        try:
            fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return
        except FileExistsError:
            if time.monotonic() >= deadline:
                fail(f"nie mogę zdobyć blokady {LOCK} (usuń plik, jeśli proces nie żyje)")
            time.sleep(0.1)


def release_lock() -> None:
    try:
        LOCK.unlink()
    except FileNotFoundError:
        pass


def read_counters() -> dict[str, int]:
    if not COUNTERS.exists():
        return {}
    try:
        data = json.loads(COUNTERS.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        fail(f"{COUNTERS} nie jest poprawnym JSON: {exc}")
    if not isinstance(data, dict):
        fail(f"{COUNTERS} musi być obiektem JSON")
    return {k: int(v) for k, v in data.items() if k in KINDS}


def write_counters(data: dict[str, int]) -> None:
    COUNTERS.parent.mkdir(parents=True, exist_ok=True)
    tmp = COUNTERS.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, COUNTERS)


def max_existing(kind: str) -> int:
    """Licznik może być nieaktualny; ID nie może kolidować z istniejącym plikiem."""
    if kind != "task":
        return 0
    best = 0
    for path in (c.ROOT / "work" / "tasks").glob("*.md"):
        match = re.match(r"(\d{4})-", path.name)
        if match:
            best = max(best, int(match.group(1)))
    return best


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in KINDS:
        print("Użycie: tools/new-id <task|stream|session|adr>", file=sys.stderr)
        return 1
    kind = argv[1]
    acquire_lock()
    try:
        counters = read_counters()
        counters[kind] = max(counters.get(kind, 0), max_existing(kind)) + 1
        write_counters(counters)
        print(f"{counters[kind]:04d}")
    finally:
        release_lock()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
