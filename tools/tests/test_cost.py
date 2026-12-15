"""Testy ledgera kosztów."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from helpers import TOOLS

sys.path.insert(0, str(TOOLS))

import cost  # noqa: E402


class CostTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="stock-cost-")
        self.path = Path(self.tmp.name) / "costs.jsonl"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_append_and_summary(self) -> None:
        cost.append_cost("probe", "a/b", tokens_out=10, cost=0.5, path=self.path)
        cost.append_cost("session", "a/b", cost=0.25, path=self.path)
        records = cost.read_costs(self.path)
        self.assertEqual(len(records), 2)
        data = cost.summarize(records, day="2000-01-01")
        self.assertEqual(data["cost_total"], 0.75)
        self.assertEqual(data["by_model"]["a/b"]["count"], 2)
        self.assertIsNone(data["today_cost"])

    def test_invalid_source(self) -> None:
        with self.assertRaises(ValueError):
            cost.append_cost("bogus", "a/b", path=self.path)

    def test_negative_cost(self) -> None:
        with self.assertRaises(ValueError):
            cost.append_cost("probe", "a/b", cost=-1, path=self.path)

    def test_unknown_cost_allowed(self) -> None:
        cost.append_cost("probe", "a/b", cost=None, path=self.path)
        data = cost.summarize(cost.read_costs(self.path))
        self.assertIsNone(data["cost_total"])
        self.assertEqual(data["cost_unknown"], 1)

    def test_read_skips_invalid_lines(self) -> None:
        self.path.write_text(
            '{"ts":"2026-01-01T00:00:00Z","source":"probe","model":"a/b","cost":0.1}\nnot json\n',
            encoding="utf-8",
        )
        self.assertEqual(len(cost.read_costs(self.path)), 1)


if __name__ == "__main__":
    unittest.main()
