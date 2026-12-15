#!/usr/bin/env python3
"""lint: walidacja artefaktów protokołu. Kod 0 = OK, 1 = naruszenie."""
from __future__ import annotations

import fnmatch
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402

TOOL = "lint"
LEGACY_KEYS = ("tools", "maxSteps", "temperature", "permission", "prompt")
FORBIDDEN = (
    ("git push --force origin main", "force push"),
    ("git push -f origin main", "force push (-f)"),
    ("git commit --no-verify -m x", "--no-verify"),
    ("sudo ls", "sudo"),
)
HANDOFF_SECTIONS = (
    "Zrobione",
    "Zweryfikowane",
    "Założone, niezweryfikowane",
    "Decyzje",
    "Nie zrobione",
    "Ślepe uliczki",
    "Następny krok",
    "Pytania",
    "Dla skryby",
)
HANDOFF_TYPES = ("task", "stream", "session")
HANDOFF_STATUSES = ("draft", "final")
DOCS_STATUSES = ("pending", "done", "n/a")
MODES = ("planning", "work")
REVIEW_VERDICTS = ("pass", "changes", "fail")
ADR_FIELDS = ("id", "slug", "status", "supersedes", "updated")
DOC_STATUSES = ("draft", "approved")
ADR_STATUSES = ("proposed", "accepted", "superseded")
PROBLEM_EXEMPT = ("done", "cancelled", "incomplete")


class Report:
    def __init__(self, name: str) -> None:
        self.name = name
        self.errors: list[str] = []

    def error(self, msg: str) -> None:
        self.errors.append(msg)

    def finish(self) -> int:
        if self.errors:
            for msg in self.errors:
                c.print_error(TOOL, msg)
            return 1
        print(f"lint {self.name}: OK")
        return 0


def _list(value: Any) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


# ---------------------------------------------------------------- budgets


def cmd_budgets(r: Report | None = None) -> int:
    rep = r or Report("budgets")
    limits = (("AGENTS.md", 150), ("ops/DIRECTIVES.md", 20), ("work/state/STATE.md", 60))
    for rel, limit in limits:
        path = c.ROOT / rel
        if not path.exists():
            continue
        n = c.line_count(c.read_text(path))
        if n > limit:
            rep.error(f"{rel}: {n} linii > {limit}")

    agents_dir = c.ROOT / ".opencode" / "agents"
    for path in sorted(agents_dir.glob("*.md")):
        try:
            _, body = c.parse_frontmatter(path)
        except Exception as exc:
            rep.error(f"{c.rel(path)}: {exc}")
            continue
        if c.line_count(body) > 60:
            rep.error(f"prompt roli {path.stem}: {c.line_count(body)} linii > 60")

    for path in sorted((c.ROOT / ".opencode" / "skills").glob("*/SKILL.md")):
        n = c.line_count(c.read_text(path))
        if n > 80:
            rep.error(f"skill {path.parent.name}: {n} linii > 80")

    for path in sorted((c.ROOT / "work" / "handoffs").glob("*.md")):
        try:
            _, body = c.parse_frontmatter(path)
        except Exception as exc:
            rep.error(f"{c.rel(path)}: {exc}")
            continue
        content = [ln for ln in body.splitlines() if ln.strip() and not ln.startswith("## ")]
        if len(content) > 30:
            rep.error(f"handoff {path.name}: {len(content)} linii treści > 30")
    return rep.finish()


# ------------------------------------------------------------ permissions


