"""Testy narzędzi 4c: state, repo-map, skills-index, maintenance."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

from helpers import TOOLS, agent_text, base_repo, handoff_text, task_text

sys.path.insert(0, str(TOOLS))

REPO = Path(__file__).resolve().parents[2]


class StateTool(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()

    def tearDown(self) -> None:
        self.fx.close()

    def test_writes_state_and_json(self) -> None:
        self.fx.write(
            "work/tasks/0001-a.md",
            task_text(task_id="0001", slug="a", status="done"),
        )
        self.fx.write(
            "work/tasks/0002-b.md",
            task_text(task_id="0002", slug="b", status="in_progress"),
        )
        code, out, err = self.fx.run_tool("state.py")
        self.assertEqual(code, 0, err)

        state = (self.fx.root / "work/state/STATE.md").read_text(encoding="utf-8")
        self.assertIn("generated: true", state)
        self.assertIn("M1 Testowy milestone: 1/2 zadań (50%)", state)
        self.assertIn("0002 in_progress M1", state)

        status = json.loads(
            (self.fx.root / "ops/status.json").read_text(encoding="utf-8")
        )
        self.assertEqual([w["task"] for w in status["work"]], ["0002"])
        self.assertEqual(status["work"][0]["status"], "in_progress")

        roadmap = json.loads(
            (self.fx.root / "ops/roadmap.json").read_text(encoding="utf-8")
        )
        self.assertEqual(roadmap["milestones"][0]["pct"], 50)
        self.assertTrue((self.fx.root / "ops/inbox.json").exists())
        self.assertIn("STATE.md", out)

    def test_current_focus_shows_milestone_stage_and_task(self) -> None:
        self.fx.write(
            "work/tasks/0002-b.md",
            task_text(task_id="0002", slug="b", status="in_progress"),
        )
        code, _, err = self.fx.run_tool("state.py")
        self.assertEqual(code, 0, err)
        state = (self.fx.root / "work/state/STATE.md").read_text(encoding="utf-8")
        self.assertIn("## Current focus", state)
        self.assertIn("Milestone: M1 Testowy milestone (0/1)", state)
        self.assertIn("Etap: E1 Testowy etap", state)
        self.assertIn("Zadanie: 0002-b (in_progress)", state)

    def test_focus_flag_prints_without_writing(self) -> None:
        code, out, err = self.fx.run_tool("state.py", "--focus")
        self.assertEqual(code, 0, err)
        self.assertIn("## Current focus", out)
        self.assertFalse((self.fx.root / "work/state/STATE.md").exists())

    def test_conflict_warns_with_filenames(self) -> None:
        self.fx.write("work/tasks/0001-a.md", task_text(task_id="0001", slug="a", status="ready"))
        self.fx.write(
            "work/tasks/0002-b.md",
            task_text(task_id="0002", slug="b", status="in_progress", milestone="M2"),
        )
        roadmap = (self.fx.root / "ops/ROADMAP.yaml").read_text(encoding="utf-8")
        roadmap += "  - id: M2\n    title: Drugi\n    intent_refs: [I-001]\n    plan_ref: E1\n"
        self.fx.write("ops/ROADMAP.yaml", roadmap)
        code, _, err = self.fx.run_tool("state.py")
        self.assertEqual(code, 0, err)
        state = (self.fx.root / "work/state/STATE.md").read_text(encoding="utf-8")
        self.assertIn("Konflikt:", state)
        self.assertIn("0002", state)
        self.assertIn("ROADMAP.yaml", state)

    def test_conflict_warns_when_plan_stage_missing(self) -> None:
        self.fx.write(
            "ops/ROADMAP.yaml",
            "milestones:\n  - id: M1\n    title: Testowy milestone\n    intent_refs: [I-001]\n    plan_ref: E9\n",
        )
        code, _, err = self.fx.run_tool("state.py")
        self.assertEqual(code, 0, err)
        state = (self.fx.root / "work/state/STATE.md").read_text(encoding="utf-8")
        self.assertIn("E9", state)
        self.assertIn("PLAN.md", state)

    def test_check_detects_stale_view(self) -> None:
        code, _, err = self.fx.run_tool("state.py")
        self.assertEqual(code, 0, err)
        code, out, err = self.fx.run_tool("state.py", "--check")
        self.assertEqual(code, 0, err)
        self.assertIn("check OK", out)

        state_path = self.fx.root / "work/state/STATE.md"
        state_path.write_text(state_path.read_text(encoding="utf-8") + "\n- reczna zmiana\n", encoding="utf-8")
        code, _, err = self.fx.run_tool("state.py", "--check")
        self.assertEqual(code, 1)
        self.assertIn("NIESWIEZY", err)

    def test_check_ignores_volatile_updated(self) -> None:
        code, _, err = self.fx.run_tool("state.py")
        self.assertEqual(code, 0, err)
        status_path = self.fx.root / "ops/status.json"
        status = json.loads(status_path.read_text(encoding="utf-8"))
        status["updated"] = "2000-01-01T00:00:00Z"
        status_path.write_text(json.dumps(status, indent=2), encoding="utf-8")
        code, _, err = self.fx.run_tool("state.py", "--check")
        self.assertEqual(code, 0, err)

    def test_bad_plan_hash_alerts(self) -> None:
        self.fx.write(
            "work/tasks/0001-a.md",
            task_text(task_id="0001", slug="a", status="in_progress"),
        )
        code, _, err = self.fx.run_tool("state.py")
        self.assertEqual(code, 0, err)
        state = (self.fx.root / "work/state/STATE.md").read_text(encoding="utf-8")
        self.assertIn("niezgodny plan_hash", state)

    def test_open_question_reaches_state_and_json(self) -> None:
        self.fx.write(
            "ops/inbox.yaml",
            """
            questions:
              - id: Q-001
                from: worker-deep
                task: "0001"
                question: "Czy dodać retry?"
                asked: 2026-01-01T13:00:00Z
                status: open
            """,
        )
        code, _, err = self.fx.run_tool("state.py")
        self.assertEqual(code, 0, err)
        state = (self.fx.root / "work/state/STATE.md").read_text(encoding="utf-8")
        self.assertIn("Q-001: Czy dodać retry?", state)
        inbox = json.loads(
            (self.fx.root / "ops/inbox.json").read_text(encoding="utf-8")
        )
        self.assertEqual(inbox["questions"][0]["status"], "open")
        self.assertIsInstance(inbox["questions"][0]["asked"], str)

    def test_regeneration_is_stable(self) -> None:
        self.fx.write(
            "work/tasks/0001-a.md",
            task_text(task_id="0001", slug="a", status="in_progress"),
        )
        self.assertEqual(self.fx.run_tool("state.py")[0], 0)
        first = json.loads((self.fx.root / "ops/status.json").read_text(encoding="utf-8"))
        self.assertEqual(self.fx.run_tool("state.py")[0], 0)
        second = json.loads((self.fx.root / "ops/status.json").read_text(encoding="utf-8"))
        for payload in (first, second):
            payload.pop("updated", None)
        self.assertEqual(first, second)

    def test_log_line_added_once(self) -> None:
        sha = self.fx.git("rev-parse", "HEAD")
        self.fx.write("work/handoffs/0001-a.md", handoff_text(sha=sha))
        self.assertEqual(self.fx.run_tool("state.py")[0], 0)
        self.assertEqual(self.fx.run_tool("state.py")[0], 0)
        text = (self.fx.root / "ops/log/2026-01-01.md").read_text(encoding="utf-8")
        self.assertEqual(text.count("work/handoffs/0001-a.md"), 1)


class DelegationBrief(unittest.TestCase):
    def test_contains_current_focus_and_both_paths(self) -> None:
        text = (REPO / ".opencode" / "skills" / "delegate-work" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("Current focus", text)
        self.assertIn("work/state/STATE.md", text)
        self.assertIn("ops/PLAN.md", text)


class RepoMapTool(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()

    def tearDown(self) -> None:
        self.fx.close()

    def test_writes_map_with_head_and_modules(self) -> None:
        self.fx.write("tools/lint.py", "print('lint')\n")
        self.fx.write("src/app.py", "print('app')\n")
        sha = self.fx.commit("code")
        code, out, err = self.fx.run_tool("repo-map.py")
        self.assertEqual(code, 0, err)

        text = (self.fx.root / "work/state/REPO_MAP.md").read_text(encoding="utf-8")
        self.assertIn(f"map_sha: {sha}", text)
        self.assertIn("tools/", text)
        self.assertIn("src/", text)
        self.assertIn("`py -3 tools/lint.py all`", text)
        self.assertIn("REPO_MAP.md", out)


class SkillsIndexTool(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()
        self.fx.write(
            ".opencode/skills/foo/SKILL.md",
            """---
