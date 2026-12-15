"""Testy narzędzi 4b: approve, transcript, new-id, scope-check."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

from helpers import TOOLS, Fixture, base_repo, handoff_text, task_text

sys.path.insert(0, str(TOOLS))

from lib import common  # noqa: E402


class ApproveTool(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()

    def tearDown(self) -> None:
        self.fx.close()

    def write_task(self, **kwargs) -> Path:
        kwargs.setdefault("status", "draft")
        return self.fx.write("work/tasks/0001-test-task.md", task_text(**kwargs))

    def test_approve_sets_fields_and_ready(self) -> None:
        path = self.write_task()
        code, out, err = self.fx.run_tool(
            "approve.py", "--task", "0001", "--ref", "T-20260101-001"
        )
        self.assertEqual(code, 0, err)
        self.assertIn("-> ready", out)

        text = path.read_text(encoding="utf-8")
        self.assertIn("status: ready", text)
        self.assertIn("approved_by: T-20260101-001", text)
        self.assertIn(f"plan_hash: {common.task_plan_hash(path)}", text)
        code, _, err = self.fx.run("task", "--ready", "0001")
        self.assertEqual(code, 0, err)

        events = (self.fx.root / "work/events/events.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(events), 1)
        rec = json.loads(events[0])
        self.assertEqual(rec["type"], "approval")
        self.assertEqual(rec["refs"]["transcript"], "T-20260101-001")
        self.assertIn("0001", rec["refs"]["tasks"])

    def test_unknown_ref_fails(self) -> None:
        self.write_task()
        code, _, err = self.fx.run_tool(
            "approve.py", "--task", "0001", "--ref", "T-20260101-999"
        )
        self.assertEqual(code, 1)
        self.assertIn("nie istnieje", err)

    def test_stream_approves_all_tasks(self) -> None:
        self.fx.write(
            "work/tasks/0002-a.md",
            task_text(
                task_id="0002", slug="a", stream="0002", status="draft", scope="  - src/a/**"
            ),
        )
        self.fx.write(
            "work/tasks/0003-b.md",
            task_text(
                task_id="0003", slug="b", stream="0002", status="draft", scope="  - src/b/**"
            ),
        )
        code, out, err = self.fx.run_tool(
            "approve.py", "--stream", "0002", "--ref", "T-20260101-001"
        )
        self.assertEqual(code, 0, err)
        self.assertIn("0002-a", out)
        self.assertIn("0003-b", out)
        for rel in ("work/tasks/0002-a.md", "work/tasks/0003-b.md"):
            self.assertIn("status: ready", (self.fx.root / rel).read_text(encoding="utf-8"))

    def test_broken_task_is_rejected(self) -> None:
        self.fx.write(
            "work/tasks/0001-test-task.md", task_text(status="draft", scope=" []")
        )
        code, _, err = self.fx.run_tool(
            "approve.py", "--task", "0001", "--ref", "T-20260101-001"
        )
        self.assertEqual(code, 1)
        self.assertIn("scope", err)


class TranscriptTool(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()

    def tearDown(self) -> None:
        self.fx.close()

    def test_last_returns_latest_id(self) -> None:
        self.fx.write(
            "work/transcript/2026-01-02.md",
            """
            ## T-20260102-001 11:00

            zatwierdzam
            """,
        )
        code, out, err = self.fx.run_tool("transcript.py", "last")
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "T-20260102-001")

    def test_empty_transcript_fails(self) -> None:
        self.fx.write("work/transcript/2026-01-01.md", "# pusto\n")
        code, _, err = self.fx.run_tool("transcript.py", "last")
        self.assertEqual(code, 1)
        self.assertIn("brak wypowiedzi", err)


class NewIdTool(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()

    def tearDown(self) -> None:
        self.fx.close()

    def read_counters(self) -> dict:
        return json.loads(
            (self.fx.root / "work/state/counters.json").read_text(encoding="utf-8")
        )

    def test_increments_counter(self) -> None:
        self.fx.write("work/state/counters.json", '{"task": 4}\n')
        code, out, err = self.fx.run_tool("new-id.py", "task")
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "0005")
        self.assertEqual(self.read_counters()["task"], 5)
        self.assertFalse((self.fx.root / ".tools/id.lock").exists())

    def test_never_collides_with_existing_task(self) -> None:
        self.fx.write("work/state/counters.json", '{"task": 4}\n')
        self.fx.write("work/tasks/0006-x.md", "---\nid: \"0006\"\nslug: x\n---\n")
        code, out, err = self.fx.run_tool("new-id.py", "task")
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "0007")
        self.assertEqual(self.read_counters()["task"], 7)

    def test_kinds_are_independent(self) -> None:
        self.fx.write("work/state/counters.json", '{"task": 4, "adr": 2}\n')
        code, out, err = self.fx.run_tool("new-id.py", "adr")
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "0003")
        self.assertEqual(self.read_counters()["task"], 4)

    def test_unknown_kind_fails(self) -> None:
        code, _, err = self.fx.run_tool("new-id.py", "banana")
        self.assertEqual(code, 1)
        self.assertIn("Użycie", err)


class ScopeCheckTool(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()
        path = self.fx.write(
            "work/tasks/0001-test-task.md",
            task_text(status="in_progress"),
        )
        self.base = self.fx.commit("task")
        path.write_text(
            path.read_text(encoding="utf-8").replace("base_sha: <sha>", f"base_sha: {self.base}"),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.fx.close()

    def commit_change(self, rel: str, text: str = "x\n") -> str:
        self.fx.write(rel, text)
        return self.fx.commit_paths([rel])

    def test_change_in_scope_passes(self) -> None:
        sha = self.commit_change("src/a.py")
        self.fx.write("work/handoffs/0001-test-task.md", handoff_text(sha=sha))
        code, _, err = self.fx.run_tool("scope-check.py", "0001")
        self.assertEqual(code, 0, err)

    def test_change_outside_scope_fails(self) -> None:
        sha = self.commit_change("README.md")
        self.fx.write("work/handoffs/0001-test-task.md", handoff_text(sha=sha))
        code, _, err = self.fx.run_tool("scope-check.py", "0001")
        self.assertEqual(code, 1)
        self.assertIn("README.md", err)

    def test_out_of_scope_path_fails(self) -> None:
        sha = self.commit_change("docs/guide.md")
        self.fx.write("work/handoffs/0001-test-task.md", handoff_text(sha=sha))
        code, _, err = self.fx.run_tool("scope-check.py", "0001")
        self.assertEqual(code, 1)
        self.assertIn("zabroniona", err)

    def test_declared_scope_plus_is_warning(self) -> None:
        sha = self.commit_change("README.md")
        text = handoff_text(sha=sha).replace(
            "## Zrobione\n- x",
            "## Zrobione\n- x\n- scope+: README.md — powód testowy",
        )
        self.fx.write("work/handoffs/0001-test-task.md", text)
        code, _, err = self.fx.run_tool("scope-check.py", "0001")
        self.assertEqual(code, 0, err)
        self.assertIn("ostrzeżenie", err)

    def test_overlap_detected(self) -> None:
        self.fx.write(
            "work/tasks/0002-other.md",
            task_text(task_id="0002", slug="other", status="in_progress"),
        )
        code, _, err = self.fx.run_tool("scope-check.py", "0001", "--overlap")
        self.assertEqual(code, 1)
        self.assertIn("0002", err)


if __name__ == "__main__":
    unittest.main(verbosity=2)