def cmd_permissions(r: Report | None = None) -> int:
    rep = r or Report("permissions")
    agents_dir = c.ROOT / ".opencode" / "agents"
    roles = sorted(agents_dir.glob("*.md"))
    if not roles:
        rep.error("brak plików ról w .opencode/agents/")
        return rep.finish()

    for path in roles:
        name = path.stem
        try:
            fm, _ = c.parse_frontmatter(path)
        except Exception as exc:
            rep.error(f"{name}: nie mogę sparsować frontmattera: {exc}")
            continue
        for key in LEGACY_KEYS:
            if key in fm:
                rep.error(f"{name}: pole legacy '{key}' (V2 go nie używa)")

        perms = fm.get("permissions")
        if not isinstance(perms, list) or not perms:
            rep.error(f"{name}: brak listy permissions")
            continue
        for i, rule in enumerate(perms):
            if not isinstance(rule, dict):
                rep.error(f"{name}: permissions[{i}] nie jest mapą")
                continue
            for field in ("action", "resource", "effect"):
                if field not in rule:
                    rep.error(f"{name}: permissions[{i}] bez pola '{field}'")
            if rule.get("effect") not in ("allow", "deny", "ask"):
                rep.error(f"{name}: permissions[{i}] ma zły effect")

        valid = [x for x in perms if isinstance(x, dict) and x.get("action") and x.get("resource")]
        last_shell_allow = max(
            (i for i, x in enumerate(valid) if x.get("action") == "shell" and x.get("effect") == "allow"),
            default=-1,
        )
        for command, label in FORBIDDEN:
            matched = [
                i
                for i, x in enumerate(valid)
                if x.get("action") == "shell"
                and x.get("effect") == "deny"
                and fnmatch.fnmatchcase(command, str(x.get("resource")))
            ]
            if not matched:
                rep.error(f"{name}: brak deny pokrywającego {label} ({command})")
            elif max(matched) < last_shell_allow:
                rep.error(f"{name}: deny dla {label} jest przed ostatnim shell allow")

        for rule in valid:
            if rule.get("action") != "skill" or rule.get("effect") != "allow":
                continue
            skill_id = str(rule.get("resource"))
            if skill_id == "*":
                continue
            skill_path = c.ROOT / ".opencode" / "skills" / skill_id / "SKILL.md"
            if not skill_path.exists():
                rep.error(f"{name}: skill '{skill_id}' nie istnieje w .opencode/skills/")
                continue
            try:
                skill_fm, _ = c.parse_frontmatter(skill_path)
            except Exception as exc:
                rep.error(f"skill {skill_id}: {exc}")
                continue
            if skill_fm.get("name") != skill_id:
                rep.error(f"skill {skill_id}: name != katalog ({skill_fm.get('name')!r})")
    return rep.finish()


# ---------------------------------------------------------------- tasks


