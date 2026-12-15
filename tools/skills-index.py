#!/usr/bin/env python3
"""skills-index: generuje tabelę skilli w AGENTS.md między markerami."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402

TOOL = "skills-index"
START = "<!-- tools/skills-index:start -->"
END = "<!-- tools/skills-index:end -->"


def role_map() -> dict[str, list[str]]:
    mapping: dict[str, list[str]] = {}
    for path in sorted((c.ROOT / ".opencode" / "agents").glob("*.md")):
        try:
            fm, _ = c.parse_frontmatter(path)
        except Exception:
            continue
        for rule in fm.get("permissions") or []:
            if not isinstance(rule, dict):
                continue
            if rule.get("action") != "skill" or rule.get("effect") != "allow":
                continue
            skill = str(rule.get("resource"))
            if skill == "*":
                continue
            mapping.setdefault(skill, []).append(path.stem)
    return mapping


def table() -> list[str]:
    roles = role_map()
    lines = ["| Skill | Opis | Role |", "|---|---|---|"]
    for path in sorted((c.ROOT / ".opencode" / "skills").glob("*/SKILL.md")):
        skill = path.parent.name
        try:
            fm, _ = c.parse_frontmatter(path)
        except Exception:
            fm = {}
        description = c.normalize(str(fm.get("description") or ""))
        description = description.replace("|", "\\|")
        if len(description) > 90:
            description = description[:87] + "..."
        users = ", ".join(sorted(roles.get(skill, []))) or "—"
        lines.append(f"| `{skill}` | {description} | {users} |")
    return lines


def main(argv: list[str]) -> int:
    if len(argv) > 1:
        print("Użycie: tools/skills-index", file=sys.stderr)
        return 1
    path = c.ROOT / "docs" / "SKILLS.md"
    if not path.exists():
        print(f"{TOOL}: brak docs/SKILLS.md", file=sys.stderr)
        return 1
    text = c.read_text(path)
    start = text.find(START)
    end = text.find(END)
    if start == -1 or end == -1 or end < start:
        print(f"{TOOL}: brak markerów {START} / {END} w docs/SKILLS.md", file=sys.stderr)
        return 1

    block = "\n".join(table())
    updated = text[: start + len(START)] + "\n" + block + "\n" + text[end:]
    path.write_text(updated, encoding="utf-8")
    print(f"{TOOL}: odświeżono tabelę ({len(table()) - 2} skilli)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
