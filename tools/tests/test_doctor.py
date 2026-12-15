"""Testy doctor: JSONC, placeholdery, exit code i fixture repo."""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import TOOLS, base_repo

sys.path.insert(0, str(TOOLS))

_spec = importlib.util.spec_from_file_location("doctor", TOOLS / "doctor.py")
doc = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(doc)


class Unit(unittest.TestCase):
    def test_strip_jsonc_keeps_urls_in_strings(self) -> None:
        text = '{\n  // komentarz\n  "url": "https://example.com/a", /* x */\n  "n": 1\n}'
        data = json.loads(doc.strip_jsonc(text))
        self.assertEqual(data["url"], "https://example.com/a")
        self.assertEqual(data["n"], 1)

    def test_placeholder_count(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "policy.yaml"
            path.write_text('<provider>/<model>\na/b\n<provider>/<model>\n', encoding="utf-8")
            self.assertEqual(doc.placeholder_count(path), 2)

    def test_opencode_outside_path_is_ok(self) -> None:
        rep = doc.Report()
        with mock.patch.object(doc.shutil, "which", return_value=None), \
                mock.patch.object(doc.modelinfo, "find_opencode_cli",
                                  return_value=r"C:\x\opencode-cli.exe"), \
                mock.patch.object(doc, "run", return_value=(0, "opencode v2.4.6")):
            doc.check_toolchain(rep)
        row = next(r for r in rep.rows if r[1] == "opencode")
        self.assertEqual(row[0], "OK")
        self.assertIn("poza PATH", row[2])

    def test_opencode_missing_is_warn(self) -> None:
        rep = doc.Report()
        with mock.patch.object(doc.shutil, "which", return_value=None), \
                mock.patch.object(doc.modelinfo, "find_opencode_cli", return_value=None):
            doc.check_toolchain(rep)
        row = next(r for r in rep.rows if r[1] == "opencode")
        self.assertEqual(row[0], "WARN")

    def test_report_exit_code(self) -> None:
        rep = doc.Report()
        rep.warn("x")
        self.assertEqual(rep.fails(), 0)
        rep.fail("y")
        self.assertEqual(rep.fails(), 1)
        self.assertIn("FAIL", rep.render())


class Cli(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()

    def tearDown(self) -> None:
        self.fx.close()

    def test_missing_core_files_fails(self) -> None:
        code, out, _ = self.fx.run_tool("doctor.py")
        self.assertEqual(code, 1)
        self.assertIn("FAIL", out)
        self.assertIn("AGENTS.md", out)

    def test_complete_repo_ok_with_warnings(self) -> None:
        self.fx.write("AGENTS.md", "# AGENTS\n")
        self.fx.write("opencode.jsonc", '{\n  // komentarz\n  "agents": {}\n}\n')
        self.fx.write("tools/lint.py", "")
        self.fx.write(
            "ops/models-policy.yaml",
            'roles:\n  main: { provider_model: "<provider>/<model>" }\n',
        )
        code, out, err = self.fx.run_tool("doctor.py")
        self.assertEqual(code, 0, out + err)
        self.assertIn("WARN placeholdery", out)
        self.assertIn("opencode.jsonc", out)

    def test_broken_jsonc_fails(self) -> None:
        self.fx.write("AGENTS.md", "# AGENTS\n")
        self.fx.write("opencode.jsonc", "{ broken")
        self.fx.write("tools/lint.py", "")
        code, out, _ = self.fx.run_tool("doctor.py")
        self.assertEqual(code, 1)
        self.assertIn("nie parsuje sie", out)


if __name__ == "__main__":
    unittest.main()
