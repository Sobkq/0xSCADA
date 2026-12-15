#!/usr/bin/env python3
"""event: append-only dziennik zdarzen protokolu (work/events/events.jsonl).

Jeden JSON na linie. Bez edycji historii. Waliduje schemat przy zapisie i odczycie.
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

EVENTS = c.ROOT / "work" / "events" / "events.jsonl"
TYPES = (
    "approval",
    "task_status",
    "handoff",
    "review",
    "model_change",
    "rotation",
    "decision",
    "push",
    "violation",
    "note",
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pairs(values: list[str] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in values or []:
        if "=" not in raw:
            raise ValueError(f"oczekiwano key=value, jest: {raw!r}")
        key, value = raw.split("=", 1)
        key = key.strip()
        if not key:
            raise ValueError(f"pusty klucz w: {raw!r}")
        out[key] = value.strip()
    return out


def validate_event(rec: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(rec, dict):
        return ["event nie jest obiektem"]
    ts = rec.get("ts")
    if not isinstance(ts, str) or not ts:
        errors.append("brak ts")
    else:
        try:
            datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except ValueError:
            errors.append(f"ts nie jest ISO: {ts!r}")
    if rec.get("type") not in TYPES:
        errors.append(f"type musi byc jednym z {TYPES}")
    if not isinstance(rec.get("actor"), str) or not rec["actor"].strip():
        errors.append("brak actor")
    for key in ("refs", "data"):
        if key in rec and not isinstance(rec[key], dict):
            errors.append(f"{key} musi byc obiektem")
    if "evidence" in rec and not (
        isinstance(rec["evidence"], list) and all(isinstance(x, str) for x in rec["evidence"])
    ):
        errors.append("evidence musi byc lista stringow")
    return errors


def append_event(
    event_type: str,
    actor: str,
    refs: dict | None = None,
    data: dict | None = None,
    evidence: list[str] | None = None,
    path: Path | None = None,
) -> dict:
    rec = {
        "ts": _now_iso(),
        "type": event_type,
        "actor": actor,
        "refs": refs or {},
        "data": data or {},
        "evidence": evidence or [],
    }
    errors = validate_event(rec)
    if errors:
        raise ValueError("; ".join(errors))
    target = path or EVENTS
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def read_events(path: Path | None = None) -> list[dict]:
    target = path or EVENTS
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
        if not validate_event(rec):
            out.append(rec)
    return out


def cmd_append(args: argparse.Namespace) -> int:
    try:
        rec = append_event(
            args.type, args.actor, _pairs(args.ref), _pairs(args.data), args.evidence or []
        )
    except ValueError as exc:
        print(f"event: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(rec, ensure_ascii=False))
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    events = read_events()
    if args.type:
        events = [e for e in events if e.get("type") == args.type]
    if args.limit:
        events = events[-args.limit :]
    if args.json:
        print(json.dumps(events, ensure_ascii=False, indent=2))
    else:
        for e in events:
            refs = " ".join(f"{k}={v}" for k, v in (e.get("refs") or {}).items())
            print(f"{e.get('ts')} {e.get('type')} {e.get('actor')} {refs}".rstrip())
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    path = Path(args.file) if args.file else EVENTS
    if not path.exists():
        print(f"event: brak pliku {path}", file=sys.stderr)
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
        for err in validate_event(rec):
            print(f"{path.name}:{i}: {err}", file=sys.stderr)
            bad += 1
    if bad:
        return 1
    print(f"event: OK ({path.name})")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="event", description="Append-only dziennik zdarzen.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("append")
    p.add_argument("--type", required=True, choices=TYPES)
    p.add_argument("--actor", required=True)
    p.add_argument("--ref", action="append", default=[], metavar="KEY=VALUE")
    p.add_argument("--data", action="append", default=[], metavar="KEY=VALUE")
    p.add_argument("--evidence", action="append", default=[], metavar="PATH")
    p.set_defaults(func=cmd_append)

    p = sub.add_parser("list")
    p.add_argument("--type", choices=TYPES)
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("validate")
    p.add_argument("--file")
    p.set_defaults(func=cmd_validate)

    args = ap.parse_args(argv[1:])
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
