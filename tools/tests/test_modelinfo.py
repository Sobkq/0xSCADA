"""Testy wspólnego modułu ról/modeli."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import TOOLS

sys.path.insert(0, str(TOOLS))

from lib import modelinfo as mi  # noqa: E402


class ModelInfoTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="stock-modelinfo-")
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_roles_order(self) -> None:
        self.assertEqual(mi.ROLES[0], "compaction")
        self.assertEqual(mi.ROLES[1], "main")
        self.assertIn("worker", mi.ROLES)

    def test_load_role_models(self) -> None:
        path = self.write("opencode.jsonc", '{"agents":{"main":{"model":"a/b"},"scribe":{"model":"c/d"}}}')
        data = mi.load_role_models(path)
        self.assertEqual(data["main"], "a/b")
        self.assertEqual(data["scribe"], "c/d")
        self.assertIsNone(data["worker"])

    def test_fallbacks_for_role(self) -> None:
        roles = {
            "main": {"fallback": [{"provider_model": "a/b"}, "c/d"]},
            "worker": {"fallback": []},
        }
        self.assertEqual(mi.fallbacks_for_role(roles, "main"), ["a/b", "c/d"])
        self.assertEqual(mi.fallbacks_for_role(roles, "worker"), [])
        self.assertEqual(mi.fallbacks_for_role(roles, "nie-ma"), [])

    def test_worker_pool(self) -> None:
        path = self.write("ops/models-policy.yaml", """
worker_pool:
  provider_allowlist: [opencode-go]
  models:
    - provider_model: "opencode-go/a-b"
      description: "szybki \\"test\\""
rotation:
  enabled: false
""")
        pool = mi.load_worker_pool(path)
        self.assertEqual(pool["provider_allowlist"], ["opencode-go"])
        self.assertEqual(pool["models"], [{"provider_model": "opencode-go/a-b", "description": 'szybki "test"'}])

    def test_watch_whitelist(self) -> None:
        path = self.write("ops/models-watch-whitelist.yaml", """
enabled: true
allow_unlisted: false
models:
  - a/b
  - c/d
""")
        data = mi.load_watch_whitelist(path, self.root)
        self.assertTrue(data["enabled"])
        self.assertFalse(data["allow_unlisted"])
        self.assertEqual(data["models"], ["a/b", "c/d"])
        self.assertEqual(data["path"], "ops/models-watch-whitelist.yaml")

    def test_activity_summary_latest_wins(self) -> None:
        path = self.write("work/state/activity.jsonl", "\n".join([
            json.dumps({"session_id": "s1", "state": "running", "model": "a/b", "steps": 1}),
            json.dumps({"session_id": "s1", "state": "hung", "model": "a/b", "steps": 5}),
            json.dumps({"session_id": "s2", "state": "done", "model": "c/d"}),
        ]) + "\n")
        data = mi.load_activity_summary(path)
        self.assertTrue(data["exists"])
        self.assertEqual(data["counts"]["hung"], 1)
        self.assertEqual(data["counts"]["done"], 1)
        s1 = [s for s in data["sessions"] if s["session_id"] == "s1"][0]
        self.assertEqual(s1["steps"], 5)

    def test_context_profiles(self) -> None:
        path = self.write("ops/models/context-profiles.json", '{"defaults":{"soft_percent":50},"per_model":{}}')
        data = mi.load_context_profiles(path)
        self.assertEqual(data["defaults"]["soft_percent"], 50)

    def test_context_profiles_bad_json_is_empty(self) -> None:
        path = self.write("ops/models/context-profiles.json", "{broken")
        self.assertEqual(mi.load_context_profiles(path), {})


if __name__ == "__main__":
    unittest.main()
