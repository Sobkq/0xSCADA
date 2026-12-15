#!/usr/bin/env python3
"""merge-task: bramka review przed merge i weryfikacja domkniętych zadań w zakresie pushu.

Tryby:
  tools/merge-task NNNN [-m "linia"]...   # sprawdź review/handoff, potem git merge --no-ff
  tools/merge-task --check NNNN [--ref R]  # tylko sprawdzenie
  tools/merge-task --verify-range BASE..HEAD   # dla pre-push: każde zadanie zamknięte w zakresie ma review pass

Review musi wskazywać realny reviewed_sha, być przodkiem sprawdzanego ref i obejmować aktualny kod.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402

TOOL = "merge-task"
CODE_EXCLUDES = (":!work", ":!docs", ":!ops", ":!README.md", ":!CHANGELOG.md")
PROTECTED_RE = re.compile(
    r"^(\.opencode/|AGENTS\.md|opencode\.jsonc|templates/|tools/|ops/ROADMAP\.yaml|ops/DIRECTIVES\.md)"
)


def eprint(msg: str) -> None:
    print(f"{TOOL}: {msg}", file=sys.stderr)


def fm_text(text: str) -> dict:
    if not text or not text.startswith("---"):
        return {}
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}
    try:
        data = yaml.safe_load(parts[1]) or {}
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def show(ref: str, path: str) -> str:
    proc = c.git("show", f"{ref}:{path}")
    return proc.stdout if proc.returncode == 0 else ""


def ls_tree(ref: str, path: str) -> list[str]:
    proc = c.git("ls-tree", "-r", "--name-only", ref, "--", path)
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def review_at(ref: str, task_id: str) -> tuple[str, dict] | None:
    found: list[tuple[str, dict]] = []
    for path in ls_tree(ref, "work/reviews"):
        if path.endswith(".md") and task_id in Path(path).name:
            found.append((path, fm_text(show(ref, path))))
    return found[-1] if found else None


def validate(task_id: str, ref: str, require_ready: bool) -> list[str]:
    problems: list[str] = []
    tasks = [p for p in ls_tree(ref, "work/tasks") if Path(p).name.startswith(task_id + "-") and p.endswith(".md")]
    if not tasks:
        return [f"brak zadania {task_id} w work/tasks na {ref}"]
    task_fm = fm_text(show(ref, tasks[0]))
    status = str(task_fm.get("status") or "")
    if require_ready and status != "ready":
        problems.append(f"zadanie {task_id}: status '{status}' (na gałęzi wymagane ready)")

    review = review_at(ref, task_id)
    if not review:
        problems.append(f"brak review dla {task_id} (work/reviews/*{task_id}*.md na {ref})")
    else:
        path, fm = review
        verdict = str(fm.get("verdict") or "")
        if verdict != "pass":
            problems.append(f"review {path}: verdict '{verdict}' (wymagane pass)")
        sha = str(fm.get("reviewed_sha") or "")
        if not c.sha_exists(sha):
            problems.append(f"review {path}: reviewed_sha '{sha}' nie jest commitem")
        elif not c.is_ancestor(sha, ref):
            problems.append(f"review {path}: reviewed_sha {sha} nie jest przodkiem {ref}")
        elif c.git("diff", "--quiet", sha, ref, "--", *CODE_EXCLUDES).returncode != 0:
            problems.append(f"kod zmienił się od reviewed_sha={sha}; review nieważny")

    handoffs = [
        p for p in ls_tree(ref, "work/handoffs")
        if Path(p).name.startswith(task_id + "-") and p.endswith(".md")
    ]
    if not handoffs:
        problems.append(f"brak handoffu {task_id}-*.md")
    else:
        valid = []
        for path in handoffs:
            fm = fm_text(show(ref, path))
            docs = str(fm.get("docs_status") or "")
            sha = str(fm.get("sha") or "")
            if docs in ("done", "n/a") and c.sha_exists(sha) and c.is_ancestor(sha, ref):
                valid.append(path)
        if not valid:
            problems.append(f"żaden handoff {task_id} nie ma docs_status done|n/a i sha przodka {ref}")

    violations = c.ROOT / "work" / "state" / "violations.log"
    if violations.exists() and violations.read_text(encoding="utf-8").strip():
        problems.append("violations.log nie jest pusty (tools/violations.py resolve)")
    return problems


def cmd_check(task_id: str, ref: str) -> int:
    problems = validate(task_id, ref, require_ready=ref.startswith("task/"))
    if problems:
        for problem in problems:
            eprint(problem)
        return 1
    print(f"{TOOL}: OK {task_id} ({ref})")
    return 0


def trunk() -> str:
    return "main" if c.git_ok("rev-parse", "--verify", "main") else "master"


def cmd_merge(args: argparse.Namespace) -> int:
    task_path = c.find_task(args.task)
    if not task_path:
        eprint(f"brak zadania {args.task}")
        return 1
    fm, _ = c.parse_frontmatter(task_path)
    branch = str(fm.get("branch") or "").strip()
    if not branch or not c.git_ok("rev-parse", "--verify", branch):
        eprint(f"brak gałęzi '{branch}' (pole branch w zadaniu)")
        return 1
    problems = validate(args.task, branch, require_ready=True)
    if problems:
        for problem in problems:
            eprint(problem)
        return 1
    message = "\n\n".join(args.message) if args.message else ""
    changed = c.git("diff", "--name-only", f"{trunk()}...{branch}").stdout.splitlines()
    protected = [path for path in changed if PROTECTED_RE.match(path)]
    if protected and "Config-Change: user" not in message:
        eprint("gałąź zmienia chronione ścieżki - dodaj 'Config-Change: user' do komunikatu:")
        for path in protected:
            eprint("  " + path)
        return 1
    if not message:
        message = f"merge: {branch}\n\nTask: {args.task}"
    elif f"Task: {args.task}" not in message:
        message += f"\n\nTask: {args.task}"
    if c.git("switch", trunk()).returncode != 0:
        eprint(f"nie mogę przełączyć na {trunk()}")
        return 1
    proc = c.git("merge", "--no-ff", branch, "-m", message)
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    return proc.returncode


def cmd_verify_range(spec: str) -> int:
    if ".." not in spec:
        eprint("format: BASE..HEAD")
        return 1
    base, head = spec.split("..", 1)
    head = head or "HEAD"
    changed = c.git("diff", "--name-only", base, head, "--", "work/tasks").stdout.splitlines()
    ids = sorted({m.group(1) for path in changed if (m := re.match(r"(\d{4})-", Path(path).name))})
    problems: list[str] = []
    checked = 0
    for task_id in ids:
        tasks = [p for p in ls_tree(head, "work/tasks") if Path(p).name.startswith(task_id + "-")]
        if not tasks:
            continue
        if str(fm_text(show(head, tasks[0])).get("status") or "") != "done":
            continue
        checked += 1
        problems += [f"{task_id}: {problem}" for problem in validate(task_id, head, require_ready=False)]
    if problems:
        for problem in problems:
            eprint(problem)
        return 1
    print(f"{TOOL}: review OK ({checked} zamkniętych zadań w zakresie)")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog=TOOL, description="Bramka review przed merge i w zakresie pushu.")
    parser.add_argument("task", nargs="?", help="NNNN")
    parser.add_argument("-m", "--message", action="append", default=[], help="Linia komunikatu merge (można wiele)")
    parser.add_argument("--check", action="store_true", help="Tylko sprawdź, nie merguj")
    parser.add_argument("--ref", default="", help="Ref do sprawdzenia (domyślnie gałąź zadania)")
    parser.add_argument("--verify-range", default="", help="BASE..HEAD (pre-push)")
    args = parser.parse_args(argv[1:])
    if args.verify_range:
        return cmd_verify_range(args.verify_range)
    if not args.task or not re.fullmatch(r"\d{4}", args.task):
        parser.print_usage()
        return 1
    if args.check:
        ref = args.ref
        if not ref:
            task_path = c.find_task(args.task)
            fm, _ = c.parse_frontmatter(task_path) if task_path else ({}, "")
            ref = str(fm.get("branch") or f"task/{args.task}")
        return cmd_check(args.task, ref)
    return cmd_merge(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
