#!/usr/bin/env python3
"""push-check: czy jest coś do wypchnięcia? Przypomnienie + ankieta; push zostaje decyzją usera.

Kody wyjścia: 0 = zsynchronizowane, 3 = ahead / brak upstream (decyzja push),
4 = behind/diverged (najpierw uzgodnij, nigdy force), 5 = brak remote.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402


def git(*args: str) -> tuple[int, str]:
    try:
        out = subprocess.run(
            ["git", *args], cwd=c.ROOT, capture_output=True, text=True, timeout=30
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)
    return out.returncode, (out.stdout or out.stderr).strip()


def parse_counts(text: str) -> tuple[int, int]:
    """'2<TAB>1' z rev-list --left-right --count -> (ahead=2, behind=1)."""
    parts = text.split()
    if len(parts) != 2:
        return 0, 0
    try:
        return int(parts[0]), int(parts[1])
    except ValueError:
        return 0, 0


def classify(ahead: int, behind: int) -> int:
    if behind > 0:
        return 4
    if ahead > 0:
        return 3
    return 0


def survey() -> list[str]:
    return ["push teraz", "później", "kontynuuj bez pusha"]


def main(argv: list[str]) -> int:
    as_json = "--json" in argv[1:]
    code, branch = git("rev-parse", "--abbrev-ref", "HEAD")
    branch = branch if code == 0 else "?"
    code, upstream = git("rev-parse", "--abbrev-ref", "@{u}")
    upstream = upstream if code == 0 and upstream else ""
    code, dirty = git("status", "--porcelain")
    dirty_count = len([line for line in dirty.splitlines() if line.strip()]) if code == 0 else 0
    ahead = behind = 0
    if upstream:
        code, counts = git("rev-list", "--left-right", "--count", f"HEAD...{upstream}")
        if code == 0:
            ahead, behind = parse_counts(counts)
        exit_code = classify(ahead, behind)
    else:
        code, remotes = git("remote")
        exit_code = 3 if code == 0 and remotes.strip() else 5
    data = {
        "branch": branch,
        "upstream": upstream or None,
        "ahead": ahead,
        "behind": behind,
        "dirty": dirty_count,
        "exit": exit_code,
        "survey": survey() if exit_code == 3 else [],
    }
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return exit_code
    print(
        f"push-check: branch={branch} upstream={upstream or '<brak>'} "
        f"ahead={ahead} behind={behind} dirty={dirty_count}"
    )
    if exit_code == 0:
        print("push-check: zsynchronizowane z origin.")
    elif exit_code == 3:
        print("push-check: masz niepushowane commity albo brak upstream. Push jest decyzją usera.")
        print("ANKIETA: " + " / ".join(survey()))
    elif exit_code == 4:
        print("push-check: jesteś za origin (behind/diverged). Uzgodnij z userem; nigdy force.")
    else:
        print("push-check: brak zdalnego repo (remote). Push niemożliwy.")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
