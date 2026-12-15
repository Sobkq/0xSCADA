#!/usr/bin/env python3
"""state: regeneruje STATE.md i pliki JSON/log z plików repo (zero heartbeatów)."""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402

TOOL = "state"
STALE_HOURS = 2


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")





def _list(value: Any) -> list[str]:
    if value is None:
        return []
    return [str(x) for x in value] if isinstance(value, list) else [str(value)]


def last_activity(task_id: str, path: Path) -> str:
    branches = c.git("for-each-ref", "--format=%(refname:short)", "--list", f"task/{task_id}-*")
    names = [ln.strip() for ln in branches.stdout.splitlines() if ln.strip()]
    if names:
        result = c.git("log", "-1", "--format=%cI", names[-1])
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    stamp = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    return stamp.strftime("%Y-%m-%dT%H:%M:%SZ")


def declared_scope_plus(task_id: str) -> list[str]:
    handoff = c.find_handoff(task_id)
    if handoff is None:
        return []
    text = c.read_text(handoff)
    out: list[str] = []
    for line in text.splitlines():
        marker = line.find("scope+:")
        if marker == -1:
            continue
        rest = line[marker + len("scope+:"):].strip().strip("`")
        name = rest.split("—")[0].split(" - ")[0].strip().strip("`")
        if name:
            out.append(name)
    return out


def scope_drift(task_id: str, fm: dict[str, Any]) -> bool:
    base = str(fm.get("base_sha") or "").strip()
    if not c.sha_exists(base):
        return False
    target = "HEAD"
    handoff = c.find_handoff(task_id)
    if handoff is not None:
        try:
            hfm, _ = c.parse_frontmatter(handoff)
            sha = str(hfm.get("sha") or "").strip()
            if sha and c.sha_exists(sha):
                target = sha
        except Exception:
            pass
    result = c.git("diff", "--name-only", f"{base}..{target}")
    if result.returncode != 0:
        return False
    scope = _list(fm.get("scope"))
    allowed = set(declared_scope_plus(task_id))
    for line in result.stdout.splitlines():
        path = line.strip()
        if path and not c.glob_match(path, scope) and path not in allowed:
            return True
    return False


def violations() -> dict[str, Any]:
    path = c.ROOT / "work" / "state" / "violations.log"
    total = 0
    by_rule: dict[str, int] = {}
    if path.exists():
        for line in c.read_text(path).splitlines():
            parts = line.split()
            if len(parts) < 3:
                continue
            total += 1
            by_rule[parts[2]] = by_rule.get(parts[2], 0) + 1
    return {"total": total, "by_rule": by_rule}


def status_payload() -> dict[str, Any]:
    work: list[dict[str, Any]] = []
    for task_id, (path, fm) in c.tasks_by_id().items():
        status = str(fm.get("status") or "")
        if status not in ("in_progress", "review", "blocked"):
            continue
        title = ""
        try:
            _, body = c.parse_frontmatter(path)
            goal = c.sections(body).get("Cel", "")
            title = c.normalize(goal)[:80]
        except Exception:
            pass
        work.append(
            {
                "task": task_id,
                "title": title,
                "milestone": str(fm.get("milestone") or ""),
                "stream": str(fm.get("stream") or ""),
                "status": status,
                "tier": str(fm.get("tier") or ""),
                "last_activity": last_activity(task_id, path),
                "scope_drift": scope_drift(task_id, fm),
                "plan_hash_ok": str(fm.get("plan_hash") or "") == c.task_plan_hash(path),
                "links": {"task": c.rel(path), "pr": str(fm.get("pr") or "")},
            }
        )
    return {"updated": iso(now()), "work": work, "violations": violations()}


def roadmap_payload() -> dict[str, Any]:
    counts: dict[str, list[int]] = {}
    for path in c.task_files():
        try:
            fm, _ = c.parse_frontmatter(path)
        except Exception:
            continue
        mid = str(fm.get("milestone") or "")
        counts.setdefault(mid, [0, 0])
        counts[mid][1] += 1
        if str(fm.get("status") or "") == "done":
            counts[mid][0] += 1

    milestones = []
    for mid, item in c.roadmap_milestones().items():
        done, total = counts.get(mid, [0, 0])
        pct = round(done * 100 / total) if total else 0
        milestones.append(
            {
                "id": mid,
                "title": str(item.get("title") or ""),
                "done": done,
                "total": total,
                "pct": pct,
            }
        )
    return {"updated": iso(now()), "milestones": milestones}


