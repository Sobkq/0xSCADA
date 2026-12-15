#!/usr/bin/env python3
"""vision: agreguje brief/intencje/taski/handoffy/reviewy/modele do widoku "Wizja".

Zero wywolan LLM. Czyta pliki repo i zwraca JSON dla tools/debug-panel.html / /api/vision.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from lib import modelinfo as mi

ROOT = Path(__file__).resolve().parent.parent
PLACEHOLDER = "<provider>/<model>"
SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except OSError:
        return ""


def _yaml(path: Path, default: Any) -> Any:
    text = _read(path)
    if not text:
        return default
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(text)
        return default if data is None else data
    except Exception:
        return default


def _body(path: Path) -> str:
    text = _read(path)
    return text.split("---", 2)[-1] if text.startswith("---") else text


def _front(path: Path) -> dict:
    text = _read(path)
    if not text.startswith("---"):
        return {}
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(parts[1]) or {}
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _norm_id(value: Any) -> str:
    text = "" if value is None else str(value).strip().strip('"')
    return text.zfill(4) if text.isdigit() else text


def _as_list(value: Any) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _rel(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _section(body: str, heading_part: str) -> str:
    collecting = False
    out: list[str] = []
    for line in body.splitlines():
        if line.startswith("## "):
            collecting = heading_part.lower() in line.lower()
            continue
        if collecting:
            out.append(line)
    return "\n".join(out).strip()


def _items(body: str, marker: str) -> list[dict]:
    out = []
    pattern = re.compile(r"^\s*[-*]\s+(" + re.escape(marker) + r"-\d{2})\b[:\s]*(.*)$")
    for line in body.splitlines():
        m = pattern.match(line)
        if m:
            out.append({"id": m.group(1), "text": m.group(2).strip()})
    return out


def load_brief(root: Path) -> dict:
    path = root / "ops" / "intent" / "APPLICATION_BRIEF.md"
    text = _read(path)
    if not text:
        return {"exists": False, "path": _rel(path, root), "status": "missing", "version": None,
                "must_have": [], "extension_points": [], "non_goals": []}
    fm, body = _front(path), text.split("---", 2)[-1] if text.startswith("---") else text
    must = _items(body, "M")
    ext = []
    for item in _items(body, "X"):
        status = "unknown"
        m = re.search(r"status:\s*([a-z-]+)", item["text"], re.IGNORECASE)
        if m:
            status = m.group(1).lower()
        ext.append({**item, "status": status})
    non_goals = [ln.strip("- ").strip() for ln in _section(body, "non-goals").splitlines() if ln.strip().startswith("-")]
    version = fm.get("id") or fm.get("version")
    approved = fm.get("approved")
    return {
        "exists": True,
        "path": _rel(path, root),
        "status": str(fm.get("status") or "draft"),
        "version": str(version) if version is not None else None,
        "approved": str(approved) if approved is not None else None,
        "must_have": must,
        "extension_points": ext,
        "non_goals": non_goals,
    }


def load_interpretation(root: Path) -> dict:
    paths = sorted((root / "work" / "interpretations").glob("INT-*.md"))
    best: dict | None = None
    for path in paths:
        fm = _front(path)
        rec = {
            "exists": True,
            "id": str(fm.get("id") or path.stem),
            "status": str(fm.get("status") or "draft"),
            "brief": str(fm.get("brief") or ""),
            "model_used": str(fm.get("model_used") or ""),
            "approved_by": str(fm.get("approved_by")) if fm.get("approved_by") is not None else None,
            "updated": str(fm.get("updated") or ""),
            "path": _rel(path, root),
            "clauses": {},
            "summary": "",
        }
        body = _body(path)
        rec["summary"] = _section(body, "Moje rozumienie")
        for line in _section(body, "Klauzule").splitlines():
            m = re.match(r"^\s*[-*]\s*([MI]-\d{2,3})\s*:\s*(.*)$", line)
            if m:
                rec["clauses"][m.group(1)] = m.group(2).strip()
        if best is None or rec["updated"] >= best["updated"]:
            best = rec
    return best or {
        "exists": False, "id": None, "status": "missing", "brief": "",
        "model_used": "", "approved_by": None, "updated": "", "path": None,
        "clauses": {}, "summary": "",
    }


def load_intent(root: Path) -> dict:
    path = root / "ops" / "INTENT.md"
    clauses = []
    for line in _read(path).splitlines():
        m = re.search(r"\*\*(I-\d{3})\*\*\s*(.*)", line)
        if m:
            text = re.sub(r"\((MUST|SHOULD|MAY)\)", "", m.group(2)).strip()
            clauses.append({"id": m.group(1), "text": text[:240]})
    return {"path": _rel(path, root), "clauses": clauses}


def load_tasks(root: Path) -> list[dict]:
    tasks = []
    for path in sorted((root / "work" / "tasks").glob("*.md")):
        fm = _front(path)
        if not fm:
            continue
        tasks.append({
            "id": _norm_id(fm.get("id") or path.name[:4]),
            "slug": fm.get("slug") or path.stem,
            "status": str(fm.get("status") or "unknown"),
            "milestone": str(fm.get("milestone") or "?"),
            "intent_refs": [str(x) for x in _as_list(fm.get("intent_refs"))],
            "tier": fm.get("tier"),
            "updated": str(fm.get("updated") or ""),
            "path": _rel(path, root),
        })
    return tasks


def load_handoffs(root: Path) -> list[dict]:
    latest: dict[str, dict] = {}
    for path in sorted((root / "work" / "handoffs").glob("*.md")):
        fm = _front(path)
        if not fm:
            continue
        htype = str(fm.get("type") or "?")
        hid = _norm_id(fm.get("id") or path.stem)
        key = f"{htype}:{hid}"
        rec = {
            "key": key, "type": htype, "id": hid,
            "status": str(fm.get("status") or ""),
            "sha": str(fm.get("sha") or ""),
            "docs_status": str(fm.get("docs_status") or ""),
            "model_used": str(fm.get("model_used") or ""),
            "updated": str(fm.get("updated") or ""),
            "path": _rel(path, root),
        }
        if key not in latest or rec["updated"] >= latest[key]["updated"]:
            latest[key] = rec
    return sorted(latest.values(), key=lambda r: r["key"])


def load_reviews(root: Path) -> list[dict]:
    latest: dict[str, dict] = {}
    for path in sorted((root / "work" / "reviews").glob("*.md")):
        fm = _front(path)
        if not fm:
            continue
        stream = _norm_id(fm.get("stream") or re.sub(r"^stream-(\d+).*", r"\1", path.stem))
        rec = {
            "stream": stream,
            "verdict": str(fm.get("verdict") or "unknown"),
            "reviewed_sha": str(fm.get("reviewed_sha") or ""),
            "updated": str(fm.get("updated") or ""),
            "path": _rel(path, root),
        }
        if stream not in latest or rec["updated"] >= latest[stream]["updated"]:
            latest[stream] = rec
    return sorted(latest.values(), key=lambda r: r["stream"])


def load_assumptions(root: Path) -> list[dict]:
    data = _yaml(root / "ops" / "intent" / "ASSUMPTIONS.yaml", [])
    if isinstance(data, dict):
        data = data.get("assumptions") or []
    out = []
    for item in data if isinstance(data, list) else []:
        if isinstance(item, dict) and item.get("id"):
            out.append({
                "id": str(item.get("id")),
                "text": str(item.get("text") or ""),
                "status": str(item.get("status") or "unverified"),
                "impact": str(item.get("impact") or "unknown"),
                "test": str(item.get("test") or ""),
            })
    return out


def load_inbox(root: Path) -> list[dict]:
    data = _yaml(root / "ops" / "inbox.yaml", {})
    questions = data.get("questions") if isinstance(data, dict) else data
    out = []
    for q in questions if isinstance(questions, list) else []:
        if isinstance(q, dict):
            out.append({
                "id": str(q.get("id") or "?"),
                "question": str(q.get("question") or ""),
                "status": str(q.get("status") or "open"),
                "from": str(q.get("from") or ""),
            })
    return out


def load_models(root: Path) -> dict:
    models = mi.load_role_models(root / "opencode.jsonc")
    roles_policy = mi.load_policy_roles(root / "ops" / "models-policy.yaml")
    profiles = mi.load_context_profiles(root / "ops" / "models" / "context-profiles.json")
    activity = mi.load_activity_summary(root / "work" / "state" / "activity.jsonl")
    roles = []
    for role in mi.ROLES:
        policy_entry = roles_policy.get(role) if isinstance(roles_policy, dict) else None
        model = models.get(role)
        profile = None
        if model:
            try:
                from rotation import merge_profile  # lokalny import: wspolny resolver

                profile = merge_profile(profiles, model)
            except Exception:
                profile = (profiles.get("per_model") or {}).get(model)
        roles.append({
            "role": role,
            "model": model,
            "fallbacks": mi.fallbacks_for_role(roles_policy, role),
            "policy_model": policy_entry.get("provider_model") if isinstance(policy_entry, dict) else None,
            "context_profile": profile,
        })
    cost_today = None
    cost_note = "Brak ledgera kosztów; koszt unknown."
    try:
        from cost import read_costs, summarize  # lokalny import: wspolny ledger

        cost_records = read_costs(root / "work" / "costs" / "costs.jsonl")
        if cost_records:
            cost_data = summarize(cost_records)
            cost_today = cost_data["today_cost"]
            cost_note = (
                f"Koszt dziś: {cost_today if cost_today is not None else 'unknown'}"
                f" · rekordów: {len(cost_records)}"
            )
    except Exception:
        pass
    return {
        "roles": roles,
        "activity": {"exists": activity["exists"], "counts": activity["counts"], "sessions": len(activity["sessions"])},
        "cost_today": cost_today,
        "cost_note": cost_note,
        "profiles_path": _rel(root / "ops" / "models" / "context-profiles.json", root),
        "context_defaults": profiles.get("defaults"),
        "context_per_model": profiles.get("per_model"),
    }


def build_vision(root: Path | None = None) -> dict:
    root = (root or ROOT).resolve()
    brief = load_brief(root)
    interpretation = load_interpretation(root)
    intent = load_intent(root)
    tasks = load_tasks(root)
    handoffs = load_handoffs(root)
    reviews = load_reviews(root)
    assumptions = load_assumptions(root)
    inbox = load_inbox(root)
    models = load_models(root)

    handoff_by_key = {h["key"]: h for h in handoffs}
    review_by_stream = {r["stream"]: r for r in reviews}
    clause_ids = {c["id"] for c in intent["clauses"]}
    must_ids = {m["id"] for m in brief["must_have"]}

    coverage: dict[str, list[str]] = {}
    for task in tasks:
        for ref in task["intent_refs"]:
            coverage.setdefault(ref, []).append(task["id"])

    conflicts: list[dict] = []
    risks: list[dict] = []

    for task in tasks:
        handoff = handoff_by_key.get(f"task:{task['id']}")
        if task["status"] == "done" and not handoff:
            conflicts.append({"kind": "done-without-handoff", "ref": task["id"],
                              "detail": f"Task {task['id']} ma status done, ale brak handoffu task."})
        if handoff and handoff["sha"] and not SHA_RE.match(handoff["sha"]):
            conflicts.append({"kind": "invalid-handoff-sha", "ref": task["id"],
                              "detail": f"Handoff {handoff['path']} ma sha '{handoff['sha']}' (nie commit)."})
        for ref in task["intent_refs"]:
            if ref not in clause_ids and ref not in must_ids:
                conflicts.append({"kind": "unknown-intent-ref", "ref": ref,
                                  "detail": f"Task {task['id']} wskazuje {ref}, którego nie ma w INTENT ani briefie."})

    for review in review_by_stream.values():
        stream_handoff = handoff_by_key.get(f"stream:{review['stream']}")
        if stream_handoff and review["reviewed_sha"] and stream_handoff["sha"] \
                and review["reviewed_sha"] != stream_handoff["sha"]:
            conflicts.append({"kind": "stale-review", "ref": review["stream"],
                              "detail": f"Review {review['path']} reviewed_sha={review['reviewed_sha']} "
                                        f"!= handoff sha={stream_handoff['sha']}."})

    for mid in sorted(must_ids):
        if mid not in coverage:
            risks.append({"kind": "uncovered-must-have", "ref": mid,
                          "detail": f"Must-have {mid} nie ma żadnego taska."})
        elif not any(handoff_by_key.get(f"task:{tid}") for tid in coverage[mid]):
            risks.append({"kind": "must-have-without-evidence", "ref": mid,
                          "detail": f"Must-have {mid} ma taski, ale brak handoffu/dowodu."})

    for clause in intent["clauses"]:
        if clause["id"] not in coverage and clause["id"] not in must_ids:
            risks.append({"kind": "unreferenced-intent", "ref": clause["id"],
                          "detail": f"Klauzula {clause['id']} nie jest wskazana przez żaden task."})

    for a in assumptions:
        if a["status"] == "unverified" and a["impact"] == "high":
            risks.append({"kind": "high-unverified-assumption", "ref": a["id"],
                          "detail": f"Założenie {a['id']} niezweryfikowane, wpływ wysoki: {a['text'][:120]}"})

    for role in models["roles"]:
        model, policy_model = role["model"], role["policy_model"]
        if model and policy_model and policy_model != PLACEHOLDER and model != policy_model:
            conflicts.append({"kind": "model-source-mismatch", "ref": role["role"],
                              "detail": f"{role['role']}: opencode.jsonc={model}, policy={policy_model}."})

    reasons: list[str] = []
    hard = [c for c in conflicts if c["kind"] in ("done-without-handoff", "stale-review", "invalid-handoff-sha")]
    if not brief["exists"]:
        level = "low"
        reasons.append("Brak APPLICATION_BRIEF.")
    elif hard:
        level = "low"
        reasons.append(f"Konflikty dowodów: {len(hard)}.")
    elif conflicts:
        level = "medium"
        reasons.append(f"Ostrzeżenia źródeł: {len(conflicts)}.")
    elif brief["status"] != "approved":
        level = "medium"
        reasons.append("Brief niezatwierdzony.")
    elif risks:
        level = "medium"
        reasons.append(f"Ryzyka: {len(risks)}.")
    else:
        level = "high"
        reasons.append("Brief zatwierdzony, brak konfliktów i luk.")

    by_milestone: dict[str, dict] = {}
    for task in tasks:
        m = by_milestone.setdefault(task["milestone"], {"total": 0, "done": 0})
        m["total"] += 1
        if task["status"] == "done":
            m["done"] += 1
    status_counts: dict[str, int] = {}
    for task in tasks:
        status_counts[task["status"]] = status_counts.get(task["status"], 0) + 1

    return {
        "ok": True,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "root": root.as_posix(),
        "sources": {
            "brief": brief["exists"], "interpretation": interpretation["exists"],
            "assumptions": len(assumptions), "tasks": len(tasks),
            "handoffs": len(handoffs), "reviews": len(reviews), "inbox": len(inbox),
            "models": len(models["roles"]),
        },
        "brief": brief,
        "interpretation": interpretation,
        "intent": {
            "path": intent["path"],
            "clauses": [
                {**c, "tasks": coverage.get(c["id"], []),
                 "status": "covered" if any(handoff_by_key.get(f"task:{t}") for t in coverage.get(c["id"], []))
                 else ("in-progress" if coverage.get(c["id"]) else "unreferenced")}
                for c in intent["clauses"]
            ],
            "must_have": [
                {**m, "tasks": coverage.get(m["id"], []),
                 "status": "covered" if any(handoff_by_key.get(f"task:{t}") for t in coverage.get(m["id"], []))
                 else ("in-progress" if coverage.get(m["id"]) else "unreferenced")}
                for m in brief["must_have"]
            ],
        },
        "tasks": tasks,
        "progress": {
            "tasks_total": len(tasks),
            "status_counts": status_counts,
            "by_milestone": by_milestone,
        },
        "assumptions": assumptions,
        "questions": [q for q in inbox if q["status"] == "open"],
        "models": models,
        "conflicts": conflicts,
        "risks": risks,
        "confidence": {"level": level, "reasons": reasons},
    }


def _summary(data: dict) -> str:
    reasons = "; ".join(data["confidence"]["reasons"])
    lines = [f"Wizja: pewność={data['confidence']['level']} ({reasons})"]
    lines.append(f"Brief: {data['brief']['status']} · must-have={len(data['brief']['must_have'])} · X={len(data['brief']['extension_points'])}")
    p = data["progress"]
    lines.append(f"Taski: {p['tasks_total']} · statusy={p['status_counts']}")
    lines.append(f"Konflikty: {len(data['conflicts'])} · Ryzyka: {len(data['risks'])} · Pytania: {len(data['questions'])}")
    lines.append(f"Modele: {len(data['models']['roles'])} ról · activity={data['models']['activity']['counts']}")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="vision", description="Agreguje widok Wizji (bez LLM).")
    parser.add_argument("--root", default=None, help="Katalog repo (domyslnie to repo).")
    parser.add_argument("--summary", action="store_true", help="Krotkie podsumowanie tekstowe.")
    args = parser.parse_args(argv[1:])
    root = Path(args.root).resolve() if args.root else None
    data = build_vision(root)
    if args.summary:
        print(_summary(data))
    else:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
