"""Testy agregatora Wizji (tools/vision.py). Zero LLM."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

from helpers import TOOLS, base_repo, task_text

sys.path.insert(0, str(TOOLS))

import vision  # noqa: E402

BRIEF = """
---
id: BRIEF-0001
status: approved
owner: user
approved: 2026-01-01 + T-20260101-001
updated: 2026-01-01
---
# APPLICATION BRIEF v1

## 3. Must-have
- M-01 logowanie
- M-02 eksport

## 5. Non-goals
- mobile

## 10. Punkty rozszerzeń
- X-01 nowy widok → ViewRegistry → status: needs-spike
"""


def handoff(htype: str = "task", hid: str = "0001", sha: str = "abc1234", updated: str = "2026-01-01") -> str:
    return f"""---
id: "{hid}"
type: {htype}
status: final
owner: worker-fast
mode: work
milestone: M1
stream: "0001"
intent_refs: [I-001]
sha: {sha}
model_used: a/b
docs_status: n/a
updated: {updated}
---
## Zrobione
## Zweryfikowane
## Założone, niezweryfikowane
## Decyzje
## Nie zrobione
## Ślepe uliczki
## Następny krok
## Pytania
## Dla skryby
"""


def review(stream: str = "0001", reviewed_sha: str = "abc1234", verdict: str = "pass") -> str:
    return f"""---
id: "0001"
type: review
stream: "{stream}"
verdict: {verdict}
reviewed_sha: {reviewed_sha}
status: final
updated: 2026-01-01
---
# Review
"""


class VisionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = base_repo()

    def tearDown(self) -> None:
        self.fx.close()

    def build(self) -> dict:
        return vision.build_vision(self.fx.root)

    def test_missing_brief_is_low_confidence(self) -> None:
        data = self.build()
        self.assertFalse(data["brief"]["exists"])
        self.assertEqual(data["confidence"]["level"], "low")

    def test_brief_parsed(self) -> None:
        self.fx.write("ops/intent/APPLICATION_BRIEF.md", BRIEF)
        data = self.build()
        self.assertEqual([m["id"] for m in data["brief"]["must_have"]], ["M-01", "M-02"])
        self.assertEqual(data["brief"]["extension_points"][0]["status"], "needs-spike")
        self.assertEqual(data["brief"]["non_goals"], ["mobile"])
        self.assertEqual([m["id"] for m in data["intent"]["must_have"]], ["M-01", "M-02"])
        self.assertEqual(data["intent"]["must_have"][0]["status"], "unreferenced")

    def test_yaml_dates_are_json_safe(self) -> None:
        self.fx.write("ops/intent/APPLICATION_BRIEF.md", """
---
id: BRIEF-0001
status: approved
approved: 2026-01-01
updated: 2026-01-01
---
# Brief
""")
        data = self.build()
        self.assertIsInstance(data["brief"]["approved"], str)
        json.dumps(data)  # nie rzuca TypeError na datetime.date

    def test_done_without_handoff_conflict(self) -> None:
        self.fx.write("ops/intent/APPLICATION_BRIEF.md", BRIEF)
        self.fx.write("work/tasks/0001-a.md", task_text(status="done"))
        data = self.build()
        kinds = [c["kind"] for c in data["conflicts"]]
        self.assertIn("done-without-handoff", kinds)

    def test_handoff_covers_intent(self) -> None:
        self.fx.write("work/tasks/0001-a.md", task_text())
        self.fx.write("work/handoffs/0001-a.md", handoff())
        data = self.build()
        clause = [c for c in data["intent"]["clauses"] if c["id"] == "I-001"][0]
        self.assertEqual(clause["status"], "covered")

    def test_stale_review(self) -> None:
        self.fx.write("work/handoffs/stream-0001-a.md", handoff("stream", "0001", "abc1234"))
        self.fx.write("work/reviews/stream-0001-a.md", review(reviewed_sha="def5678"))
        data = self.build()
        kinds = [c["kind"] for c in data["conflicts"]]
        self.assertIn("stale-review", kinds)

    def test_invalid_handoff_sha(self) -> None:
        self.fx.write("work/tasks/0001-a.md", task_text())
        self.fx.write("work/handoffs/0001-a.md", handoff(sha="(current head)"))
        data = self.build()
        kinds = [c["kind"] for c in data["conflicts"]]
        self.assertIn("invalid-handoff-sha", kinds)

    def test_uncovered_must_have_risk(self) -> None:
        self.fx.write("ops/intent/APPLICATION_BRIEF.md", BRIEF)
        data = self.build()
        kinds = [r["kind"] for r in data["risks"]]
        self.assertIn("uncovered-must-have", kinds)

    def test_models_roles_and_profile(self) -> None:
        self.fx.write("opencode.jsonc", '{"agents": {"main": {"model": "a/b"}}}')
        self.fx.write("ops/models-policy.yaml", """
roles:
  main:
    provider_model: "a/b"
    fallback:
      - provider_model: "c/d"
""")
        self.fx.write("ops/models/context-profiles.json", """
{
  "defaults": {"behavior": "unknown", "soft_percent": 50, "hard_percent": 70, "max_steps": 40, "min_steps_before_soft": 10},
  "behaviors": {"stable": {"soft_percent": 60, "hard_percent": 80, "max_steps": 60}},
  "per_model": {"a/b": {"behavior": "stable", "soft_percent": 65}},
  "per_tier": {}
}
""")
        self.fx.write("work/state/activity.jsonl",
                      '{"session_id":"s1","state":"running"}\n{"session_id":"s2","state":"hung"}\n')
        data = self.build()
        main = [r for r in data["models"]["roles"] if r["role"] == "main"][0]
        self.assertEqual(main["model"], "a/b")
        self.assertEqual(main["fallbacks"], ["c/d"])
        self.assertEqual(main["context_profile"]["soft_percent"], 65)
        self.assertEqual(data["models"]["activity"]["counts"]["hung"], 1)

    def test_interpretation_parsed_and_latest_wins(self) -> None:
        self.fx.write("work/interpretations/INT-0001.md", """
---
id: INT-0001
type: interpretation
status: draft
model_used: a/b
updated: 2026-01-01
---
## Moje rozumienie
- Cel: X
## Klauzule
- M-01: stare rozumienie
""")
        self.fx.write("work/interpretations/INT-0002.md", """
---
id: INT-0002
type: interpretation
status: approved
model_used: c/d
updated: 2026-01-02
---
## Klauzule
- M-01: nowe rozumienie
""")
        data = self.build()
        self.assertTrue(data["interpretation"]["exists"])
        self.assertEqual(data["interpretation"]["id"], "INT-0002")
        self.assertEqual(data["interpretation"]["clauses"]["M-01"], "nowe rozumienie")

    def test_cost_ledger_today(self) -> None:
        from datetime import datetime, timezone

        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.fx.write(
            "work/costs/costs.jsonl",
            json.dumps({"ts": ts, "source": "probe", "model": "a/b", "cost": 0.5}) + "\n",
        )
        data = self.build()
        self.assertEqual(data["models"]["cost_today"], 0.5)

    def test_high_unverified_assumption_risk(self) -> None:
        self.fx.write("ops/intent/ASSUMPTIONS.yaml", """
- id: A-001
  text: SQLite wystarczy
  status: unverified
  impact: high
""")
        data = self.build()
        kinds = [r["kind"] for r in data["risks"]]
        self.assertIn("high-unverified-assumption", kinds)


if __name__ == "__main__":
    unittest.main()
