"""Testy test-runnera: tylko komendy z kryteriów, allowlista prefiksów, odrzucanie niebezpiecznych."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

from helpers import TOOLS, Fixture

sys.path.insert(0, str(TOOLS))

_spec = importlib.util.spec_from_file_location("test_runner", TOOLS / "test-runner.py")
tr = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(tr)


class Unit(unittest.TestCase):
    def test_extract_only_checkbox_commands(self) -> None:
        body = """
## Kryteria akceptacji
- [ ] `py -3 tools/lint.py all` przechodzi
- [ ] `py -3 --version` oraz `py -3 tools/tests/run.py` OK
- [x] `git status` informacyjnie
- zwykły tekst `nie-komenda`
"""
        self.assertEqual(
            tr.extract_commands(body),
            ["py -3 tools/lint.py all", "py -3 --version", "py -3 tools/tests/run.py", "git status"],
        )

    def test_reject_reason_allows_safe(self) -> None:
        self.assertIsNone(tr.reject_reason("py -3 tools/lint.py all"))
        self.assertIsNone(tr.reject_reason("pytest tests -q"))

    def test_reject_reason_blocks_dangerous(self) -> None:
        for cmd in (
            "git push origin main",
            "py -3 -c \"print(1)\"",
            "rm -rf build",
            "curl https://example.com",
            "py -3 tools/lint.py all > out.txt",
            "py -3 tools/lint.py all; git push",
            "powershell --command Get-Process",
            "py -3 tools/panel.py",
            "py -3 tools/set-models.py --role main --model a/b",
        ):
            self.assertIsNotNone(tr.reject_reason(cmd), cmd)

    def test_reject_reason_blocks_unknown_prefix(self) -> None:
        self.assertIsNotNone(tr.reject_reason("git status"))


class Cli(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = Fixture()

    def tearDown(self) -> None:
        self.fx.close()

    def write_task(self, criteria: str) -> None:
        self.fx.write("work/tasks/0001-x.md", f"""
---
id: "0001"
slug: x
status: ready
---
# Task
## Kryteria akceptacji
{criteria}
""")

    def test_dry_run(self) -> None:
        self.write_task("- [ ] `py -3 --version` OK\n")
        code, out, err = self.fx.run_tool("test-runner.py", "--file", "work/tasks/0001-x.md", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertIn("OK (dry-run): py -3 --version", out)

    def test_runs_safe_command(self) -> None:
        self.write_task("- [ ] `py -3 --version` OK\n")
        code, out, err = self.fx.run_tool("test-runner.py", "--file", "work/tasks/0001-x.md")
        self.assertEqual(code, 0, err)
        self.assertIn("rc=0", out)

    def test_blocks_dangerous_command(self) -> None:
        self.write_task("- [ ] `git push origin main` zabronione\n")
        code, out, _ = self.fx.run_tool("test-runner.py", "--file", "work/tasks/0001-x.md")
        self.assertEqual(code, 0)  # nie wykonano, ale nie ma porazki wykonania
        self.assertIn("REJECTED", out)
        code, _, _ = self.fx.run_tool("test-runner.py", "--file", "work/tasks/0001-x.md", "--strict")
        self.assertEqual(code, 1)

    def test_blocks_server_entrypoint(self) -> None:
        self.write_task("- [ ] `py -3 tools/panel.py` uruchamia panel\n")
        code, out, _ = self.fx.run_tool("test-runner.py", "--file", "work/tasks/0001-x.md", "--strict")
        self.assertEqual(code, 1)
        self.assertIn("REJECTED", out)
        self.assertIn("entrypoint", out)

    def test_ignores_non_command_backticks(self) -> None:
        self.write_task("- [ ] `textarea` i `API panelu` są opisem, nie komendą\n")
        code, out, err = self.fx.run_tool("test-runner.py", "--file", "work/tasks/0001-x.md", "--strict")
        self.assertEqual(code, 0, err)
        self.assertIn("POMIN: textarea", out)

    def test_standard_suite_without_task(self) -> None:
        code, out, err = self.fx.run_tool("test-runner.py", "--standard", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertIn("OK (dry-run): py -3 tools/tests/run.py", out)
        self.assertIn("OK (dry-run): py -3 tools/lint.py all", out)

    def test_standard_appends_to_task_commands(self) -> None:
        self.write_task("- [ ] `py -3 --version` OK\n")
        code, out, err = self.fx.run_tool(
            "test-runner.py", "--file", "work/tasks/0001-x.md", "--standard", "--dry-run"
        )
        self.assertEqual(code, 0, err)
        self.assertIn("OK (dry-run): py -3 --version", out)
        self.assertIn("OK (dry-run): py -3 tools/tests/run.py", out)


if __name__ == "__main__":
    unittest.main()