def log_lines() -> dict[str, list[str]]:
    """Grupuje handoffy po dacie `updated`; linia logu na handoff."""
    grouped: dict[str, list[str]] = {}
    for path in sorted((c.ROOT / "work" / "handoffs").glob("*.md")):
        try:
            fm, body = c.parse_frontmatter(path)
        except Exception:
            continue
        day = str(fm.get("updated") or "")[:10]
        if not day:
            continue
        owner = str(fm.get("owner") or "?")
        hid = path.stem.split("-", 1)[0]
        status = str(fm.get("status") or "?")
        done = c.normalize(c.sections(body).get("Zrobione", ""))[:60]
        stamp = now().strftime("%H:%M")
        grouped.setdefault(day, []).append(
            f'{stamp} {owner} {hid} {status} "{done}" → {c.rel(path)}'
        )
    return grouped


def append_logs() -> None:
    for day, lines in log_lines().items():
        path = c.ROOT / "ops" / "log" / f"{day}.md"
        existing = c.read_text(path) if path.exists() else ""
        text = existing
        for line in lines:
            marker = f"→ {line.rsplit('→ ', 1)[-1]}"
            if marker not in text:
                text = text.rstrip("\n") + ("\n" if text.strip() else "") + line + "\n"
        if text != existing:
            write(path, text)


def plan_stage_titles() -> dict[str, str]:
    """Mapa E-N -> tytuł etapu z ops/PLAN.md (bez intent_refs)."""
    path = c.ROOT / "ops" / "PLAN.md"
    if not path.exists():
        return {}
    titles: dict[str, str] = {}
    for line in c.read_text(path).splitlines():
        match = re.match(r"- \*\*(E[\d.]+)\*\*\s*(.*)", line)
        if not match:
            continue
        title = re.split(r"\s+[—–-]\s+intent_refs:", match.group(2))[0].strip()
        titles[match.group(1)] = title
    return titles


def current_focus(status: dict[str, Any]) -> list[str]:
    """Blok Current focus: milestone, etap PLAN, zadanie, jawne konflikty źródeł."""
    tasks = c.tasks_by_id()
    roadmap = roadmap_payload()["milestones"]
    stage_titles = plan_stage_titles()
    active = [w for w in status["work"] if w["status"] in ("in_progress", "review")]
    ready = sorted(tid for tid, (_, fm) in tasks.items() if str(fm.get("status")) == "ready")
    focus_id = active[0]["task"] if active else (ready[0] if ready else "")
    focus_fm = tasks[focus_id][1] if focus_id else {}
    first_open = next(
        (m for m in roadmap if m["total"] == 0 or m["done"] < m["total"]),
        roadmap[-1] if roadmap else None,
    )
    milestone_id = str(focus_fm.get("milestone") or "") or (first_open["id"] if first_open else "")
    milestone = next((m for m in roadmap if m["id"] == milestone_id), None)
    stage = str(c.roadmap_milestones().get(milestone_id, {}).get("plan_ref") or "")

    lines = ["## Current focus"]
    if milestone:
        lines.append(
            f"- Milestone: {milestone['id']} {milestone['title']} "
            f"({milestone['done']}/{milestone['total']})"
        )
    if stage:
        lines.append(f"- Etap: {stage} {stage_titles.get(stage, '(brak w PLAN)')}".rstrip())
    if focus_id:
        lines.append(f"- Zadanie: {focus_id}-{focus_fm.get('slug', '')} ({focus_fm.get('status', '?')})")
    else:
        lines.append("- Zadanie: brak otwartego zadania")

    conflicts: list[str] = []
    if milestone_id and milestone is None:
        conflicts.append(f"{milestone_id} nie istnieje w ops/ROADMAP.yaml")
    if first_open and milestone and milestone_id != first_open["id"]:
        conflicts.append(
            f"zadanie {focus_id} jest w {milestone_id}, a pierwszy nieukończony milestone "
            f"to {first_open['id']} [{c.rel(tasks[focus_id][0])} vs ops/ROADMAP.yaml]"
        )
    if stage and stage not in stage_titles:
        conflicts.append(f"{milestone_id}: plan_ref {stage} nie istnieje w ops/PLAN.md")
    lines += [f"- Konflikt: {item}" for item in conflicts]
    return lines


