#!/usr/bin/env python3
"""repo-map: generuje work/state/REPO_MAP.md (drzewo, moduły, wejścia, testy)."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402

TOOL = "repo-map"
MAX_LINES = 300
TREE_DEPTH = 3
SKIP = {
    ".git",
    ".tools",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    "work",
    "dist",
    "build",
}
MODULE_EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".java"}
TEST_HINTS = (
    ("tools/test.cmd", "tools\\test.cmd"),
    ("tools/tests", "py -3 -m unittest discover -s tools/tests -v"),
    ("package.json", "npm test"),
    ("pyproject.toml", "pytest"),
    ("tests", "pytest"),
)


def tree_lines(root: Path) -> list[str]:
    lines: list[str] = ["."]

    def walk(directory: Path, depth: int, prefix: str) -> None:
        if depth > TREE_DEPTH:
            return
        entries = sorted(
            (
                p
                for p in directory.iterdir()
                if p.name not in SKIP and (not p.name.startswith(".") or p.name == ".opencode")
            ),
            key=lambda p: (p.is_file(), p.name.lower()),
        )
        for index, entry in enumerate(entries):
            last = index == len(entries) - 1
            branch = "└── " if last else "├── "
            lines.append(prefix + branch + entry.name + ("/" if entry.is_dir() else ""))
            if entry.is_dir():
                walk(entry, depth + 1, prefix + ("    " if last else "│   "))

    walk(root, 1, "")
    return lines


def modules(root: Path) -> list[str]:
    out: list[str] = []
    for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir() or entry.name in SKIP or entry.name.startswith("."):
            continue
        files = [p for p in entry.rglob("*") if p.is_file() and p.suffix in MODULE_EXTS]
        if not files:
            continue
        out.append(f"- `{entry.name}/` — {len(files)} plików kodu")
    return out


def entry_points() -> list[str]:
    candidates = (
        "AGENTS.md",
        "opencode.jsonc",
        "tools/lint.py",
        "tools/approve.py",
        "tools/state.py",
        "src/main.py",
        "src/index.ts",
        "main.py",
        "package.json",
    )
    return [f"- `{name}`" for name in candidates if (c.ROOT / name).exists()]


def test_commands() -> list[str]:
    found: list[str] = []
    for rel, command in TEST_HINTS:
        if (c.ROOT / rel).exists() and command not in found:
            found.append(command)
    if "tools/lint.py" and (c.ROOT / "tools/lint.py").exists():
        found.append("py -3 tools/lint.py all")
    return [f"- `{cmd}`" for cmd in found]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="repo-map")
    parser.add_argument("--max-lines", type=int, default=MAX_LINES, help="Limit linii mapy (domyslnie 300).")
    args = parser.parse_args(argv[1:])
    head = c.git("rev-parse", "HEAD")
    sha = head.stdout.strip() if head.returncode == 0 else "<brak>"
    lines = [
        f"map_sha: {sha}",
        "",
        "# REPO_MAP",
        "",
        "## Drzewo (≤3 poziomów)",
        "```",
        *tree_lines(c.ROOT),
        "```",
        "",
        "## Moduły",
        *(modules(c.ROOT) or ["- brak modułów kodu"]),
        "",
        "## Punkty wejścia",
        *(entry_points() or ["- brak rozpoznanych"]),
        "",
        "## Komendy testowe",
        *(test_commands() or ["- brak rozpoznanych"]),
        "",
    ]
    text = "\n".join(lines[: max(1, args.max_lines)]) + "\n"
    path = c.ROOT / "work" / "state" / "REPO_MAP.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(f"{TOOL}: {c.rel(path)} ({c.line_count(text)} linii, map_sha {sha[:12]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