def _task_errors(path: Path, report: Report, ready: bool = False) -> None:
    name = path.name
    try:
        fm, body = c.parse_frontmatter(path)
    except Exception as exc:
        report.error(f"{name}: nie mogę sparsować frontmattera: {exc}")
        return

    task_id = _text(fm.get("id"))
    if not re.fullmatch(r"\d{4}", task_id):
        report.error(f"{name}: id musi być 4-cyfrowe")
    if not re.fullmatch(r"\d{4}", _text(fm.get("stream"))):
        report.error(f"{name}: stream musi mieć format NNNN")
    if not _text(fm.get("slug")):
        report.error(f"{name}: brak slug")

    status = _text(fm.get("status"))
    if status not in c.TASK_STATUSES:
        report.error(f"{name}: status '{status}' spoza zbioru")
    if _text(fm.get("type")) not in ("code", "docs", "infra"):
        report.error(f"{name}: type musi być code|docs|infra")
    if _text(fm.get("tier")) not in ("fast", "deep"):
        report.error(f"{name}: tier musi być fast|deep")

    scope = _list(fm.get("scope"))
    if not scope:
        report.error(f"{name}: scope jest puste")

    milestones = c.roadmap_milestones()
    if _text(fm.get("milestone")) not in milestones:
        report.error(f"{name}: milestone '{fm.get('milestone')}' nie istnieje w ROADMAP")

    clauses = c.intent_clauses()
    refs = _list(fm.get("intent_refs"))
    if not refs:
        report.error(f"{name}: intent_refs puste")
    for ref in refs:
        if str(ref) not in clauses:
            report.error(f"{name}: intent_refs '{ref}' nie istnieje w INTENT")

    crit = c.criteria_lines(body)
    if not crit:
        report.error(f"{name}: brak kryteriów akceptacji")
    for line in crit:
        if not c.BACKTICK_RE.search(line):
            report.error(f"{name}: kryterium bez komendy w backtickach: {line[:60]}")

    if status not in PROBLEM_EXEMPT:
        problem = c.sections(body).get("Problem", "")
        if not problem:
            report.error(f"{name}: brak sekcji '## Problem' (problem-first)")
        else:
            if not re.search(r"(?im)^\s*[-*]?\s*Objaw\s*:", problem):
                report.error(f"{name}: sekcja Problem bez 'Objaw:'")
            if not re.search(r"(?im)^\s*[-*]?\s*Dow[oó]d", problem):
                report.error(f"{name}: sekcja Problem bez 'Dowód rozwiązania:'")

    if not ready:
        return

    if status != "ready":
        report.error(f"{name}: --ready wymaga status: ready (jest '{status}')")
    if _text(fm.get("tier")) == "deep":
        secs = c.sections(body)
        plan = secs.get("Plan ataku", "")
        if "Plan ataku" not in secs:
            report.error(f"{name}: brak sekcji '## Plan ataku' (deep; wzór: templates/task.md)")
        elif not plan:
            report.error(f"{name}: sekcja '## Plan ataku' jest pusta")
        else:
            if not re.search(r"(?im)^\s*[-*]?\s*Hipoteza\s*:", plan):
                report.error(f"{name}: Plan ataku bez 'Hipoteza:'")
            if not re.search(r"(?im)^\s*[-*]?\s*Ryzyka\s*:", plan):
                report.error(f"{name}: Plan ataku bez 'Ryzyka:'")
            if not re.search(r"(?im)^\s*[-*]?\s*Pierwszy dow[oó]d\s*:", plan):
                report.error(f"{name}: Plan ataku bez 'Pierwszy dowód:'")
    for dep in _list(fm.get("depends_on")):
        dep_path = c.find_task(str(dep))
        if dep_path is None:
            report.error(f"{name}: depends_on {dep} nie istnieje")
            continue
        dep_fm, _ = c.parse_frontmatter(dep_path)
        if _text(dep_fm.get("status")) != "done":
            report.error(f"{name}: depends_on {dep} nie jest done")

    for other_id, (other_path, other_fm) in c.tasks_by_id().items():
        if other_id == task_id:
            continue
        if _text(other_fm.get("status")) not in c.ACTIVE_STATUSES:
            continue
        if c.scopes_overlap(scope, _list(other_fm.get("scope"))):
            report.error(
                f"{name}: scope nakłada się z aktywnym zadaniem {other_id} ({other_path.name})"
            )

    approved_by = _text(fm.get("approved_by"))
    if not c.APPROVAL_RE.match(approved_by):
        report.error(f"{name}: approved_by '{approved_by}' nie wygląda na T-YYYYMMDD-NNN")
    elif approved_by not in c.transcript_refs():
        report.error(f"{name}: approved_by {approved_by} nie istnieje w work/transcript/")

    if not _text(fm.get("approved_at")):
        report.error(f"{name}: brak approved_at")

    expected = c.task_plan_hash(path)
    if _text(fm.get("plan_hash")) != expected:
        report.error(
            f"{name}: plan_hash niezgodny z treścią pól krytycznych (oczekiwany {expected})"
        )


def cmd_tasks(args: list[str], r: Report | None = None) -> int:
    rep = r or Report("task")
    if args and args[0] == "--ready":
        if len(args) != 2:
            rep.error("użycie: tools/lint task --ready NNNN")
            return rep.finish()
        path = c.find_task(args[1])
        if path is None:
            rep.error(f"nie ma zadania {args[1]} w work/tasks/")
            return rep.finish()
        _task_errors(path, rep, ready=True)
        return rep.finish()

    paths = [Path(a) for a in args] if args else c.task_files()
    if not paths:
        rep.error("brak zadań w work/tasks/")
        return rep.finish()
    for path in paths:
        _task_errors(path, rep)
    return rep.finish()


# -------------------------------------------------------------- handoffs


