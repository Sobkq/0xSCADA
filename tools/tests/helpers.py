"""Wspólne fixture'y testów: minimalne repo protokołu + uruchamianie narzędzi."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from textwrap import dedent

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

from lib import common  # noqa: E402


class Fixture:
    """Tymczasowe repo z wypełnionymi ops/ i jednym commitem."""

    def __init__(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="stock-test-")
        self.root = Path(self._tmp.name)

    def close(self) -> None:
        self._tmp.cleanup()

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(dedent(text).lstrip("\n"), encoding="utf-8")
        return path

    def git(self, *args: str) -> str:
        result = subprocess.run(
            ["git", *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode != 0:
            raise RuntimeError(f"git {' '.join(args)}: {result.stderr}")
        return result.stdout.strip()

    def commit(self, message: str = "test fixture") -> str:
        self.git("add", "-A")
        self.git(
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-q",
            "-m",
            message,
        )
        return self.git("rev-parse", "HEAD")

    def commit_paths(self, paths: list[str], message: str = "test change") -> str:
        self.git("add", "--", *paths)
        self.git(
            "-c",
            "user.name=test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-q",
            "-m",
            message,
        )
        return self.git("rev-parse", "HEAD")

    def run_tool(self, tool: str, *args: str) -> tuple[int, str, str]:
        env = dict(os.environ)
        env["STOCK_REPO_ROOT"] = str(self.root)
        env["PYTHONIOENCODING"] = "utf-8"
        result = subprocess.run(
            [sys.executable, str(TOOLS / tool), *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
        return result.returncode, result.stdout, result.stderr

    def run(self, *args: str) -> tuple[int, str, str]:
        """Skrót: uruchamia tools/lint.py."""
        return self.run_tool("lint.py", *args)


def base_repo() -> Fixture:
    fx = Fixture()
    fx.write(
        "ops/INTENT.md",
        """
        ---
        status: approved
        updated: 2026-01-01
        ---
        # INTENT

        ## Cel
        Testowy cel.

        ## Klauzule
        - **I-001** (MUST) Testowa klauzula — src: T-20260101-001

        ## Poza zakresem
        - nic

        ## Kryteria sukcesu
        - test przechodzi
        """,
    )
    fx.write(
        "work/transcript/2026-01-01.md",
        """
        ## T-20260101-001 10:00

        zatwierdzam
        """,
    )
    fx.write(
        "ops/PLAN.md",
        """
        ---
        status: approved
        updated: 2026-01-01
        ---
        # PLAN

        ## Etapy
        - **E1** Testowy etap — intent_refs: [I-001]
        """,
    )
    fx.write(
        "ops/ROADMAP.yaml",
        """
        milestones:
          - id: M1
            title: Testowy milestone
            intent_refs: [I-001]
            plan_ref: E1
        """,
    )
    fx.write("ops/inbox.yaml", "questions: []\n")
    fx.git("init", "-q", "-b", "main")
    fx.commit()
    return fx


def task_text(
    *,
    task_id: str = "0001",
    slug: str = "test-task",
    stream: str = "0001",
    status: str = "ready",
    scope: str = "  - src/**\n  - tests/**",
    depends_on: str = "[]",
    intent_refs: str = "[I-001]",
    milestone: str = "M1",
    tier: str = "fast",
    plan: str = "",
    criteria: str = "- [ ] `pytest tests -q` przechodzi",
    goal: str = "Zrobić testową rzecz.",
    approved_by: str = "T-20260101-001",
    plan_hash: str | None = None,
    base_sha: str = "<sha>",
    extra_front: str = "",
) -> str:
    scope_block = (
        "scope: " + scope.strip()
        if scope.strip().startswith("[")
        else "scope:\n" + scope
    )
    plan_block = f"## Plan ataku\n{plan}\n\n" if plan else ""
    return (
        "---\n"
        f'id: "{task_id}"\n'
        f"slug: {slug}\n"
        f'stream: "{stream}"\n'
        f"status: {status}\n"
        f"milestone: {milestone}\n"
        f"intent_refs: {intent_refs}\n"
        "type: code\n"
        f"tier: {tier}\n"
        f"{scope_block}\n"
        "out_of_scope:\n"
        "  - docs/**\n"
        f"branch: task/{task_id}-{slug}\n"
        f"base_sha: {base_sha}\n"
        f"depends_on: {depends_on}\n"
        f"approved_by: {approved_by}\n"
        "approved_at: 2026-01-01T10:00:00Z\n"
        f"plan_hash: {plan_hash or 'sha256:<hash>'}\n"
        "updated: 2026-01-01\n"
        f"{extra_front}"
        "---\n"
        f"# Zadanie {task_id}: Test\n"
        "\n"
        "## Problem\n"
        "- Objaw: testowy objaw\n"
        "- Kogo boli: test\n"
        "- Dowód rozwiązania: `pytest tests -q`\n"
        "\n"
        "## Cel\n"
        f"{goal}\n"
        "\n"
        f"{plan_block}"
        "## Kryteria akceptacji\n"
        f"{criteria}\n"
        "\n"
        "## Poza zakresem\n"
        "- nic\n"
        "\n"
        "## Pliki startowe\n"
        "- `src/a.py` (nowy)\n"
        "\n"
        "## Notatki\n"
    )


def with_hash(text: str, path: Path) -> str:
    """Wstawia policzony plan_hash do treści zadania zapisanego w path."""
    fm, _ = common.parse_frontmatter(path)
    expected = common.task_plan_hash(path)
    lines = []
    for line in text.splitlines():
        if line.startswith("plan_hash:"):
            line = f"plan_hash: {expected}"
        lines.append(line)
    return "\n".join(lines) + "\n"


def handoff_text(
    *,
    htype: str = "task",
    status: str = "final",
    sha: str,
    mode: str = "work",
    docs_status: str = "n/a",
    sections: tuple[str, ...] = (
        "Zrobione",
        "Zweryfikowane",
        "Założone, niezweryfikowane",
        "Decyzje",
        "Nie zrobione",
        "Ślepe uliczki",
        "Następny krok",
        "Pytania",
        "Dla skryby",
    ),
) -> str:
    body = "\n\n".join(f"## {name}\n- x" for name in sections)
    return f"""---
