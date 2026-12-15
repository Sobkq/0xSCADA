#!/usr/bin/env python3
"""maintenance: kontrole utrzymania (§19.4); wynik w work/state/maintenance.md."""
from __future__ import annotations

import contextlib
import io
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402
from lint import Report, cmd_budgets, cmd_permissions  # noqa: E402

TOOL = "maintenance"
HANDOFF_LIMIT = 30
WARN_RATIO = 0.8


def counter(kind: str = "task") -> int:
    path = c.ROOT / "work" / "state" / "counters.json"
    if not path.exists():
        return len(c.tasks_by_id())
    try:
        data = json.loads(c.read_text(path))
    except json.JSONDecodeError:
        return len(c.tasks_by_id())
    try:
        return int(data.get(kind, 0))
    except (TypeError, ValueError):
        return len(c.tasks_by_id())


def handoff_lengths() -> list[int]:
    lengths: list[int] = []
    for path in sorted((c.ROOT / "work" / "handoffs").glob("*.md")):
        try:
            _, body = c.parse_frontmatter(path)
        except Exception:
            continue
        lengths.append(
            len([ln for ln in body.splitlines() if ln.strip() and not ln.startswith("## ")])
        )
    return lengths[-10:]


def violations_by_rule() -> dict[str, int]:
    path = c.ROOT / "work" / "state" / "violations.log"
    counts: dict[str, int] = {}
    if not path.exists():
        return counts
    for line in c.read_text(path).splitlines():
        parts = line.split()
        if len(parts) >= 3:
            counts[parts[2]] = counts.get(parts[2], 0) + 1
    return counts


def run_lint(func) -> list[str]:
    report = Report("maintenance")
    with contextlib.redirect_stdout(io.StringIO()):
        func(report)
    return report.errors


def main(argv: list[str]) -> int:
    if len(argv) > 1:
        print("Użycie: tools/maintenance", file=sys.stderr)
        return 1

    tasks = counter()
    errors: list[str] = []
    notes: list[str] = []

    budget_errors = run_lint(cmd_budgets)
    perm_errors = run_lint(cmd_permissions)
    errors.extend(f"budgets: {e}" for e in budget_errors)
    errors.extend(f"permissions: {e}" for e in perm_errors)

    if tasks and tasks % 5 == 0:
        notes.append(f"co 5 zadań (licznik {tasks}): budgets + martwe odwołania sprawdzone")

    lengths = handoff_lengths()
    if lengths:
        average = sum(lengths) / len(lengths)
        notes.append(f"średnia długość handoffu z {len(lengths)}: {average:.1f}/{HANDOFF_LIMIT} linii")
        if average > HANDOFF_LIMIT * WARN_RATIO:
            notes.append(
                f"OSTRZEŻENIE: średnia handoffu > {int(HANDOFF_LIMIT * WARN_RATIO)} linii"
            )

    for rule, count in sorted(violations_by_rule().items()):
        if count >= 3:
            notes.append(f"OSTRZEŻENIE: reguła {rule} złamana {count}× — przejrzyj prompt")

    if tasks and tasks % 10 == 0:
        notes.append("drift-check zalecany (co 10 zadań) — pytania do inbox po review")

    lines = [
        f"updated: {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
        f"tasks_counter: {tasks}",
        "",
        "# maintenance",
        "",
        "## Kontrole",
        *(f"- {note}" for note in notes),
        "",
        "## Naruszenia",
        *(f"- {msg}" for msg in errors),
        "",
        "## Wynik",
        f"- {'FAIL' if errors else 'OK'}",
        "",
    ]
    path = c.ROOT / "work" / "state" / "maintenance.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")

    if errors:
        for msg in errors:
            c.print_error(TOOL, msg)
        return 1
    print(f"{TOOL}: OK ({len(notes)} wpisów) -> {c.rel(path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
