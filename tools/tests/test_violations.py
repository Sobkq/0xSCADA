"""Testy tools/violations: rozwiązanie przenosi wpis do archiwum z powodem, nie kasuje."""
from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import TOOLS

sys.path.insert(0, str(TOOLS))

_spec = importlib.util.spec_from_file_location("violations", TOOLS / "violations.py")
vi = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(vi)

ENTRIES = [
    "2026-12-10T01:09:41Z main task_not_ready task/0007-e5-current-focus",
    "2026-12-11T00:51:18Z main push_from_task task/9999-hook-dry-run",
]


class Violations(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.active = root / "violations.log"
        self.archive = root / "violations-archive.log"
        self.active.write_text("\n".join(ENTRIES) + "\n", encoding="utf-8")
        self.old = (vi.ACTIVE, vi.ARCHIVE)
        vi.ACTIVE, vi.ARCHIVE = self.active, self.archive

    def tearDown(self) -> None:
        vi.ACTIVE, vi.ARCHIVE = self.old
        self.tmp.cleanup()

    def test_resolve_moves_entry_to_archive_with_reason(self) -> None:
        self.assertEqual(vi.main(["violations", "resolve", "2", "--reason", "celowy dry-run"]), 0)
        self.assertEqual(self.active.read_text(encoding="utf-8").splitlines(), [ENTRIES[0]])
        archive = self.archive.read_text(encoding="utf-8")
        self.assertIn("celowy dry-run", archive)
        self.assertIn(ENTRIES[1], archive)

    def test_resolve_all_clears_active(self) -> None:
        self.assertEqual(vi.main(["violations", "resolve", "--all", "--reason", "porządki"]), 0)
        self.assertEqual(self.active.read_text(encoding="utf-8"), "")

    def test_multiline_entry_is_one_item(self) -> None:
        self.active.write_text(ENTRIES[0] + "\nfileA\nfileB\n" + ENTRIES[1] + "\n", encoding="utf-8")
        self.assertEqual(vi.main(["violations", "resolve", "1", "--reason", "x"]), 0)
        self.assertEqual(self.active.read_text(encoding="utf-8").splitlines(), [ENTRIES[1]])
        self.assertIn("fileA", self.archive.read_text(encoding="utf-8"))

    def test_bad_index_fails_without_change(self) -> None:
        with self.assertRaises(SystemExit):
            vi.main(["violations", "resolve", "9", "--reason", "x"])
        self.assertEqual(len(self.active.read_text(encoding="utf-8").splitlines()), 2)

    def test_reason_required(self) -> None:
        with self.assertRaises(SystemExit):
            vi.main(["violations", "resolve", "1"])


if __name__ == "__main__":
    unittest.main()
