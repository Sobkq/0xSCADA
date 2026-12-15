"""Testy merge-task: bramka review przed merge i weryfikacja w zakresie pushu."""
from __future__ import annotations

import sys
import unittest

from helpers import TOOLS, base_repo, task_text

sys.path.insert(0, str(TOOLS))

HANDOFF = """---
id: "0001"
type: task
status: final
owner: main
mode: work
milestone: M1
intent_refs: [I-001]
sha: {sha}
docs_status: n/a
updated: 2026-01-01
---
## Zrobione
## Zweryfikowane
## Założone, niezweryfikowane
## Decyzje
## Nie zrobione
## Ślepe uliczki
## Następny krok
## Pytania
"""

REVIEW = """---
id: review-0001
status: final
verdict: {verdict}
reviewed_sha: {sha}
milestone: M1
intent_refs: [I-001]
updated: 2026-01-01
---
# Review
"""


class MergeTask(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()
        self.fx.write("work/tasks/0001-demo.md", task_text(task_id="0001", slug="demo", status="ready"))
        self.plan_sha = self.fx.commit("plan 0001")
        self.fx.git("branch", "task/0001-demo")
        self.fx.git("switch", "task/0001-demo")
        self.fx.write("work/handoffs/0001-demo.md", HANDOFF.format(sha=self.plan_sha))
        self.fx.write("work/reviews/0001-demo.md", REVIEW.format(verdict="pass", sha=self.plan_sha))
        self.fx.commit("handoff + review")

    def tearDown(self) -> None:
        self.fx.close()

    def tool(self, *args: str) -> tuple[int, str, str]:
        return self.fx.run_tool("merge-task.py", *args)

    def test_check_passes(self) -> None:
        code, out, err = self.tool("--check", "0001")
        self.assertEqual(code, 0, out + err)

    def test_code_change_after_review_fails(self) -> None:
        self.fx.write("src/x.py", "print(1)\n")
        self.fx.commit("code after review")
        code, _, err = self.tool("--check", "0001")
        self.assertEqual(code, 1)
        self.assertIn("kod", err)

    def test_bad_verdict_fails(self) -> None:
        self.fx.write("work/reviews/0001-demo.md", REVIEW.format(verdict="changes", sha=self.plan_sha))
        self.fx.commit("review changes")
        code, _, err = self.tool("--check", "0001")
        self.assertEqual(code, 1)
        self.assertIn("verdict", err)

    def test_merge_and_verify_range(self) -> None:
        code, out, err = self.tool("0001", "-m", "merge: task/0001-demo")
        self.assertEqual(code, 0, out + err)
        path = self.fx.root / "work/tasks/0001-demo.md"
        path.write_text(
            path.read_text(encoding="utf-8").replace("status: ready", "status: done"), encoding="utf-8"
        )
        self.fx.commit("close 0001")
        code, out, err = self.tool("--verify-range", f"{self.plan_sha}..HEAD")
        self.assertEqual(code, 0, out + err)

    def test_verify_range_flags_done_without_review(self) -> None:
        self.fx.git("switch", "main")
        self.fx.write("work/tasks/0002-bez-review.md", task_text(task_id="0002", slug="bez-review", status="done"))
        self.fx.commit("close 0002 without review")
        code, _, err = self.tool("--verify-range", f"{self.plan_sha}..HEAD")
        self.assertEqual(code, 1)
        self.assertIn("brak review", err)


if __name__ == "__main__":
    unittest.main()
