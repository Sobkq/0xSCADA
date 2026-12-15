"""Testy append-only event logu."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import TOOLS

sys.path.insert(0, str(TOOLS))

import event  # noqa: E402


class EventTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="stock-event-")
        self.path = Path(self.tmp.name) / "events.jsonl"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_append_and_read(self) -> None:
        rec = event.append_event(
            "decision", "user", {"intent": "I-003"}, {"summary": "x"}, ["work/transcript/T-1.md"], path=self.path
        )
        self.assertEqual(rec["type"], "decision")
        events = event.read_events(self.path)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["refs"]["intent"], "I-003")

    def test_invalid_type_rejected(self) -> None:
        with self.assertRaises(ValueError):
            event.append_event("bogus", "user", path=self.path)

    def test_missing_actor_rejected(self) -> None:
        with self.assertRaises(ValueError):
            event.append_event("note", "  ", path=self.path)

    def test_validate_bad_ts(self) -> None:
        errors = event.validate_event({"ts": "nie-data", "type": "note", "actor": "user"})
        self.assertTrue(any("ts" in e for e in errors))

    def test_read_skips_invalid_lines(self) -> None:
        self.path.write_text(
            json.dumps({"ts": "2026-01-01T00:00:00Z", "type": "note", "actor": "user", "refs": {}, "data": {}, "evidence": []})
            + "\nnot json\n",
            encoding="utf-8",
        )
        self.assertEqual(len(event.read_events(self.path)), 1)

    def test_append_is_append_only(self) -> None:
        event.append_event("note", "user", data={"n": "1"}, path=self.path)
        event.append_event("note", "user", data={"n": "2"}, path=self.path)
        lines = self.path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)
        self.assertEqual(json.loads(lines[0])["data"]["n"], "1")


if __name__ == "__main__":
    unittest.main()
