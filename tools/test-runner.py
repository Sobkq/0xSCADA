#!/usr/bin/env python3
"""test-runner: uruchamia TYLKO komendy z kryteriow zatwierdzonego zadania.

Dla reviewera: zamiast dowolnego shella czyta work/tasks/NNNN-*.md, wyciaga komendy
z backtickow w sekcji "Kryteria akceptacji", odrzuca niebezpieczne wzorce i uruchamia
dozwolone prefiksy. Zero arbitralnego shella.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402

TOOL = "test-runner"
ALLOWED_PREFIXES = ("py -3 ", "python ", "pytest ", "ruff ", "node ", "npm test")
DENY_CHARS = (">", "|", "&", ";", "`", "$(")
DENY_WORDS = re.compile(
    r"(?i)(\bgit\s+push\b|--force\b|--no-verify\b|\bsudo\b|\brm\b|\bdel\b|remove-item|"
    r"invoke-expression|\bcurl\b|\bwget\b|\bssh\b|\bscp\b|\bchmod\b|\bchown\b|--command\b)"
)
DENY_SHORT_C = re.compile(r"(^|\s)-c(\s|$)")
# Serwery, mutacje configu, akcje interaktywne: nie w review. Nawet z --help.
DENY_ENTRYPOINTS = re.compile(
    r"(?i)tools[/\\](panel|set-models|approve|install-hooks|maintenance)\.(py|cmd)"
)
# Stały, wbudowany zestaw dowodów (nie pochodzi z zadania, więc nie jest arbitralny).
STANDARD_COMMANDS = ("py -3 tools/tests/run.py", "py -3 tools/lint.py all")
# Token w backtickach jest komendą tylko, gdy wygląda jak komenda (nie: `API`, `textarea`, ścieżka).
COMMAND_WORDS = re.compile(
    r"(?i)^(git|opencode|opencode-cli|powershell|pwsh|cmd|bash|sh|curl|wget|ssh|scp|"
    r"rm|del|sudo|npm|node|npx|uv|pip|python|py)\b"
)


def is_command_like(cmd: str) -> bool:
    return any(cmd.startswith(prefix) for prefix in ALLOWED_PREFIXES) or bool(COMMAND_WORDS.match(cmd))


def task_body(path: Path) -> str:
    _, body = c.parse_frontmatter(path)
    return body


def extract_commands(body: str) -> list[str]:
    criteria = c.sections(body).get("Kryteria akceptacji", "")
    commands: list[str] = []
    for line in criteria.splitlines():
        if not line.strip().startswith("- ["):
            continue
        for match in re.finditer(r"`([^`]+)`", line):
            cmd = match.group(1).strip()
            if cmd and cmd not in commands:
                commands.append(cmd)
    return commands


def reject_reason(cmd: str) -> str | None:
    if any(ch in cmd for ch in DENY_CHARS):
        return "zabroniony znak powloki (> | & ; ` $()"
    if DENY_WORDS.search(cmd):
        return "zabroniony wzorzec (push/force/sudo/rm/network/...)"
    if DENY_SHORT_C.search(cmd):
        return "zabronione -c (arbitralny kod)"
    if DENY_ENTRYPOINTS.search(cmd):
        return "zabroniony entrypoint (serwer/mutacja/akcja interaktywna)"
    if not any(cmd.startswith(prefix) for prefix in ALLOWED_PREFIXES):
        return "prefiks poza allowlista: " + ", ".join(ALLOWED_PREFIXES)
    return None


def run_command(cmd: str, timeout: int, max_output: int) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd, shell=True, cwd=str(c.ROOT), capture_output=True, text=True, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        return 124, f"TIMEOUT po {timeout}s"
    except OSError as exc:
        return 127, str(exc)
    output = ((proc.stdout or "") + (proc.stderr or "")).strip()
    lines = output.splitlines()
    if len(lines) > max_output:
        lines = [f"... ({len(lines) - max_output} linii uciete)"] + lines[-max_output:]
    return proc.returncode, "\n".join(lines)


def find_task(value: str) -> Path | None:
    path = Path(value)
    if path.is_file():
        return path
    return c.find_task(value)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog=TOOL, description="Uruchamia komendy z kryteriow zadania.")
    ap.add_argument("--task", help="NNNN albo sciezka do pliku zadania.")
    ap.add_argument("--file", help="Sciezka do pliku zadania.")
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--max-output", type=int, default=40)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument(
        "--standard",
        action="store_true",
        help="Dodaj staly zestaw dowodow: pelne testy + lint all (wbudowany, nie z zadania).",
    )
    ap.add_argument(
        "--strict",
        action="store_true",
        help="Kod wyjscia 1 takze, gdy jakas komenda z kryteriow zostala pominieta/odrzucona.",
    )
    args = ap.parse_args(argv[1:])

    value = args.file or args.task
    if not value and not args.standard:
        print(f"{TOOL}: podaj --task NNNN, --file <plik> albo --standard", file=sys.stderr)
        return 1
    path = find_task(value) if value else None
    if value and path is None:
        print(f"{TOOL}: nie znaleziono zadania {value!r}", file=sys.stderr)
        return 1

    commands = extract_commands(task_body(path)) if path else []
    if args.standard:
        commands = list(dict.fromkeys([*commands, *STANDARD_COMMANDS]))
    if not commands:
        print(f"{TOOL}: brak komend w 'Kryteria akceptacji' ({c.rel(path)})", file=sys.stderr)
        return 1

    label = c.rel(path) if path else "(--standard)"
    print(f"{TOOL}: {label} - {len(commands)} tokenow")
    failed = 0
    skipped = 0
    for cmd in commands:
        if not is_command_like(cmd):
            print(f"POMIN: {cmd} (nie-komenda)")
            continue
        reason = reject_reason(cmd)
        if reason:
            print(f"REJECTED: {cmd}\n  powod: {reason}")
            skipped += 1
            continue
        if args.dry_run:
            print(f"OK (dry-run): {cmd}")
            continue
        print(f"$ {cmd}")
        code, output = run_command(cmd, args.timeout, args.max_output)
        print(f"  rc={code}")
        if output:
            print("\n".join("  " + line for line in output.splitlines()))
        if code != 0:
            failed += 1
    bad = bool(failed) or (args.strict and bool(skipped))
    print(f"{TOOL}: {'FAIL' if bad else 'OK'} ({failed} niepowodzen, {skipped} pominietch)")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
