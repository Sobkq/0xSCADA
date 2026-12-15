"""Testy lintu: po jednym przypadku poprawnym i niepoprawnym na typ.

Uruchomienie: py -3 -m unittest discover -s tools/tests -v
"""
from __future__ import annotations

import unittest

from helpers import (
    Fixture,
    adr_text,
    base_repo,
    handoff_text,
    review_text,
    task_text,
    with_hash,
)

FORBIDDEN_DENIES = """
  - {action: shell, resource: 'git push --force *', effect: deny}
  - {action: shell, resource: 'git push -f *', effect: deny}
  - {action: shell, resource: 'git push * --force*', effect: deny}
  - {action: shell, resource: 'git commit * --no-verify*', effect: deny}
  - {action: shell, resource: 'git commit --no-verify*', effect: deny}
  - {action: shell, resource: 'sudo *', effect: deny}
"""


def add_role(fx: Fixture, *, deny_before_allow: bool = False) -> None:
    allow = "  - {action: shell, resource: '*', effect: allow}\n"
    deny = FORBIDDEN_DENIES
    order = deny + allow if deny_before_allow else allow + deny
    fx.write(
        ".opencode/agents/main.md",
        f"""---
description: test
mode: primary
permissions:
{order}  - {{action: skill, resource: code-review, effect: allow}}
---
Testowa rola.
""",
    )
    fx.write(
        ".opencode/skills/code-review/SKILL.md",
        """---
name: code-review
description: test
---
# Test
""",
    )


