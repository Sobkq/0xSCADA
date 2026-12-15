"""Testy activity: metryki sesji (kroki, kontekst, tier)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from helpers import TOOLS

sys.path.insert(0, str(TOOLS))

import activity  # noqa: E402


class ActivityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="stock-activity-")
        self.path = Path(self.tmp.name) / "activity.jsonl"
        self.patch = mock.patch.object(activity, "ACTIVITY", self.path)
        self.patch.start()

    def tearDown(self) -> None:
        self.patch.stop()
        self.tmp.cleanup()

    def test_write_metrics_and_touch_preserves(self) -> None:
        code = activity.main(
            ["write", "--session", "s1", "--role", "main", "--model", "a/b",
             "--steps", "12", "--context-percent", "55", "--tier", "deep"]
        )
        self.assertEqual(code, 0)
        code = activity.main(["touch", "--session", "s1", "--steps", "13"])
        self.assertEqual(code, 0)
        lines = [json.loads(ln) for ln in self.path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(lines[0]["steps"], 12)
        self.assertEqual(lines[0]["context_percent"], 55)
        self.assertEqual(lines[0]["tier"], "deep")
        self.assertEqual(lines[-1]["steps"], 13)
        self.assertEqual(lines[-1]["context_percent"], 55)


if __name__ == "__main__":
    unittest.main()