name: foo
description: Robi testową rzecz.
---
1. Krok.
""",
        )
        self.fx.write(".opencode/agents/main.md", agent_text(skills=("foo",)))

    def tearDown(self) -> None:
        self.fx.close()

    def write_agents(self) -> None:
        self.fx.write(
            "docs/SKILLS.md",
            "# Skille\n\n"
            "<!-- tools/skills-index:start -->\n<!-- tools/skills-index:end -->\n",
        )

    def test_generates_table(self) -> None:
        self.write_agents()
        code, out, err = self.fx.run_tool("skills-index.py")
        self.assertEqual(code, 0, err)
        text = (self.fx.root / "docs/SKILLS.md").read_text(encoding="utf-8")
        self.assertIn("| `foo` | Robi testową rzecz. | main |", text)
        self.assertIn("odświeżono tabelę", out)

    def test_missing_markers_fails(self) -> None:
        self.fx.write("docs/SKILLS.md", "# Skille\n")
        code, _, err = self.fx.run_tool("skills-index.py")
        self.assertEqual(code, 1)
        self.assertIn("markerów", err)


class MaintenanceTool(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()
        self.fx.write(".opencode/agents/main.md", agent_text())

    def tearDown(self) -> None:
        self.fx.close()

    def report(self) -> str:
        return (self.fx.root / "work/state/maintenance.md").read_text(encoding="utf-8")

    def test_ok_report(self) -> None:
        sha = self.fx.git("rev-parse", "HEAD")
        self.fx.write("work/handoffs/0001-a.md", handoff_text(sha=sha))
        code, out, err = self.fx.run_tool("maintenance.py")
        self.assertEqual(code, 0, err)
        text = self.report()
        self.assertIn("- OK", text)
        self.assertIn("średnia długość handoffu", text)
        self.assertIn("maintenance: OK", out)

    def test_budget_error_fails(self) -> None:
        self.fx.write("AGENTS.md", "\n".join(f"linia {i}" for i in range(160)) + "\n")
        code, _, err = self.fx.run_tool("maintenance.py")
        self.assertEqual(code, 1)
        self.assertIn("budgets:", err)
        self.assertIn("FAIL", self.report())

    def test_every_fifth_task_notes_review(self) -> None:
        self.fx.write("work/state/counters.json", '{"task": 10}\n')
        code, _, err = self.fx.run_tool("maintenance.py")
        self.assertEqual(code, 0, err)
        text = self.report()
        self.assertIn("co 5 zadań (licznik 10)", text)
        self.assertIn("drift-check zalecany", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
