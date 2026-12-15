#!/usr/bin/env python3
"""cost: append-only ledger kosztow (work/costs/costs.jsonl).

Koszt unknown jest dozwolony. Nie fabrykujemy liczb.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402

COSTS = c.ROOT / "work" / "costs" / "costs.jsonl"
SOURCES = ("probe", "session", "watchdog", "other")


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _as_number(value: Any, name: str) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} musi byc liczba")
    if number < 0:
        raise ValueError(f"{name} nie moze byc ujemny")
    return number


def validate_record(rec: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(rec, dict):
        return ["rekord nie jest obiektem"]
    ts = rec.get("ts")
    if not isinstance(ts, str) or not ts:
        errors.append("brak ts")
    else:
        try:
            datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except ValueError:
            errors.append(f"ts nie jest ISO: {ts!r}")
    if rec.get("source") not in SOURCES:
        errors.append(f"source musi byc jednym z {SOURCES}")
    if not isinstance(rec.get("model"), str) or not rec["model"].strip():
        errors.append("brak model")
    for key in ("cost", "tokens_in", "tokens_out"):
        value = rec.get(key)
        if value is not None and (not isinstance(value, (int, float)) or value < 0):
            errors.append(f"{key} musi byc liczba >= 0 albo null")
    return errors


def append_cost(
    source: str,
    model: str,
    role: str | None = None,
    task: str | None = None,
    tokens_in: Any = None,
    tokens_out: Any = None,
    cost: Any = None,
    note: str | None = None,
    path: Path | None = None,
) -> dict:
    rec = {
        "ts": _now_iso(),
        "source": source,
        "model": model,
        "role": role,
        "task": task,
        "tokens_in": _as_number(tokens_in, "tokens_in"),
        "tokens_out": _as_number(tokens_out, "tokens_out"),
        "cost": _as_number(cost, "cost"),
        "note": note,
    }
    errors = validate_record(rec)
    if errors:
        raise ValueError("; ".join(errors))
    target = path or COSTS
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def read_costs(path: Path | None = None) -> list[dict]:
    target = path or COSTS
    if not target.exists():
        return []
    out: list[dict] = []
    for line in target.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not validate_record(rec):
            out.append(rec)
    return out


def summarize(records: list[dict], day: str | None = None) -> dict:
    day = day or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    by_model: dict[str, dict] = {}
    known_total = 0.0
    known_count = 0
    today_known = 0.0
    today_count = 0
    for rec in records:
        model = str(rec.get("model") or "?")
        bucket = by_model.setdefault(model, {"count": 0, "cost": 0.0, "unknown": 0})
        bucket["count"] += 1
        cost = rec.get("cost")
        if isinstance(cost, (int, float)):
            bucket["cost"] = round(bucket["cost"] + float(cost), 6)
            known_total += float(cost)
            known_count += 1
            if str(rec.get("ts") or "").startswith(day):
                today_known += float(cost)
                today_count += 1
        else:
            bucket["unknown"] += 1
        if str(rec.get("ts") or "").startswith(day) and not isinstance(cost, (int, float)):
            today_count += 1
    return {
        "records": len(records),
        "cost_total": round(known_total, 6) if known_count else None,
        "cost_unknown": len(records) - known_count,
        "today": day,
        "today_cost": round(today_known, 6) if today_count else None,
        "today_records": today_count,
        "by_model": by_model,
    }


def cmd_append(args: argparse.Namespace) -> int:
    try:
        rec = append_cost(
            args.source, args.model, args.role, args.task, args.tokens_in,
            args.tokens_out, args.cost, args.note,
        )
    except ValueError as exc:
        print(f"cost: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(rec, ensure_ascii=False))
    return 0


def cmd_summary(args: argparse.Namespace) -> int:
    records = read_costs()
    if args.today:
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        records = [r for r in records if str(r.get("ts") or "").startswith(day)]
    data = summarize(records)
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(
            f"cost: rekordy={data['records']} total={data['cost_total']} "
            f"unknown={data['cost_unknown']} today={data['today_cost']} ({data['today_records']} rec)"
        )
        for model, item in sorted(data["by_model"].items()):
            print(f"- {model}: count={item['count']} cost={item['cost']} unknown={item['unknown']}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    records = read_costs()
    if args.limit:
        records = records[-args.limit :]
    for rec in records:
        print(f"{rec.get('ts')} {rec.get('source')} {rec.get('model')} cost={rec.get('cost')} tokens={rec.get('tokens_out')}")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    path = Path(args.file) if args.file else COSTS
    if not path.exists():
        print(f"cost: brak pliku {path}", file=sys.stderr)
        return 1
    bad = 0
    for i, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError as exc:
            print(f"{path.name}:{i}: invalid json: {exc}", file=sys.stderr)
            bad += 1
            continue
        for err in validate_record(rec):
            print(f"{path.name}:{i}: {err}", file=sys.stderr)
            bad += 1
    if bad:
        return 1
    print(f"cost: OK ({path.name})")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="cost", description="Append-only ledger kosztow.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("append")
    p.add_argument("--source", required=True, choices=SOURCES)
    p.add_argument("--model", required=True)
    p.add_argument("--role")
    p.add_argument("--task")
    p.add_argument("--tokens-in")
    p.add_argument("--tokens-out")
    p.add_argument("--cost")
    p.add_argument("--note")
    p.set_defaults(func=cmd_append)

    p = sub.add_parser("summary")
    p.add_argument("--today", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_summary)

    p = sub.add_parser("list")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("validate")
    p.add_argument("--file")
    p.set_defaults(func=cmd_validate)

    args = ap.parse_args(argv[1:])
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
