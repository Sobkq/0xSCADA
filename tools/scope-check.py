#!/usr/bin/env python3
"""scope-check: porównuje zmiany gita ze scope zadania; wykrywa nakładanie scope."""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402

TOOL = "scope-check"
DECLARED_RE = re.compile(r"`?scope\+:\s*`?([^`—\n]+)`?")
PROTECTED = (
    "AGENTS.md",
    "opencode.jsonc",
    ".opencode/",
    "ops/",
    "work/tasks/",
    "work/handoffs/",
    "work/reviews/",
)


def fail(msg: str) -> int:
    print(f"{TOOL}: {msg}", file=sys.stderr)
    return 1


def _list(value: Any) -> list[str]:
    if value is None:
        return []
    return [str(x) for x in value] if isinstance(value, list) else [str(value)]


def _task_path(arg: str) -> Path | None:
    path = c.find_task(arg)
    if path is not None:
        return path
    candidate = Path(arg)
    return candidate if candidate.exists() else None


def changed_files(task_fm: dict[str, Any], task_path: Path) -> tuple[list[str] | None, str]:
    """Pliki zmienione między base_sha a sha handoffu (albo HEAD)."""
    base = str(task_fm.get("base_sha") or "").strip()
    if not c.sha_exists(base):
        return None, f"base_sha '{base}' nie jest commitem"

    target = "HEAD"
    handoff = c.find_handoff(task_path.stem.split("-", 1)[0])
    handoff_fm: dict[str, Any] = {}
    if handoff is not None:
        try:
            handoff_fm, _ = c.parse_frontmatter(handoff)
        except Exception as exc:
            return None, f"{handoff.name}: {exc}"
        sha = str(handoff_fm.get("sha") or "").strip()
        if sha:
            if not c.sha_exists(sha):
                return None, f"sha handoffu '{sha}' nie jest commitem"
            target = sha

    result = c.git("diff", "--name-only", f"{base}..{target}")
    if result.returncode != 0:
        return None, f"git diff {base}..{target}: {result.stderr.strip()}"
    files = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    return files, target


def declared_files(task_id: str) -> list[str]:
    handoff = c.find_handoff(task_id)
    if handoff is None:
        return []
    text = c.read_text(handoff)
    found = [m.group(1).strip() for m in DECLARED_RE.finditer(text)]
    return [item for item in found if item]


def _protected(path: str) -> bool:
    if path in PROTECTED:
        return True
    return any(path.startswith(prefix) for prefix in PROTECTED if prefix.endswith("/"))


def check_changes(task_fm: dict[str, Any], task_path: Path, task_id: str) -> tuple[list[str], list[str]]:
    files, target = changed_files(task_fm, task_path)
    if files is None:
        raise RuntimeError(target)

    scope = _list(task_fm.get("scope"))
    out_of_scope = _list(task_fm.get("out_of_scope"))
    declared = declared_files(task_id)

    errors: list[str] = []
    warnings: list[str] = []
    outside: list[str] = []
    for path in files:
        if c.glob_match(path, scope):
            continue
        if c.glob_match(path, out_of_scope) or _protected(path):
            errors.append(f"{path}: poza scope (ścieżka zabroniona)")
            continue
        outside.append(path)

    if outside and len(outside) == 1 and len(declared) == 1 and declared[0] == outside[0]:
        warnings.append(f"{outside[0]}: scope+ zadeklarowany w handoffie (≤1 plik) — oceń w review")
    else:
        for path in outside:
            errors.append(f"{path}: poza scope ({target})")
        if declared and not outside:
            warnings.append(f"handoff deklaruje scope+, ale diff go nie zawiera: {', '.join(declared)}")
    return errors, warnings


def check_overlap(task_fm: dict[str, Any], task_id: str) -> list[str]:
    errors: list[str] = []
    scope = _list(task_fm.get("scope"))
    for other_id, (other_path, other_fm) in c.active_tasks().items():
        if other_id == task_id:
            continue
        if c.scopes_overlap(scope, _list(other_fm.get("scope"))):
            errors.append(
                f"scope nakłada się z aktywnym zadaniem {other_id} ({other_path.name})"
            )
    return errors


def main(argv: list[str]) -> int:
    args = argv[1:]
    overlap = "--overlap" in args
    rest = [a for a in args if not a.startswith("--")]
    if len(rest) != 1 or (len(rest) + (1 if overlap else 0)) != len(args):
        return fail("użycie: tools/scope-check <zadanie> [--overlap]")

    path = _task_path(rest[0])
    if path is None:
        return fail(f"nie ma zadania {rest[0]}")
    try:
        task_fm, _ = c.parse_frontmatter(path)
    except Exception as exc:
        return fail(f"{path.name}: {exc}")

    task_id = path.stem.split("-", 1)[0]
    errors: list[str] = []
    warnings: list[str] = []

    try:
        cut_errors, cut_warnings = check_changes(task_fm, path, task_id)
        errors.extend(cut_errors)
        warnings.extend(cut_warnings)
    except RuntimeError as exc:
        if not overlap:
            return fail(str(exc))
        warnings.append(f"pominięto diff: {exc}")

    if overlap:
        errors.extend(check_overlap(task_fm, task_id))

    for msg in warnings:
        print(f"{TOOL}: ostrzeżenie: {msg}", file=sys.stderr)
    if errors:
        for msg in errors:
            c.print_error(TOOL, f"{path.name}: {msg}")
        return 1
    print(f"{TOOL} {path.name}: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
