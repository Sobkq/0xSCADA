"""Testy bootstrap: modele, hooki, INTENT/M1, dry-run i brak częściowego zapisu."""
from __future__ import annotations

import json
import sys
import unittest

from helpers import Fixture, base_repo

POLICY = """defaults:
  provider_model: "<provider>/<model>"
  compaction_model: "<provider>/<model>"
roles:
  main:        { provider_model: "<provider>/<model>", fallback: [] }
  worker:      { provider_model: "<provider>/<model>", fallback: [] }
  compaction:  { provider_model: "<provider>/<model>", fallback: [] }
"""

CONFIG = """{
  "agents": {
    "main": { "model": "old/model" },
    "worker": { "model": "old/model" },
    "compaction": { "model": "old/model" }
  }
}
"""

MODELS = {"main": "prov/main", "worker": "prov/fast", "compaction": "prov/comp"}


class Bootstrap(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()
        self.fx.write("opencode.jsonc", CONFIG)
        self.fx.write("ops/models-policy.yaml", POLICY)

    def tearDown(self) -> None:
        self.fx.close()

    def answers(self, data: dict) -> None:
        self.fx.write("answers.json", json.dumps(data))

    def policy(self) -> str:
        return (self.fx.root / "ops/models-policy.yaml").read_text(encoding="utf-8")

    def config(self) -> str:
        return (self.fx.root / "opencode.jsonc").read_text(encoding="utf-8")

    def test_dry_run_makes_no_writes(self) -> None:
        self.answers({"models": MODELS})
        code, out, err = self.fx.run_tool("bootstrap.py", "--answers", "answers.json", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertIn("dry-run", out)
        self.assertIn("<provider>/<model>", self.policy())
        self.assertIn("old/model", self.config())

    def test_fills_models_in_policy_and_config(self) -> None:
        self.answers({"models": MODELS})
        code, out, err = self.fx.run_tool("bootstrap.py", "--answers", "answers.json")
        self.assertEqual(code, 0, out + err)
        policy = self.policy()
        self.assertNotIn("<provider>/<model>", policy)
        self.assertIn('main:        { provider_model: "prov/main"', policy)
        self.assertIn('compaction_model: "prov/comp"', policy)
        config = self.config()
        self.assertIn('"main": { "model": "prov/main" }', config)
        self.assertIn('"worker": { "model": "prov/fast" }', config)

    def test_worker_pool_is_not_auto_filled(self) -> None:
        self.fx.write(
            "ops/models-policy.yaml",
            POLICY
            + "worker_pool:\n  provider_allowlist: [<provider>]\n  models:\n"
            + '    - provider_model: "<provider>/<model>"\n      description: "<opis od usera>"\n',
        )
        self.answers({"models": MODELS})
        code, out, err = self.fx.run_tool("bootstrap.py", "--answers", "answers.json")
        self.assertEqual(code, 0, out + err)
        pool = self.policy().split("worker_pool:", 1)[1]
        self.assertIn('provider_model: "<provider>/<model>"', pool)

    def test_installs_hooks(self) -> None:
        self.answers({"install_hooks": True})
        code, _, err = self.fx.run_tool("bootstrap.py", "--answers", "answers.json")
        self.assertEqual(code, 0, err)
        hooks = self.fx.git("config", "--get", "core.hooksPath")
        self.assertTrue(hooks.replace("\\", "/").endswith("tools/hooks"), hooks)

    def test_bad_model_writes_nothing(self) -> None:
        self.answers({"models": {"main": "bad model"}})
        code, _, err = self.fx.run_tool("bootstrap.py", "--answers", "answers.json")
        self.assertEqual(code, 1)
        self.assertIn("nie wyglada", err)
        self.assertIn("<provider>/<model>", self.policy())
        self.assertIn("old/model", self.config())

    def test_existing_intent_not_overwritten_without_force(self) -> None:
        before = (self.fx.root / "ops/INTENT.md").read_text(encoding="utf-8")
        self.answers({"intent": {"goal": "Nowy cel", "ref": "T-20260101-001"}})
        code, out, err = self.fx.run_tool("bootstrap.py", "--answers", "answers.json")
        self.assertEqual(code, 0, err)
        self.assertIn("pomijam", out)
        self.assertEqual((self.fx.root / "ops/INTENT.md").read_text(encoding="utf-8"), before)

    def test_creates_intent_and_milestone(self) -> None:
        self.fx = Fixture()
        self.fx.write("ops/PLAN.md", "# PLAN\n\n## Etapy\n- **E1** Testowy etap — intent_refs: [I-001]\n")
        self.fx.write("work/transcript/2026-01-01.md", "## T-20260101-001\n\nzatwierdzam\n")
        self.answers(
            {
                "intent": {"goal": "Zbudować mały CLI", "ref": "T-20260101-001"},
                "milestone": {"title": "Fundament", "done_when": "testy zielone"},
            }
        )
        code, out, err = self.fx.run_tool("bootstrap.py", "--answers", "answers.json")
        self.assertEqual(code, 0, out + err)
        intent = (self.fx.root / "ops/INTENT.md").read_text(encoding="utf-8")
        self.assertIn("Zbudować mały CLI", intent)
        self.assertIn("src: T-20260101-001", intent)
        roadmap = (self.fx.root / "ops/ROADMAP.yaml").read_text(encoding="utf-8")
        self.assertIn('title: "Fundament"', roadmap)
        self.assertEqual(self.fx.run_tool("lint.py", "intent")[0], 0)
        self.assertEqual(self.fx.run_tool("lint.py", "milestone")[0], 0)

    def test_values_with_colon_stay_valid_yaml(self) -> None:
        self.fx = Fixture()
        self.fx.write("ops/PLAN.md", "# PLAN\n\n## Etapy\n- **E1** Testowy etap — intent_refs: [I-001]\n")
        self.fx.write("work/transcript/2026-01-01.md", "## T-20260101-001\n\nzatwierdzam\n")
        self.answers(
            {
                "intent": {"goal": "Cel: parser i GUI", "ref": "T-20260101-001"},
                "milestone": {"title": "M1: test", "done_when": "testy: zielone"},
            }
        )
        code, out, err = self.fx.run_tool("bootstrap.py", "--answers", "answers.json")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.fx.run_tool("lint.py", "milestone")[0], 0)

    def test_unknown_ref_writes_nothing(self) -> None:
        self.fx = Fixture()
        self.fx.write("ops/PLAN.md", "# PLAN\n\n## Etapy\n- **E1** Testowy etap — intent_refs: [I-001]\n")
        self.fx.write("opencode.jsonc", CONFIG)
        self.fx.write("ops/models-policy.yaml", POLICY)
        self.answers(
            {
                "models": MODELS,
                "intent": {"goal": "Cel", "ref": "T-20990101-001"},
            }
        )
        code, _, err = self.fx.run_tool("bootstrap.py", "--answers", "answers.json")
        self.assertEqual(code, 1)
        self.assertIn("nie istnieje w work/transcript", err)
        self.assertFalse((self.fx.root / "ops/INTENT.md").exists())
        self.assertIn("<provider>/<model>", self.policy())


if __name__ == "__main__":
    unittest.main()