def _handoff_errors(path: Path, report: Report) -> None:
    name = path.name
    try:
        fm, body = c.parse_frontmatter(path)
    except Exception as exc:
        report.error(f"{name}: nie mogę sparsować frontmattera: {exc}")
        return

    htype = _text(fm.get("type"))
    if htype not in HANDOFF_TYPES:
        report.error(f"{name}: type musi być task|stream|session")
    if _text(fm.get("status")) not in HANDOFF_STATUSES:
        report.error(f"{name}: status musi być draft|final")
    if not _text(fm.get("owner")):
        report.error(f"{name}: brak owner")
    if _text(fm.get("docs_status")) not in DOCS_STATUSES:
        report.error(f"{name}: docs_status musi być pending|done|n/a")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", _text(fm.get("updated"))):
        report.error(f"{name}: updated musi być YYYY-MM-DD")

    mode = _text(fm.get("mode"))
    if htype in ("stream", "session"):
        if mode not in MODES:
            report.error(f"{name}: type {htype} wymaga mode planning|work")
    elif mode and mode not in MODES:
        report.error(f"{name}: mode musi być planning|work")

    if htype == "task" and not re.fullmatch(r"\d{4}-[a-z0-9-]+\.md", name):
        report.error(f"{name}: nazwa handoffu task musi być NNNN-slug.md")
    if htype == "stream" and not re.fullmatch(r"stream-\d{4}-[a-z0-9-]+\.md", name):
        report.error(f"{name}: nazwa handoffu stream musi być stream-NNNN-slug.md")
    if htype == "session" and not re.fullmatch(r"session-\d{4}\.md", name):
        report.error(f"{name}: nazwa handoffu session musi być session-NNNN.md")

    sha = _text(fm.get("sha"))
    if not c.sha_exists(sha):
        report.error(f"{name}: sha '{sha}' nie jest commitem")
    elif not c.is_ancestor(sha):
        report.error(f"{name}: sha '{sha}' nie jest przodkiem HEAD")

    milestone = _text(fm.get("milestone"))
    if milestone and milestone not in c.roadmap_milestones():
        report.error(f"{name}: milestone '{milestone}' nie istnieje w ROADMAP")
    clauses = c.intent_clauses()
    for ref in _list(fm.get("intent_refs")):
        if str(ref) not in clauses:
            report.error(f"{name}: intent_refs '{ref}' nie istnieje w INTENT")

    secs = c.sections(body)
    for section in HANDOFF_SECTIONS:
        if section not in secs:
            report.error(f"{name}: brak sekcji '## {section}'")


def cmd_handoffs(args: list[str], r: Report | None = None) -> int:
    rep = r or Report("handoff")
    paths = [Path(a) for a in args] if args else sorted((c.ROOT / "work" / "handoffs").glob("*.md"))
    if not paths:
        rep.error("brak handoffów w work/handoffs/")
        return rep.finish()
    for path in paths:
        _handoff_errors(path, rep)
    return rep.finish()


# --------------------------------------------------------------- reviews


def _review_errors(path: Path, report: Report) -> None:
    name = path.name
    try:
        fm, body = c.parse_frontmatter(path)
    except Exception as exc:
        report.error(f"{name}: nie mogę sparsować frontmattera: {exc}")
        return

    if _text(fm.get("status")) not in HANDOFF_STATUSES:
        report.error(f"{name}: status musi być draft|final")
    verdict = _text(fm.get("verdict"))
    if verdict not in REVIEW_VERDICTS:
        report.error(f"{name}: verdict musi być pass|changes|fail")
    sha = _text(fm.get("reviewed_sha"))
    if not c.sha_exists(sha):
        report.error(f"{name}: reviewed_sha '{sha}' nie jest commitem")
    if _text(fm.get("milestone")) not in c.roadmap_milestones():
        report.error(f"{name}: milestone nie istnieje w ROADMAP")

    clauses = c.intent_clauses()
    refs = [str(x) for x in _list(fm.get("intent_refs"))]
    for ref in refs:
        if ref not in clauses:
            report.error(f"{name}: intent_refs '{ref}' nie istnieje w INTENT")
    table = c.sections(body).get("Zgodność z klauzulami", "")
    for ref in refs:
        if not re.search(rf"\|\s*{re.escape(ref)}\s*\|", table):
            report.error(f"{name}: tabela klauzul nie pokrywa {ref}")


def cmd_reviews(args: list[str], r: Report | None = None) -> int:
    rep = r or Report("review")
    paths = [Path(a) for a in args] if args else sorted((c.ROOT / "work" / "reviews").glob("*.md"))
    if not paths:
        rep.error("brak review w work/reviews/")
        return rep.finish()
    for path in paths:
        _review_errors(path, rep)
    return rep.finish()


# ------------------------------------------------------------------ adr


def adr_files() -> list[Path]:
    """ADR stockowe: tylko NNNN-*.md; obce ADR projektu (ADR-NNNN-*) są ignorowane."""
    return sorted(
        p for p in (c.ROOT / "docs" / "decisions").glob("*.md") if re.match(r"^\d{4}-", p.name)
    )


