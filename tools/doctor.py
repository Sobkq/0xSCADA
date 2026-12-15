#!/usr/bin/env python3
"""doctor: read-only diagnostyka srodowiska i repo. Bez sieci, bez mutacji.

Sprawdza toolchain, hooki, remote, placeholdery modeli, parsowalnosc configu,
swiezosc widokow i zalegle naruszenia. OK/WARN/FAIL; exit 1 tylko przy FAIL.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402
from lib import modelinfo  # noqa: E402

TOOL = "doctor"
PLACEHOLDER = "<provider>/<model>"


def run(cmd: list[str], timeout: int = 15) -> tuple[int, str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, str(exc)
    first = ((proc.stdout or "") + (proc.stderr or "")).strip().splitlines()
    return proc.returncode, (first[0] if first else "")


def strip_jsonc(text: str) -> str:
    """Usuwa // i /* */ poza stringami (JSONC bez psucia URL-i)."""
    out: list[str] = []
    i, n = 0, len(text)
    in_str = escaped = False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            i += 1
        elif ch == '"':
            in_str = True
            out.append(ch)
            i += 1
        elif text.startswith("//", i):
            while i < n and text[i] not in "\r\n":
                i += 1
        elif text.startswith("/*", i):
            i += 2
            while i < n and not text.startswith("*/", i):
                i += 1
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def placeholder_count(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for line in c.read_text(path).splitlines() if PLACEHOLDER in line)


class Report:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def add(self, level: str, name: str, detail: str = "") -> None:
        self.rows.append((level, name, detail))

    def ok(self, name: str, detail: str = "") -> None:
        self.add("OK", name, detail)

    def warn(self, name: str, detail: str = "") -> None:
        self.add("WARN", name, detail)

    def fail(self, name: str, detail: str = "") -> None:
        self.add("FAIL", name, detail)

    def fails(self) -> int:
        return sum(1 for level, _, _ in self.rows if level == "FAIL")

    def warns(self) -> int:
        return sum(1 for level, _, _ in self.rows if level == "WARN")

    def render(self) -> str:
        width = max((len(name) for _, name, _ in self.rows), default=0)
        lines = [f"{level:<4} {name.ljust(width)}  {detail}".rstrip() for level, name, detail in self.rows]
        verdict = "FAIL" if self.fails() else "OK"
        lines.append("")
        lines.append(f"{TOOL}: {verdict} ({self.fails()} FAIL, {self.warns()} WARN)")
        return "\n".join(lines)


def check_toolchain(rep: Report) -> None:
    major, minor = sys.version_info[:2]
    level = "OK" if (major, minor) >= (3, 10) else "FAIL"
    rep.add(level, "python", f"{major}.{minor} ({sys.executable})")

    for name, cmd, required in (
        ("git", ["git", "--version"], True),
        ("opencode", ["opencode", "--version"], False),
        ("gh", ["gh", "--version"], False),
    ):
        if not shutil.which(cmd[0]):
            found = modelinfo.find_opencode_cli() if name == "opencode" else None
            if found:
                code, detail = run([found, "--version"])
                suffix = f" ({detail[:40]})" if detail else ""
                rep.add("OK" if code == 0 else "WARN", name, f"poza PATH: {found}{suffix}")
            else:
                rep.add("FAIL" if required else "WARN", name, "brak w PATH")
            continue
        code, detail = run(cmd)
        rep.add("OK" if code == 0 else "WARN", name, detail[:90])

    if sys.platform == "win32":
        shell = shutil.which("pwsh") or shutil.which("powershell")
        rep.add("OK" if shell else "WARN", "powershell", shell or "brak w PATH")


def check_repo(rep: Report) -> None:
    required = ["AGENTS.md", "opencode.jsonc", "ops/INTENT.md", "ops/PLAN.md", "ops/ROADMAP.yaml", "tools/lint.py"]
    for rel in required:
        path = c.ROOT / rel
        (rep.ok if path.exists() else rep.fail)("plik", f"{rel}{'' if path.exists() else ' - brak'}")
    for rel in ("templates", "work/tasks", "work/handoffs", "work/reviews", "docs", "ops/models"):
        path = c.ROOT / rel
        (rep.ok if path.exists() else rep.warn)("katalog", f"{rel}{'' if path.exists() else ' - brak'}")

    config = c.ROOT / "opencode.jsonc"
    if config.exists():
        try:
            json.loads(strip_jsonc(c.read_text(config)))
            rep.ok("opencode.jsonc", "parsuje sie")
        except json.JSONDecodeError as exc:
            rep.fail("opencode.jsonc", f"nie parsuje sie: {exc}")

    code, hooks = run(["git", "config", "--get", "core.hooksPath"])
    normalized = hooks.strip().replace("\\", "/").rstrip("/")
    if code == 0 and normalized.endswith("tools/hooks"):
        rep.ok("hooki", f"core.hooksPath={hooks.strip()}")
    else:
        rep.warn("hooki", f"core.hooksPath={hooks.strip() or '(brak)'}; uruchom tools/install-hooks.py")

    code, remotes = run(["git", "remote"])
    names = remotes.split() if code == 0 else []
    if "origin" in names:
        rep.ok("remote", "origin")
    else:
        rep.warn("remote", f"brak origin (sa: {', '.join(names) or 'brak'})")


def check_hygiene(rep: Report) -> None:
    for rel in ("ops/models-policy.yaml", "opencode.jsonc"):
        path = c.ROOT / rel
        count = placeholder_count(path)
        if count:
            rep.warn("placeholdery", f"{rel}: {count} x {PLACEHOLDER} - uzupelnij (bootstrap/set-models)")
        else:
            rep.ok("placeholdery", f"{rel}: brak")

    violations = c.ROOT / "work" / "state" / "violations.log"
    count = 0
    if violations.exists():
        count = sum(1 for line in c.read_text(violations).splitlines() if line.strip())
    if count:
        rep.warn("naruszenia", f"violations.log: {count} wpisow - pre-push zablokuje")
    else:
        rep.ok("naruszenia", "violations.log pusty")

    state_tool = c.ROOT / "tools" / "state.py"
    if state_tool.exists():
        proc = subprocess.run(
            [sys.executable, str(state_tool), "--check"],
            capture_output=True,
            text=True,
            env={**os.environ, "STOCK_REPO_ROOT": str(c.ROOT)},
        )
        if proc.returncode == 0:
            rep.ok("widoki", "state --check OK")
        else:
            rep.warn("widoki", "state --check zglasza braki; uruchom tools/state.py")
    else:
        rep.warn("widoki", "brak tools/state.py")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog=TOOL, description="Read-only diagnostyka srodowiska i repo.")
    parser.parse_args(argv[1:])

    rep = Report()
    print(f"{TOOL}: {c.ROOT}")
    check_toolchain(rep)
    check_repo(rep)
    check_hygiene(rep)
    print(rep.render())
    return 1 if rep.fails() else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
