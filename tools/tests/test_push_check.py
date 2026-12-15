"""Testy push-check: klasyfikacja i realny stan repo (synced / ahead / behind / brak remote)."""
from __future__ import annotations

import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import TOOLS, base_repo

sys.path.insert(0, str(TOOLS))

_spec = importlib.util.spec_from_file_location("push_check", TOOLS / "push-check.py")
pc = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(pc)


class Classify(unittest.TestCase):
    def test_classify(self) -> None:
        self.assertEqual(pc.classify(0, 0), 0)
        self.assertEqual(pc.classify(2, 0), 3)
        self.assertEqual(pc.classify(0, 1), 4)
        self.assertEqual(pc.classify(1, 2), 4)

    def test_parse_counts(self) -> None:
        self.assertEqual(pc.parse_counts("3\t5"), (3, 5))
        self.assertEqual(pc.parse_counts("smieci"), (0, 0))


class RealRepo(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()
        self.remote_tmp = tempfile.TemporaryDirectory()
        self.bare = Path(self.remote_tmp.name) / "remote.git"
        subprocess.run(["git", "init", "--bare", str(self.bare)], check=True, capture_output=True)
        self.fx.git("remote", "add", "origin", str(self.bare))
        self.branch = self.fx.git("rev-parse", "--abbrev-ref", "HEAD")
        self.fx.git("push", "-u", "origin", self.branch)

    def tearDown(self) -> None:
        self.fx.close()
        self.remote_tmp.cleanup()

    def test_synced_then_ahead(self) -> None:
        code, out, _ = self.fx.run_tool("push-check.py")
        self.assertEqual(code, 0, out)
        self.fx.write("notes.txt", "zmiana")
        self.fx.commit("local change")
        code, out, _ = self.fx.run_tool("push-check.py")
        self.assertEqual(code, 3, out)
        self.assertIn("ANKIETA", out)
        code, out, _ = self.fx.run_tool("push-check.py", "--json")
        self.assertEqual(code, 3)
        self.assertIn('"ahead": 1', out)

    def test_behind_is_attention(self) -> None:
        clone = Path(self.remote_tmp.name) / "clone"
        subprocess.run(["git", "clone", str(self.bare), str(clone)], check=True, capture_output=True)
        subprocess.run(
            ["git", "checkout", "-B", self.branch, f"origin/{self.branch}"],
            cwd=clone, check=True, capture_output=True,
        )
        (clone / "from-remote.txt").write_text("x", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=clone, check=True)
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-q", "-m", "remote change"],
            cwd=clone, check=True,
        )
        subprocess.run(["git", "push", "origin", self.branch], cwd=clone, check=True, capture_output=True)
        self.fx.git("fetch", "origin")
        code, out, _ = self.fx.run_tool("push-check.py")
        self.assertEqual(code, 4, out)


if __name__ == "__main__":
    unittest.main()