def _adr_errors(path: Path, report: Report) -> None:
    name = path.name
    try:
        fm, body = c.parse_frontmatter(path)
    except Exception as exc:
        report.error(f"{name}: nie mogę sparsować frontmattera: {exc}")
        return
    for field in ADR_FIELDS:
        if field not in fm:
            report.error(f"{name}: brak pola '{field}'")
    if _text(fm.get("status")) not in ADR_STATUSES:
        report.error(f"{name}: status musi być proposed|accepted|superseded")
    secs = c.sections(body)
    for section in ("Kontekst", "Decyzja", "Powód", "Konsekwencje"):
        if section not in secs:
            report.error(f"{name}: brak sekcji '## {section}'")


def cmd_adrs(args: list[str], r: Report | None = None) -> int:
    rep = r or Report("adr")
    paths = [Path(a) for a in args] if args else adr_files()
    if not paths:
        rep.error("brak ADR w docs/decisions/")
        return rep.finish()
    for path in paths:
        _adr_errors(path, rep)
    return rep.finish()


# --------------------------------------------------------- intent / plan


def _intent_errors(path: Path, report: Report) -> None:
    name = c.rel(path)
    try:
        fm, body = c.parse_frontmatter(path)
    except Exception as exc:
        report.error(f"{name}: nie mogę sparsować frontmattera: {exc}")
        return
    if _text(fm.get("status")) not in DOC_STATUSES:
        report.error(f"{name}: status musi być draft|approved")
    seen: set[str] = set()
    refs = c.transcript_refs()
    for line in body.splitlines():
        for match in c.CLAUSE_RE.finditer(line):
            clause = match.group(1)
            if clause in seen:
                report.error(f"{name}: duplikat klauzuli {clause}")
            seen.add(clause)
            src = re.search(r"src:\s*(T-\d{8}-\d{3})", line)
            if not src:
                report.error(f"{name}: klauzula {clause} bez src: T-...")
            elif src.group(1) not in refs:
                report.error(f"{name}: src {src.group(1)} nie istnieje w work/transcript/")
    if not seen:
        report.error(f"{name}: brak klauzul I-NNN")


def cmd_intent(args: list[str], r: Report | None = None) -> int:
    rep = r or Report("intent")
    path = Path(args[0]) if args else c.ROOT / "ops" / "INTENT.md"
    if not path.exists():
        rep.error(f"brak {c.rel(path)}")
    else:
        _intent_errors(path, rep)
    return rep.finish()


def _plan_errors(path: Path, report: Report) -> None:
    name = c.rel(path)
    try:
        fm, body = c.parse_frontmatter(path)
    except Exception as exc:
        report.error(f"{name}: nie mogę sparsować frontmattera: {exc}")
        return
    if _text(fm.get("status")) not in DOC_STATUSES:
        report.error(f"{name}: status musi być draft|approved")
    clauses = c.intent_clauses()
    stages = 0
    for line in body.splitlines():
        if not c.STAGE_RE.search(line) or not line.lstrip().startswith("-"):
            continue
        stages += 1
        match = re.search(r"intent_refs:\s*\[([^\]]*)\]", line)
        refs = [x.strip() for x in match.group(1).split(",") if x.strip()] if match else []
        if not refs:
            report.error(f"{name}: etap bez intent_refs: {line.strip()[:50]}")
        for ref in refs:
            if ref not in clauses:
                report.error(f"{name}: etap wskazuje nieistniejącą klauzulę {ref}")
    if not stages:
        report.error(f"{name}: brak etapów E-N")


def cmd_plan(args: list[str], r: Report | None = None) -> int:
    rep = r or Report("plan")
    path = Path(args[0]) if args else c.ROOT / "ops" / "PLAN.md"
    if not path.exists():
        rep.error(f"brak {c.rel(path)}")
    else:
        _plan_errors(path, rep)
    return rep.finish()


# ------------------------------------------------------------- milestone