id: 0001-test-task
type: {htype}
status: {status}
owner: worker-fast
mode: {mode}
milestone: M1
stream: "0001"
intent_refs: [I-001]
sha: {sha}
docs_status: {docs_status}
updated: 2026-01-01
---
# Handoff

{body}
"""


def agent_text(*, name: str = "test", skills: tuple[str, ...] = ()) -> str:
    lines = [
        "---",
        f"name: {name}",
        "description: Testowa rola.",
        "permissions:",
        '  - {action: shell, resource: "*", effect: allow}',
        '  - {action: shell, resource: "*", effect: deny}',
    ]
    lines += [
        f"  - {{action: skill, resource: {skill}, effect: allow}}" for skill in skills
    ]
    lines += ["---", "# Rola", "", "Treść roli."]
    return "\n".join(lines) + "\n"


def review_text(*, sha: str, verdict: str = "pass") -> str:
    return f"""---
id: stream-0001-test
status: final
verdict: {verdict}
reviewed_sha: {sha}
milestone: M1
intent_refs: [I-001]
updated: 2026-01-01
---
# Review

## Zgodność z klauzulami
| Klauzula | Ocena | Uzasadnienie |
|---|---|---|
| I-001 | OK | test |
"""


def adr_text(*, status: str = "accepted", sections: tuple[str, ...] = ("Kontekst", "Decyzja", "Powód", "Konsekwencje")) -> str:
    body = "\n\n".join(f"## {name}\n- x" for name in sections)
    return f"""---
id: "0001"
slug: test-adr
status: {status}
supersedes: []
updated: 2026-01-01
---
# ADR 0001: Test

{body}
"""
