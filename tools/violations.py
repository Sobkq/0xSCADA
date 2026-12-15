#!/usr/bin/env python3
"""violations: przegląd i rozwiązywanie wpisów work/state/violations.log.

Rozwiązanie = przeniesienie wpisu do archiwum z powodem (nie kasowanie).
pre-push blokuje push, dopóki aktywny log ma wpisy; ten tool jest ścieżką wyjścia.
"""
from __future__ import annotations

import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import NoReturn

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402

ACTIVE = c.ROOT / "work" / "state" / "violations.log"
ARCHIVE = c.ROOT / "work" / "state" / "violations-archive.log"


def fail(msg: str) -> NoReturn:
    print(f"violations: {msg}", file=sys.stderr)
    raise SystemExit(1)


def active_entries() -> list[str]:
    """Wpisy mogą być wieloliniowe (hook dopisuje listę plików); początek = timestamp."""
    if not ACTIVE.exists():
        return []
    entries: list[str] = []
    current: list[str] = []
    for line in ACTIVE.read_text(encoding="utf-8").splitlines():
        if re.match(r"^\d{4}-\d{2}-\d{2}T", line):
            if current:
                entries.append("\n".join(current))
            current = [line]
        elif line.strip():
            current.append(line)
    if current:
        entries.append("\n".join(current))
    return entries


def write_active(entries: list[str]) -> None:
    ACTIVE.parent.mkdir(parents=True, exist_ok=True)
    ACTIVE.write_text("".join(entry + "\n" for entry in entries), encoding="utf-8")


def cmd_list() -> int:
    entries = active_entries()
    if not entries:
        print("violations: brak aktywnych wpisów")
        return 0
    for i, entry in enumerate(entries, 1):
        print(f"{i:2d}) {entry}")
    return 0


def resolve(indices: list[int], reason: str) -> int:
    entries = active_entries()
    if not entries:
        print("violations: brak wpisów do rozwiązania")
        return 0
    unique = sorted(set(indices))
    bad = [i for i in unique if not (1 <= i <= len(entries))]
    if bad:
        fail(f"nie ma wpisu o numerze {bad}; aktywne: 1..{len(entries)}")
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
    with ARCHIVE.open("a", encoding="utf-8") as fh:
        fh.write(f"# Rozwiązane {stamp}: {reason}\n")
        for i in unique:
            fh.write(entries[i - 1] + "\n")
    write_active([entry for i, entry in enumerate(entries, 1) if i not in set(unique)])
    print(f"violations: rozwiązano {len(unique)} wpis(ów); aktywne: {len(entries) - len(unique)}")
    return 0


def main(argv: list[str]) -> int:
    args = argv[1:]
    if not args or args[0] in ("list", "--list"):
        return cmd_list()
    if args[0] == "resolve":
        rest = args[1:]
        reason = ""
        if "--reason" in rest:
            pos = rest.index("--reason")
            reason = " ".join(rest[pos + 1:]).strip()
            rest = rest[:pos]
        if not reason:
            fail('resolve wymaga --reason "..."')
        indices: list[int] = []
        for arg in rest:
            if arg == "--all":
                indices.extend(range(1, len(active_entries()) + 1))
            elif arg.isdigit():
                indices.append(int(arg))
            else:
                fail(f"nieznany argument '{arg}'")
        if not indices:
            fail("podaj numery wpisów albo --all")
        return resolve(indices, reason)
    fail('usage: tools/violations [list] | resolve <n...|--all> --reason "..."')
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