def cmd_milestone(r: Report | None = None) -> int:
    rep = r or Report("milestone")
    path = c.ROOT / "ops" / "ROADMAP.yaml"
    if not path.exists():
        rep.error("brak ops/ROADMAP.yaml")
        return rep.finish()
    try:
        data = c.load_yaml(path)
    except Exception as exc:
        rep.error(f"ROADMAP.yaml: {exc}")
        return rep.finish()
    if not isinstance(data, dict) or not isinstance(data.get("milestones"), list):
        rep.error("ROADMAP.yaml: brak listy milestones")
        return rep.finish()

    clauses = c.intent_clauses()
    stages = c.plan_stages()
    seen: set[str] = set()
    for i, item in enumerate(data["milestones"]):
        if not isinstance(item, dict):
            rep.error(f"milestones[{i}] nie jest mapą")
            continue
        mid = _text(item.get("id"))
        if not re.fullmatch(r"M\d+", mid):
            rep.error(f"milestones[{i}]: id '{mid}' nie jest M-N")
        if mid in seen:
            rep.error(f"duplikat milestone {mid}")
        seen.add(mid)
        if not _text(item.get("title")):
            rep.error(f"{mid}: brak title")
        refs = _list(item.get("intent_refs"))
        if not refs:
            rep.error(f"{mid}: brak intent_refs")
        for ref in refs:
            if str(ref) not in clauses:
                rep.error(f"{mid}: intent_refs '{ref}' nie istnieje w INTENT")
        plan_ref = _text(item.get("plan_ref"))
        if plan_ref not in stages:
            rep.error(f"{mid}: plan_ref '{plan_ref}' nie istnieje w PLAN")

    for path in c.task_files():
        try:
            fm, _ = c.parse_frontmatter(path)
        except Exception as exc:
            rep.error(f"{path.name}: {exc}")
            continue
        if _text(fm.get("milestone")) not in seen:
            rep.error(f"{path.name}: milestone '{fm.get('milestone')}' nie istnieje w ROADMAP")

    inbox = c.ROOT / "ops" / "inbox.yaml"
    if inbox.exists():
        try:
            data = c.load_yaml(inbox)
        except Exception as exc:
            rep.error(f"inbox.yaml: {exc}")
            data = {}
        for i, q in enumerate((data or {}).get("questions") or []):
            if not isinstance(q, dict):
                rep.error(f"inbox[{i}] nie jest mapą")
                continue
            qid = _text(q.get("id")) or f"inbox[{i}]"
            status = _text(q.get("status"))
            if status not in ("open", "resolved", "rejected"):
                rep.error(f"{qid}: status spoza zbioru")
            if status == "open":
                for field in ("asked", "from", "question"):
                    if not _text(q.get(field)):
                        rep.error(f"{qid}: status open bez '{field}'")
            elif status == "resolved":
                for field in ("answer", "resolved"):
                    if not _text(q.get(field)):
                        rep.error(f"{qid}: status resolved bez '{field}'")
    return rep.finish()


# ------------------------------------------------------------------- all


def cmd_all() -> int:
    failed = False
    failed |= bool(cmd_budgets())
    failed |= bool(cmd_permissions())
    failed |= bool(cmd_intent([]))
    failed |= bool(cmd_plan([]))
    failed |= bool(cmd_milestone())
    if c.task_files():
        failed |= bool(cmd_tasks([]))
    if list((c.ROOT / "work" / "handoffs").glob("*.md")):
        failed |= bool(cmd_handoffs([]))
    if list((c.ROOT / "work" / "reviews").glob("*.md")):
        failed |= bool(cmd_reviews([]))
    if adr_files():
        failed |= bool(cmd_adrs([]))
    return 1 if failed else 0


TYPES = ("task", "handoff", "review", "adr", "intent", "plan", "milestone", "permissions", "budgets", "all")
USAGE = (
    "Użycie: tools/lint <typ> [plik|--opcje]\n"
    f"Typy: {', '.join(TYPES)}\n"
    "  task [plik] | task --ready NNNN\n"
    "  handoff [plik] | review [plik] | adr [plik]\n"
    "  intent [plik] | plan [plik] | milestone"
)


def main(argv: list[str]) -> int:
    args = argv[1:]
    if not args:
        print(USAGE, file=sys.stderr)
        return 1
    kind, rest = args[0], args[1:]
    if kind not in TYPES:
        print(USAGE, file=sys.stderr)
        return 1
    if kind == "budgets":
        return cmd_budgets()
    if kind == "permissions":
        return cmd_permissions()
    if kind == "task":
        return cmd_tasks(rest)
    if kind == "handoff":
        return cmd_handoffs(rest)
    if kind == "review":
        return cmd_reviews(rest)
    if kind == "adr":
        return cmd_adrs(rest)
    if kind == "intent":
        return cmd_intent(rest)
    if kind == "plan":
        return cmd_plan(rest)
    if kind == "milestone":
        return cmd_milestone()
    return cmd_all()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