class TaskLint(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()

    def tearDown(self) -> None:
        self.fx.close()

    def write_task(self, **kwargs) -> None:
        path = self.fx.write("work/tasks/0001-test-task.md", task_text(**kwargs))
        text = path.read_text(encoding="utf-8")
        path.write_text(with_hash(text, path), encoding="utf-8")

    def test_ready_task_passes(self) -> None:
        self.write_task()
        code, out, err = self.fx.run("task", "--ready", "0001")
        self.assertEqual(code, 0, err)
        self.assertIn("OK", out)

    def test_empty_scope_fails(self) -> None:
        self.write_task(scope=" []")
        code, _, err = self.fx.run("task", "--ready", "0001")
        self.assertEqual(code, 1)
        self.assertIn("scope", err)

    def test_criteria_change_after_approval_fails(self) -> None:
        self.write_task()
        path = self.fx.root / "work/tasks/0001-test-task.md"
        path.write_text(
            path.read_text(encoding="utf-8").replace(
                "`pytest tests -q`", "`pytest tests -q --maxfail=1`"
            ),
            encoding="utf-8",
        )
        code, _, err = self.fx.run("task", "--ready", "0001")
        self.assertEqual(code, 1)
        self.assertIn("plan_hash", err)

    def test_active_task_without_problem_fails(self) -> None:
        path = self.fx.write("work/tasks/0001-test-task.md", task_text())
        text = path.read_text(encoding="utf-8")
        text = text.replace(
            "## Problem\n- Objaw: testowy objaw\n- Kogo boli: test\n- Dowód rozwiązania: `pytest tests -q`\n\n",
            "",
        )
        path.write_text(with_hash(text, path), encoding="utf-8")
        code, _, err = self.fx.run("task", str(path))
        self.assertEqual(code, 1)
        self.assertIn("Problem", err)

    def test_done_task_without_problem_passes(self) -> None:
        path = self.fx.write("work/tasks/0001-test-task.md", task_text(status="done"))
        text = path.read_text(encoding="utf-8")
        text = text.replace(
            "## Problem\n- Objaw: testowy objaw\n- Kogo boli: test\n- Dowód rozwiązania: `pytest tests -q`\n\n",
            "",
        )
        path.write_text(with_hash(text, path), encoding="utf-8")
        code, _, err = self.fx.run("task", str(path))
        self.assertEqual(code, 0, err)

    def test_deep_ready_task_without_plan_fails(self) -> None:
        self.write_task(tier="deep")
        code, _, err = self.fx.run("task", "--ready", "0001")
        self.assertEqual(code, 1)
        self.assertIn("Plan ataku", err)

    def test_deep_ready_task_with_plan_passes(self) -> None:
        self.write_task(
            tier="deep",
            plan="- Hipoteza: test\n- Ryzyka: test\n- Pierwszy dowód: `pytest tests -q`",
        )
        code, out, err = self.fx.run("task", "--ready", "0001")
        self.assertEqual(code, 0, err)
        self.assertIn("OK", out)

    def test_deep_plan_without_hipoteza_fails(self) -> None:
        self.write_task(tier="deep", plan="- Ryzyka: test\n- Pierwszy dowód: test")
        code, _, err = self.fx.run("task", "--ready", "0001")
        self.assertEqual(code, 1)
        self.assertIn("Hipoteza", err)

    def test_deep_plan_without_ryzyka_fails(self) -> None:
        self.write_task(tier="deep", plan="- Hipoteza: test\n- Pierwszy dowód: test")
        code, _, err = self.fx.run("task", "--ready", "0001")
        self.assertEqual(code, 1)
        self.assertIn("Ryzyka", err)

    def test_deep_plan_without_first_proof_fails(self) -> None:
        self.write_task(tier="deep", plan="- Hipoteza: test\n- Ryzyka: test")
        code, _, err = self.fx.run("task", "--ready", "0001")
        self.assertEqual(code, 1)
        self.assertIn("Pierwszy dowód", err)

    def test_deep_empty_plan_section_fails(self) -> None:
        self.write_task(tier="deep", plan=" ")
        code, _, err = self.fx.run("task", "--ready", "0001")
        self.assertEqual(code, 1)
        self.assertIn("pusta", err)

    def test_plan_change_after_approval_keeps_hash(self) -> None:
        self.write_task(
            tier="deep",
            plan="- Hipoteza: A\n- Ryzyka: test\n- Pierwszy dowód: test",
        )
        path = self.fx.root / "work/tasks/0001-test-task.md"
        path.write_text(
            path.read_text(encoding="utf-8").replace("Hipoteza: A", "Hipoteza: B"),
            encoding="utf-8",
        )
        code, _, err = self.fx.run("task", "--ready", "0001")
        self.assertEqual(code, 0, err)

    def test_done_deep_task_without_plan_passes(self) -> None:
        path = self.fx.write(
            "work/tasks/0001-test-task.md", task_text(status="done", tier="deep")
        )
        path.write_text(with_hash(path.read_text(encoding="utf-8"), path), encoding="utf-8")
        code, _, err = self.fx.run("task", str(path))
        self.assertEqual(code, 0, err)


class HandoffLint(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()
        self.sha = self.fx.git("rev-parse", "HEAD")

    def tearDown(self) -> None:
        self.fx.close()

    def test_valid_handoff_passes(self) -> None:
        self.fx.write(
            "work/handoffs/0001-test-task.md", handoff_text(sha=self.sha)
        )
        code, out, err = self.fx.run("handoff")
        self.assertEqual(code, 0, err)

    def test_missing_section_fails(self) -> None:
        self.fx.write(
            "work/handoffs/0001-test-task.md",
            handoff_text(sha=self.sha, sections=("Zrobione", "Zweryfikowane")),
        )
        code, _, err = self.fx.run("handoff")
        self.assertEqual(code, 1)
        self.assertIn("brak sekcji", err)


class ReviewLint(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()
        self.sha = self.fx.git("rev-parse", "HEAD")

    def tearDown(self) -> None:
        self.fx.close()

    def test_valid_review_passes(self) -> None:
        self.fx.write("work/reviews/stream-0001-test.md", review_text(sha=self.sha))
        code, _, err = self.fx.run("review")
        self.assertEqual(code, 0, err)

    def test_bad_verdict_fails(self) -> None:
        self.fx.write(
            "work/reviews/stream-0001-test.md",
            review_text(sha=self.sha, verdict="ok"),
        )
        code, _, err = self.fx.run("review")
        self.assertEqual(code, 1)
        self.assertIn("verdict", err)


class AdrLint(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()

    def tearDown(self) -> None:
        self.fx.close()

    def test_valid_adr_passes(self) -> None:
        self.fx.write("docs/decisions/0001-test.md", adr_text())
        code, _, err = self.fx.run("adr")
        self.assertEqual(code, 0, err)

    def test_missing_section_fails(self) -> None:
        self.fx.write(
            "docs/decisions/0001-test.md",
            adr_text(sections=("Kontekst", "Decyzja", "Konsekwencje")),
        )
        code, _, err = self.fx.run("adr")
        self.assertEqual(code, 1)
        self.assertIn("Powód", err)

    def test_foreign_project_adr_is_ignored(self) -> None:
        self.fx.write("docs/decisions/0001-test.md", adr_text())
        self.fx.write(
            "docs/decisions/ADR-9999-project.md",
            "# ADR projektu 0xSCADA\n\nBez stockowego frontmattera.\n",
        )
        code, _, err = self.fx.run("adr")
        self.assertEqual(code, 0, err)


class IntentLint(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()

    def tearDown(self) -> None:
        self.fx.close()

    def test_valid_intent_passes(self) -> None:
        code, _, err = self.fx.run("intent")
        self.assertEqual(code, 0, err)

    def test_unknown_source_fails(self) -> None:
        path = self.fx.root / "ops/INTENT.md"
        path.write_text(
            path.read_text(encoding="utf-8").replace(
                "src: T-20260101-001", "src: T-20260101-999"
            ),
            encoding="utf-8",
        )
        code, _, err = self.fx.run("intent")
        self.assertEqual(code, 1)
        self.assertIn("T-20260101-999", err)


class PlanLint(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()

    def tearDown(self) -> None:
        self.fx.close()

    def test_valid_plan_passes(self) -> None:
        code, _, err = self.fx.run("plan")
        self.assertEqual(code, 0, err)

    def test_stage_without_refs_fails(self) -> None:
        self.fx.write(
            "ops/PLAN.md",
            """---
            status: approved
            updated: 2026-01-01
            ---
            # PLAN

            - **E1** Etap bez klauzul
            """,
        )
        code, _, err = self.fx.run("plan")
        self.assertEqual(code, 1)
        self.assertIn("intent_refs", err)


class MilestoneLint(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()

    def tearDown(self) -> None:
        self.fx.close()

    def test_valid_roadmap_passes(self) -> None:
        code, _, err = self.fx.run("milestone")
        self.assertEqual(code, 0, err)

    def test_unknown_plan_ref_fails(self) -> None:
        path = self.fx.root / "ops/ROADMAP.yaml"
        path.write_text(
            path.read_text(encoding="utf-8").replace("plan_ref: E1", "plan_ref: E9"),
            encoding="utf-8",
        )
        code, _, err = self.fx.run("milestone")
        self.assertEqual(code, 1)
        self.assertIn("E9", err)


class PermissionsLint(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()

    def tearDown(self) -> None:
        self.fx.close()

    def test_valid_permissions_pass(self) -> None:
        add_role(self.fx)
        code, _, err = self.fx.run("permissions")
        self.assertEqual(code, 0, err)

    def test_deny_before_allow_fails(self) -> None:
        add_role(self.fx, deny_before_allow=True)
        code, _, err = self.fx.run("permissions")
        self.assertEqual(code, 1)
        self.assertIn("przed ostatnim shell allow", err)


class BudgetsLint(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()

    def tearDown(self) -> None:
        self.fx.close()

    def test_small_files_pass(self) -> None:
        self.fx.write("AGENTS.md", "# AGENTS\n")
        self.fx.write("ops/DIRECTIVES.md", "# DIRECTIVES\n")
        self.fx.write("work/state/STATE.md", "# STATE\n")
        code, _, err = self.fx.run("budgets")
        self.assertEqual(code, 0, err)

    def test_agents_over_budget_fails(self) -> None:
        self.fx.write("AGENTS.md", "# AGENTS\n" + "linia\n" * 150)
        code, _, err = self.fx.run("budgets")
        self.assertEqual(code, 1)
        self.assertIn("AGENTS.md", err)


class AllLint(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()
        add_role(self.fx)

    def tearDown(self) -> None:
        self.fx.close()

    def test_all_green_passes(self) -> None:
        code, _, err = self.fx.run("all")
        self.assertEqual(code, 0, err)

    def test_broken_intent_breaks_all(self) -> None:
        path = self.fx.root / "ops/INTENT.md"
        path.write_text(
            path.read_text(encoding="utf-8").replace("I-001", "I-999"),
            encoding="utf-8",
        )
        code, _, err = self.fx.run("all")
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
