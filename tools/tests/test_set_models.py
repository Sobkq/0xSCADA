"""Testy set-models: mutacja tylko wybranej roli, walidacja, zapis przez CLI."""
from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import TOOLS

sys.path.insert(0, str(TOOLS))

_spec = importlib.util.spec_from_file_location("set_models", TOOLS / "set-models.py")
sm = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(sm)

CONFIG_TEXT = """{
  "agents": {
    "main": { "model": "a/b" },
    "worker": { "model": "a/b" }
  }
}
"""

POOL_TEXT = """enabled: false
worker_pool:
  provider_allowlist: [opencode-go]
  models:
    - provider_model: "opencode-go/a"
      description: "opis a"
rotation:
  enabled: false
"""


class Unit(unittest.TestCase):
    def test_changes_only_selected_role(self) -> None:
        new = sm.set_model(CONFIG_TEXT, "main", "x/y")
        self.assertIn('"main": { "model": "x/y" }', new)
        self.assertIn('"worker": { "model": "a/b" }', new)

    def test_unknown_role_fails_without_change(self) -> None:
        with self.assertRaises(SystemExit):
            sm.set_model(CONFIG_TEXT, "hacker", "x/y")

    def test_missing_role_block_fails(self) -> None:
        with self.assertRaises(SystemExit):
            sm.set_model(CONFIG_TEXT, "reviewer", "x/y")

    def test_rejects_quote_in_model(self) -> None:
        with self.assertRaises(SystemExit):
            sm.set_model(CONFIG_TEXT, "main", 'x/"y')


class Cli(unittest.TestCase):
    def test_set_writes_config(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            config = Path(d) / "opencode.jsonc"
            config.write_text(CONFIG_TEXT, encoding="utf-8")
            old = sm.CONFIG
            sm.CONFIG = config
            try:
                code = sm.main(["set-models", "--set", "main", "x/y"])
            finally:
                sm.CONFIG = old
            self.assertEqual(code, 0)
            text = config.read_text(encoding="utf-8")
            self.assertIn('"main": { "model": "x/y" }', text)
            self.assertIn('"worker": { "model": "a/b" }', text)


class Pool(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.policy = Path(self.tmp.name) / "models-policy.yaml"
        self.policy.write_text(POOL_TEXT, encoding="utf-8")
        self.old = sm.POLICY
        sm.POLICY = self.policy

    def tearDown(self) -> None:
        sm.POLICY = self.old
        self.tmp.cleanup()

    def models(self) -> list[str]:
        return [e["provider_model"] for e in sm.modelinfo.load_worker_pool(self.policy)["models"]]

    def test_add_desc_remove(self) -> None:
        self.assertEqual(sm.main(["set-models", "--pool-add", "opencode-go/b", "opis b"]), 0)
        self.assertEqual(self.models(), ["opencode-go/a", "opencode-go/b"])
        self.assertEqual(sm.main(["set-models", "--pool-desc", "opencode-go/b", "nowy opis"]), 0)
        pool = sm.modelinfo.load_worker_pool(self.policy)
        self.assertEqual(pool["models"][1]["description"], "nowy opis")
        self.assertEqual(sm.main(["set-models", "--pool-remove", "opencode-go/a"]), 0)
        self.assertEqual(self.models(), ["opencode-go/b"])
        self.assertIn("rotation:", self.policy.read_text(encoding="utf-8"))

    def test_rejects_provider_outside_allowlist(self) -> None:
        with self.assertRaises(SystemExit):
            sm.main(["set-models", "--pool-add", "other/c", "x"])

    def test_rejects_duplicate(self) -> None:
        with self.assertRaises(SystemExit):
            sm.main(["set-models", "--pool-add", "opencode-go/a", "x"])


if __name__ == "__main__":
    unittest.main()
