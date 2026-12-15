#!/usr/bin/env python3
"""transcript: odczyt + dopisywanie transkryptu wypowiedzi usera (work/transcript/).

`add` zapisuje DOSŁOWNYE słowa usera jako `T-YYYYMMDD-NNN`; nie fabrykuje zgody ani treści;
`approve` czyta `T-...` i jest jedynym pisarzem pól zatwierdzenia ZADANIA.
"""
from __future__ import annotations

import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402

TOOL = "transcript"


def fail(msg: str) -> int:
    print(f"{TOOL}: {msg}", file=sys.stderr)
    return 1


def main(argv: list[str]) -> int:
    args = argv[1:]
    if args == ["last"]:
        last = c.transcript_last()
        if last is None:
            return fail("brak wypowiedzi T-... w work/transcript/")
        print(last)
        return 0
    if args in ([], ["list"]):
        for ref in sorted(c.transcript_refs()):
            print(ref)
        return 0
    if args and args[0] == "add":
        # `add [--ref T-YYYYMMDD-NNN] <wypowiedź usera dosłownie>`; NIE wymyślamy treści ani zgody.
        rest = args[1:]
        ref = ""
        if len(rest) >= 2 and rest[0] == "--ref":
            ref = rest[1]
            rest = rest[2:]
        elif rest and rest[0].startswith("--ref="):
            ref = rest[0].split("=", 1)[1]
            rest = rest[1:]
        if rest and rest[0] in ("--file", "-f"):
            if len(rest) < 2:
                return fail("brak pliku po --file")
            text = Path(rest[1]).read_text(encoding="utf-8-sig")
        elif rest == ["@-"] or rest == ["-"]:
            text = sys.stdin.read()
        else:
            text = " ".join(rest)
        text = text.strip("\n").rstrip() + "\n"
        if not text.strip():
            return fail("pusta wypowiedź; nie dopisuję")
        directory = c.ROOT / "work" / "transcript"
        directory.mkdir(parents=True, exist_ok=True)
        if ref:
            if not c.APPROVAL_RE.match(ref):
                return fail(f"ref '{ref}' nie wygląda na T-YYYYMMDD-NNN")
            if ref in c.transcript_refs():
                return fail(f"{ref} już istnieje w work/transcript/")
        else:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
            existing = {m.group(1) for p in directory.glob("*.md") for m in c.TRANSCRIPT_RE.finditer(c.read_text(p))}
            n = 1
            while True:
                ref = f"T-{stamp}-{n:03d}"
                if ref not in existing:
                    break
                n += 1
        path = directory / f"{ref}.md"
        if path.exists():
            return fail(f"plik {path.name} już istnieje")
        body = f"## {ref}\n\n{text}"
        path.write_text(body, encoding="utf-8")
        print(ref)
        return 0
    return fail("usage: tools/transcript last | tools/transcript list | tools/transcript add [--ref T-...] <wypowiedz-doslownie> | add --file <plik> | add -")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
