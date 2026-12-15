"""Testy doradcy rotacji per model (progi soft/hard + limit kompaktacji)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))

import rotation  # noqa: E402


def sample() -> dict:
    return {
        "defaults": {"soft_percent": 50, "hard_percent": 70},
        "per_model": {},
    }


class MergeProfile(unittest.TestCase):
    def test_defaults(self) -> None:
        p = rotation.merge_profile(sample(), "a/b")
        self.assertEqual(p["soft_percent"], 50)
        self.assertEqual(p["hard_percent"], 70)

    def test_model_overrides_defaults(self) -> None:
        data = sample()
        data["per_model"]["a/b"] = {"soft_percent": 55, "hard_percent": 75}
        p = rotation.merge_profile(data, "a/b")
        self.assertEqual(p["soft_percent"], 55)
        self.assertEqual(p["hard_percent"], 75)

    def test_legacy_keys_are_ignored(self) -> None:
        data = sample()
        data["per_model"]["a/b"] = {"behavior": "stable", "max_steps": 60}
        p = rotation.merge_profile(data, "a/b")
        self.assertEqual(p["soft_percent"], 50)
        self.assertNotIn("max_steps", p)

    def test_tier_does_not_change_thresholds(self) -> None:
        p = rotation.merge_profile(sample(), "a/b", "deep")
        self.assertEqual(p["soft_percent"], 50)
        self.assertEqual(p["hard_percent"], 70)

    def test_invalid_profile_rejected(self) -> None:
        data = sample()
        data["per_model"]["a/b"] = {"soft_percent": 90, "hard_percent": 80}
        with self.assertRaises(ValueError):
            rotation.merge_profile(data, "a/b")


class Advise(unittest.TestCase):
    def profile(self) -> dict:
        return rotation.merge_profile(sample(), "a/b")

    def test_hard_context_forces_even_without_boundary(self) -> None:
        d = rotation.advise(self.profile(), steps=5, context_percent=95, safe_boundary=False)
        self.assertTrue(d["rotate"])
        self.assertTrue(d["force"])
        self.assertEqual(d["reason"], "hard-context")

    def test_soft_context_waits_for_boundary(self) -> None:
        d = rotation.advise(self.profile(), steps=15, context_percent=55, safe_boundary=False)
        self.assertFalse(d["rotate"])
        self.assertEqual(d["reason"], "soft-context-wait-boundary")
        d = rotation.advise(self.profile(), steps=15, context_percent=55, safe_boundary=True)
        self.assertTrue(d["rotate"])
        self.assertEqual(d["reason"], "soft-context")

    def test_steps_are_reminder_not_limit(self) -> None:
        d = rotation.advise(self.profile(), steps=500, context_percent=None, safe_boundary=True)
        self.assertFalse(d["rotate"])
        self.assertEqual(d["reason"], "below-threshold")

    def test_after_one_compaction_next_soft_limit_rotates(self) -> None:
        d = rotation.advise(self.profile(), steps=10, context_percent=55,
                            safe_boundary=True, compactions=1)
        self.assertTrue(d["rotate"])
        self.assertEqual(d["reason"], "compaction-limit")

    def test_compaction_limit_waits_for_boundary(self) -> None:
        d = rotation.advise(self.profile(), steps=10, context_percent=55,
                            safe_boundary=False, compactions=1)
        self.assertFalse(d["rotate"])
        self.assertEqual(d["reason"], "compaction-limit-wait-boundary")

    def test_max_compactions_override(self) -> None:
        d = rotation.advise(self.profile(), steps=10, context_percent=55,
                            safe_boundary=True, compactions=1, max_compactions=2)
        self.assertTrue(d["rotate"])
        self.assertEqual(d["reason"], "soft-context")

    def test_profile_max_compactions(self) -> None:
        profile = self.profile()
        profile["max_compactions"] = 2
        d = rotation.advise(profile, steps=10, context_percent=55,
                            safe_boundary=True, compactions=1)
        self.assertTrue(d["rotate"])
        self.assertEqual(d["max_compactions"], 2)


class FromActivity(unittest.TestCase):
    def test_latest_record_wins_and_reads_compactions(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "activity.jsonl"
            path.write_text(
                json.dumps({"session_id": "s1", "model": "a/b", "steps": 5,
                            "context_percent": 40, "compactions": 0}) + "\n"
                + json.dumps({"session_id": "s1", "model": "a/b", "steps": 9,
                              "context_percent": 55, "compactions": 1}) + "\n",
                encoding="utf-8",
            )
            decision = rotation.advise_from_activity(sample(), path, "s1", True)
        self.assertTrue(decision["rotate"])
        self.assertEqual(decision["reason"], "compaction-limit")
        self.assertEqual(decision["activity"]["compactions"], 1)

    def test_missing_session_raises(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "activity.jsonl"
            path.write_text("", encoding="utf-8")
            with self.assertRaises(ValueError):
                rotation.advise_from_activity(sample(), path, "nope", True)


class Cli(unittest.TestCase):
    def test_advise_json(self) -> None:
        code = rotation.main(["rotation", "--advise", "--model", "a/b", "--steps", "45", "--safe-boundary"])
        self.assertEqual(code, 0)

    def test_compaction_limit_reason(self) -> None:
        import contextlib
        import io

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = rotation.main(["rotation", "--advise", "--model", "a/b",
                                  "--context-percent", "55", "--compactions", "1",
                                  "--safe-boundary"])
        self.assertEqual(code, 0)
        data = json.loads(buffer.getvalue())
        self.assertEqual(data["reason"], "compaction-limit")


if __name__ == "__main__":
    unittest.main()
