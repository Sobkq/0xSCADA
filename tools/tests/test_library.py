"""Testy library: import bez zmiany treści, INDEX, check, meta."""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import TOOLS

sys.path.insert(0, str(TOOLS))

_spec = importlib.util.spec_from_file_location("library", TOOLS / "library.py")
lb = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(lb)


class Library(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.lib = root / "library"
        self.lib.mkdir()
        self.src = root / "src"
        self.src.mkdir()
        self.old = (lb.LIB, lb.INDEX, lb.META)
        lb.LIB, lb.INDEX, lb.META = self.lib, self.lib / "INDEX.md", self.lib / "meta.yaml"

    def tearDown(self) -> None:
        lb.LIB, lb.INDEX, lb.META = self.old
        self.tmp.cleanup()

    def digest(self, path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def run_tool(self, *args: str) -> int:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return lb.main(["library", *args])

    def test_import_preserves_content_and_indexes(self) -> None:
        a = self.src / "a.md"
        a.write_text("# Tytuł A\n\ntreść", encoding="utf-8")
        b = self.src / "b.txt"
        b.write_text("plain", encoding="utf-8")
        before = {p.name: self.digest(p) for p in (a, b)}
        self.assertEqual(self.run_tool("import", str(self.src), "--group", "g"), 0)
        for name, expected in before.items():
            self.assertEqual(self.digest(self.lib / "g" / name), expected)
        index = (self.lib / "INDEX.md").read_text(encoding="utf-8")
        self.assertIn("## g", index)
        self.assertIn("Tytuł A", index)

    def test_duplicate_skipped(self) -> None:
        a = self.src / "a.md"
        a.write_text("x", encoding="utf-8")
        self.run_tool("import", str(a))
        self.run_tool("import", str(a))
        files = [p for p in self.lib.rglob("*") if p.is_file() and p.name != "INDEX.md"]
        self.assertEqual(len(files), 1)

    def test_overwrite_requires_force(self) -> None:
        a = self.src / "a.md"
        a.write_text("v1", encoding="utf-8")
        self.run_tool("import", str(a))
        a.write_text("v2", encoding="utf-8")
        self.run_tool("import", str(a))
        self.assertEqual((self.lib / "imported" / "a.md").read_text(encoding="utf-8"), "v1")
        self.run_tool("import", str(a), "--force")
        self.assertEqual((self.lib / "imported" / "a.md").read_text(encoding="utf-8"), "v2")

    def test_index_idempotent_and_grouped(self) -> None:
        (self.src / "d1").mkdir()
        (self.src / "d1" / "x.md").write_text("a", encoding="utf-8")
        (self.src / "d2").mkdir()
        (self.src / "d2" / "y.md").write_text("b", encoding="utf-8")
        self.run_tool("import", str(self.src), "--group", "g")
        first = (self.lib / "INDEX.md").read_text(encoding="utf-8")
        self.run_tool("index")
        self.assertEqual(first, (self.lib / "INDEX.md").read_text(encoding="utf-8"))
        self.assertIn("## g", first)
        self.assertIn("g/d1/x.md", first)

    def test_check_detects_orphan_and_missing(self) -> None:
        a = self.src / "a.md"
        a.write_text("a", encoding="utf-8")
        self.run_tool("import", str(a))
        extra = self.lib / "imported" / "extra.md"
        extra.write_text("e", encoding="utf-8")
        self.assertEqual(self.run_tool("check"), 1)
        self.run_tool("index")
        extra.unlink()
        self.assertEqual(self.run_tool("check"), 1)
        self.run_tool("index")
        self.assertEqual(self.run_tool("check"), 0)

    def test_meta_tags_status_and_list(self) -> None:
        a = self.src / "a.md"
        a.write_text("a", encoding="utf-8")
        self.run_tool("import", str(a), "--tag", "python", "--tag", "asyncio")
        index = (self.lib / "INDEX.md").read_text(encoding="utf-8")
        self.assertIn("asyncio, python", index)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            lb.main(["library", "list", "--tag", "python"])
        self.assertIn("a.md", out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            lb.main(["library", "list", "--tag", "nie-ma"])
        self.assertEqual(out.getvalue(), "")

    def test_non_text_ignored(self) -> None:
        (self.src / "bin.pdf").write_bytes(b"%PDF")
        self.run_tool("import", str(self.src))
        self.assertFalse((self.lib / "imported" / "bin.pdf").exists())


if __name__ == "__main__":
    unittest.main()
