"""Testy tools/proposal.py: propozycje zmian plików user-owned."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

from helpers import base_repo


class ProposalTool(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()
        self.fx.write("ops/DIRECTIVES.md", "# DIRECTIVES\n- stara treść\n")
        self.target = self.fx.root / "ops/DIRECTIVES.md"

    def tearDown(self) -> None:
        self.fx.close()

    def create(
        self,
        target: str = "ops/DIRECTIVES.md",
        content: str = "# DIRECTIVES\n- nowa treść\n",
    ) -> tuple[int, str, str]:
        source = self.fx.write("new-content.txt", content)
        return self.fx.run_tool(
            "proposal.py",
            "create",
            "--target",
            target,
            "--file",
            str(source),
            "--reason",
            "test",
        )

    def pid(self, out: str) -> str:
        match = re.search(r"P-\d{4}", out)
        self.assertIsNotNone(match, out)
        return match.group(0)

    def test_create_rejects_non_user_owned(self) -> None:
        code, _, err = self.create(target="src/app.ts")
        self.assertEqual(code, 1)
        self.assertIn("nie jest user-owned", err)

    def test_create_approve_apply_roundtrip(self) -> None:
        code, out, err = self.create()
        self.assertEqual(code, 0, err)
        pid = self.pid(out)

        code, _, err = self.fx.run_tool(
            "proposal.py", "approve", pid, "--ref", "T-20260101-001"
        )
        self.assertEqual(code, 0, err)
        code, _, err = self.fx.run_tool("proposal.py", "apply", pid)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.target.read_text(encoding="utf-8"), "# DIRECTIVES\n- nowa treść\n")

    def test_apply_requires_approval(self) -> None:
        _, out, _ = self.create()
        pid = self.pid(out)
        code, _, err = self.fx.run_tool("proposal.py", "apply", pid)
        self.assertEqual(code, 1)
        self.assertIn("apply tylko po zgodzie", err)

    def test_apply_refuses_when_target_changed(self) -> None:
        _, out, _ = self.create()
        pid = self.pid(out)
        self.fx.run_tool("proposal.py", "approve", pid, "--ref", "T-20260101-001")
        self.target.write_text("# DIRECTIVES\n- user zmienił\n", encoding="utf-8")

        code, _, err = self.fx.run_tool("proposal.py", "apply", pid)

        self.assertEqual(code, 1)
        self.assertIn("zmienił się", err)
        self.assertEqual(self.target.read_text(encoding="utf-8"), "# DIRECTIVES\n- user zmienił\n")

    def test_approve_requires_existing_transcript_ref(self) -> None:
        _, out, _ = self.create()
        pid = self.pid(out)
        code, _, err = self.fx.run_tool(
            "proposal.py", "approve", pid, "--ref", "T-20260101-999"
        )
        self.assertEqual(code, 1)
        self.assertIn("nie istnieje", err)

    def test_library_prefix_can_create_new_file(self) -> None:
        code, out, err = self.create(target="library/0xSCADA/nowy.md", content="# wiedza\n")
        self.assertEqual(code, 0, err)
        pid = self.pid(out)
        self.fx.run_tool("proposal.py", "approve", pid, "--ref", "T-20260101-001")

        code, _, err = self.fx.run_tool("proposal.py", "apply", pid)

        self.assertEqual(code, 0, err)
        self.assertTrue((self.fx.root / "library/0xSCADA/nowy.md").exists())

    def test_rejected_proposal_cannot_be_applied(self) -> None:
        _, out, _ = self.create()
        pid = self.pid(out)
        self.fx.run_tool("proposal.py", "reject", pid, "--reason", "nie teraz")

        code, _, err = self.fx.run_tool("proposal.py", "apply", pid)

        self.assertEqual(code, 1)
        self.assertIn("apply tylko po zgodzie", err)

    def test_show_diff_contains_both_sides(self) -> None:
        _, out, _ = self.create()
        pid = self.pid(out)

        code, out, err = self.fx.run_tool("proposal.py", "show", pid, "--diff")

        self.assertEqual(code, 0, err)
        self.assertIn("stara treść", out)
        self.assertIn("nowa treść", out)

    def test_apply_refuses_content_changed_after_approval(self) -> None:
        _, out, _ = self.create()
        pid = self.pid(out)
        self.fx.run_tool("proposal.py", "approve", pid, "--ref", "T-20260101-001")
        path = self.fx.root / "ops/proposals" / f"{pid}.yaml"
        path.write_text(
            path.read_text(encoding="utf-8").replace("nowa treść", "podmieniona treść"),
            encoding="utf-8",
        )

        code, _, err = self.fx.run_tool("proposal.py", "apply", pid)

        self.assertEqual(code, 1)
        self.assertIn("zmieniła się po zgodzie", err)
        self.assertNotIn("podmieniona treść", self.target.read_text(encoding="utf-8"))

    def test_create_rejects_parent_traversal(self) -> None:
        code, _, err = self.create(target="../poza.txt")
        self.assertEqual(code, 1)
        self.assertIn("bez '..'", err)

    def test_create_rejects_absolute_target(self) -> None:
        code, _, err = self.create(target="/etc/passwd")
        self.assertEqual(code, 1)
        self.assertIn("względną", err)

    def test_apply_rejects_target_tampered_after_approval(self) -> None:
        _, out, _ = self.create()
        pid = self.pid(out)
        self.fx.run_tool("proposal.py", "approve", pid, "--ref", "T-20260101-001")
        path = self.fx.root / "ops/proposals" / f"{pid}.yaml"
        path.write_text(
            path.read_text(encoding="utf-8").replace(
                "target: ops/DIRECTIVES.md", "target: ../escaped-0017.txt"
            ),
            encoding="utf-8",
        )

        code, _, err = self.fx.run_tool("proposal.py", "apply", pid)

        self.assertEqual(code, 1)
        self.assertIn("bez '..'", err)
        self.assertFalse((self.fx.root.parent / "escaped-0017.txt").exists())

    def test_apply_twice_fails(self) -> None:
        _, out, _ = self.create()
        pid = self.pid(out)
        self.fx.run_tool("proposal.py", "approve", pid, "--ref", "T-20260101-001")
        self.fx.run_tool("proposal.py", "apply", pid)

        code, _, err = self.fx.run_tool("proposal.py", "apply", pid)

        self.assertEqual(code, 1)
        self.assertIn("apply tylko po zgodzie", err)

    def test_approve_rejects_bad_ref_format(self) -> None:
        _, out, _ = self.create()
        pid = self.pid(out)
        code, _, err = self.fx.run_tool("proposal.py", "approve", pid, "--ref", "not-a-ref")
        self.assertEqual(code, 1)
        self.assertIn("T-YYYYMMDD-NNN", err)

    def test_reject_requires_draft(self) -> None:
        _, out, _ = self.create()
        pid = self.pid(out)
        self.fx.run_tool("proposal.py", "approve", pid, "--ref", "T-20260101-001")

        code, _, err = self.fx.run_tool("proposal.py", "reject", pid, "--reason", "x")

        self.assertEqual(code, 1)
        self.assertIn("reject tylko dla draft", err)


if __name__ == "__main__":
    unittest.main()