def render_state(status: dict[str, Any], roadmap: dict[str, Any]) -> str:
    tasks = c.tasks_by_id()
    by_status: dict[str, int] = {}
    for _, fm in tasks.values():
        key = str(fm.get("status") or "?")
        by_status[key] = by_status.get(key, 0) + 1

    lines = [
        f"updated: {now().strftime('%Y-%m-%d')}",
        "generated: true",
        "",
        "# STATE",
        "",
        *current_focus(status),
        "",
        "## Gdzie jesteśmy",
    ]
    for item in roadmap["milestones"]:
        lines.append(
            f"- {item['id']} {item['title']}: {item['done']}/{item['total']} zadań ({item['pct']}%)"
        )
    lines += [
        f"- Zadania: {len(tasks)} (done {by_status.get('done', 0)}, "
        f"in_progress {by_status.get('in_progress', 0)}, blocked {by_status.get('blocked', 0)})",
        "",
        "## W toku",
    ]
    current = [w for w in status["work"] if w["status"] in ("in_progress", "review")]
    lines += [f"- {w['task']} {w['status']} {w['milestone']}" for w in current] or ["- brak"]

    lines += ["", "## Zablokowane"]
    blocked = [w for w in status["work"] if w["status"] == "blocked"]
    lines += [f"- {w['task']} {w['title'][:50]}" for w in blocked] or ["- brak"]

    inbox_path = c.ROOT / "ops" / "inbox.yaml"
    open_questions: list[dict[str, Any]] = []
    if inbox_path.exists():
        try:
            data = c.load_yaml(inbox_path)
            open_questions = [
                q
                for q in ((data or {}).get("questions") or [])
                if isinstance(q, dict) and q.get("status") == "open"
            ]
        except Exception:
            pass
    lines += ["", "## Czeka na Ciebie"]
    lines += [f"- {q.get('id')}: {str(q.get('question') or '')[:70]}" for q in open_questions] or [
        "- brak otwartych pytań"
    ]

    lines += ["", "## Alerty"]
    alerts: list[str] = []
    limit = now().timestamp() - STALE_HOURS * 3600
    for w in current:
        try:
            stamp = datetime.strptime(w["last_activity"][:19], "%Y-%m-%dT%H:%M:%S")
            stamp = stamp.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if stamp.timestamp() < limit:
            alerts.append(f"{w['task']} bez aktywności >{STALE_HOURS} h")
    for w in status["work"]:
        if not w["plan_hash_ok"]:
            alerts.append(f"{w['task']} ma niezgodny plan_hash")
        if w["scope_drift"]:
            alerts.append(f"{w['task']} ma scope_drift")
        if not w["milestone"]:
            alerts.append(f"{w['task']} bez milestone")
    if status["violations"]["total"]:
        alerts.append(f"naruszenia w violations.log: {status['violations']['total']}")
    lines += [f"- {alert}" for alert in alerts] or ["- brak"]

    lines += ["", "## Ostatnia aktywność"]
    logs = sorted((c.ROOT / "ops" / "log").glob("*.md"))
    recent: list[str] = []
    if logs:
        recent = [
            ln for ln in c.read_text(logs[-1]).splitlines() if ln.strip()
        ][-5:]
    lines += [f"- {logs[-1].stem}: {ln}" for ln in recent] if logs else ["- brak"]

    lines += ["", "## Licznik naruszeń", f"- {status['violations']['total']} (wg violations.log)"]
    return "\n".join(lines[:60]) + "\n"


def outputs() -> dict[Path, str]:
    status = status_payload()
    roadmap = roadmap_payload()
    inbox_path = c.ROOT / "ops" / "inbox.yaml"
    inbox = c.load_yaml(inbox_path) if inbox_path.exists() else {}
    return {
        c.ROOT / "ops" / "status.json": json.dumps(status, indent=2, ensure_ascii=False, default=str) + "\n",
        c.ROOT / "ops" / "roadmap.json": json.dumps(roadmap, indent=2, ensure_ascii=False, default=str) + "\n",
        c.ROOT / "ops" / "inbox.json": json.dumps(inbox, indent=2, ensure_ascii=False, default=str) + "\n",
        c.ROOT / "work" / "state" / "STATE.md": render_state(status, roadmap),
    }


def _normalized_json(text: str) -> Any:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return text
    if isinstance(data, dict):
        data.pop("updated", None)  # volatile stamp nie oznacza nieświeżości
    return data


def check_outputs() -> int:
    expected = outputs()
    bad = 0
    for path, text in expected.items():
        rel = c.rel(path)
        if not path.exists():
            print(f"{TOOL}: BRAK {rel} (uruchom tools/state)", file=sys.stderr)
            bad += 1
            continue
        existing = c.read_text(path)
        if path.suffix == ".json":
            same = _normalized_json(existing) == _normalized_json(text)
        else:
            same = existing == text
        if not same:
            print(f"{TOOL}: NIESWIEZY {rel}", file=sys.stderr)
            bad += 1
    if bad:
        return 1
    print(f"{TOOL}: check OK (widoki swieze)")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) > 1:
        if argv[1:] == ["--focus"]:
            print("\n".join(current_focus(status_payload())))
            return 0
        if argv[1:] == ["--check"]:
            return check_outputs()
        print("Użycie: tools/state [--check|--focus]", file=sys.stderr)
        return 1
    for path, text in outputs().items():
        write(path, text)
    append_logs()
    print(f"{TOOL}: STATE.md, status.json, roadmap.json, inbox.json, ops/log/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
