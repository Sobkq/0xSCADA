#!/usr/bin/env python3
"""activity: tanie zapisy stanu sesji (zero tokenow). Uzywane przez main/orkiestrator.

Plik: work/state/activity.jsonl (append-only, jeden JSON per linia).
Dziecko (worker) NIE zapisuje stanu (moze byc zawieszone). Zapisuje rodzic (main).

Komendy:
  write    --session ID --role ROLE [--parent ID] --model M [--fork F-NNNN] [--compactions N] --state running --event delegated
  touch    --session ID [--event progress]
  done     --session ID [--result ok|blocked|partial]
  hang     --session ID [--reason "stall/timeout"]
  exhausted --session ID [--error "rate limit"]
  list     [--state running|done|...] [--json]
  prune    [--days N]   usun rekordy starsze niz N dni
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACTIVITY = ROOT / "work" / "state" / "activity.jsonl"


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_lines() -> list[dict]:
    if not ACTIVITY.exists():
        return []
    out = []
    for line in ACTIVITY.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def _write_line(rec: dict) -> None:
    ACTIVITY.parent.mkdir(parents=True, exist_ok=True)
    with ACTIVITY.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def _find_latest(session_id: str) -> dict | None:
    found = None
    for rec in _read_lines():
        if str(rec.get("session_id")) == str(session_id):
            found = rec
    return found


def cmd_write(args: argparse.Namespace) -> int:
    rec = {
        "session_id": args.session,
        "role": args.role,
        "parent_id": args.parent,
        "model": args.model,
        "state": args.state or "running",
        "event": args.event or "delegated",
        "last_activity": _now_iso(),
        "ts": _now_iso(),
    }
    if args.detail:
        rec["detail"] = args.detail
    for key in ("steps", "context_percent", "tier", "compactions", "fork"):
        value = getattr(args, key, None)
        if value is not None:
            rec[key] = value
    _write_line(rec)
    print(f"activity: zapisano {args.session} state={rec['state']} parent={args.parent}")
    return 0


def cmd_touch(args: argparse.Namespace) -> int:
    rec = _find_latest(args.session)
    if not rec:
        print(f"activity: brak rekordu dla {args.session}", file=sys.stderr)
        return 1
    rec["last_activity"] = _now_iso()
    rec["event"] = args.event or "progress"
    rec["ts"] = _now_iso()
    if args.detail:
        rec["detail"] = args.detail
    for key in ("steps", "context_percent", "compactions", "fork"):
        value = getattr(args, key, None)
        if value is not None:
            rec[key] = value
    _write_line(rec)
    print(f"activity: touched {args.session}")
    return 0


def cmd_done(args: argparse.Namespace) -> int:
    rec = _find_latest(args.session)
    if not rec:
        print(f"activity: brak rekordu dla {args.session}", file=sys.stderr)
        return 1
    rec["state"] = "done"
    rec["result"] = args.result or "ok"
    rec["last_activity"] = _now_iso()
    rec["event"] = "done"
    rec["ts"] = _now_iso()
    if args.detail:
        rec["detail"] = args.detail
    _write_line(rec)
    print(f"activity: done {args.session} result={rec['result']}")
    return 0


def cmd_hang(args: argparse.Namespace) -> int:
    rec = _find_latest(args.session)
    if not rec:
        print(f"activity: brak rekordu dla {args.session}", file=sys.stderr)
        return 1
    rec["state"] = "hung"
    rec["reason"] = args.reason or "stall/timeout"
    rec["last_activity"] = rec.get("last_activity") or _now_iso()
    rec["event"] = "hang"
    rec["ts"] = _now_iso()
    if args.detail:
        rec["detail"] = args.detail
    _write_line(rec)
    print(f"activity: hang {args.session} reason={rec['reason']}")
    return 0


def cmd_exhausted(args: argparse.Namespace) -> int:
    rec = _find_latest(args.session)
    if not rec:
        # create minimal record
        rec = {"session_id": args.session, "role": args.role or "unknown", "parent_id": args.parent, "model": args.model, "state": "running", "last_activity": _now_iso(), "ts": _now_iso()}
    rec["state"] = "exhausted"
    rec["error"] = args.error or "rate limit / quota"
    rec["event"] = "exhausted"
    rec["last_activity"] = rec.get("last_activity") or _now_iso()
    rec["ts"] = _now_iso()
    if args.detail:
        rec["detail"] = args.detail
    _write_line(rec)
    print(f"activity: exhausted {args.session} error={rec['error']}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    recs = _read_lines()
    # dedupe: keep latest per session
    latest = {}
    for r in recs:
        sid = str(r.get("session_id") or "")
        if sid:
            latest[sid] = r
    rows = list(latest.values())
    if args.state:
        rows = [r for r in rows if str(r.get("state", "")).lower() == args.state.lower()]
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        for r in rows:
            print(f"{r.get('session_id')}  role={r.get('role')}  state={r.get('state')}  model={r.get('model')}  parent={r.get('parent_id')}  last={r.get('last_activity')}")
    return 0


def cmd_prune(args: argparse.Namespace) -> int:
    days = args.days or 7
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    recs = _read_lines()
    kept = []
    removed = 0
    for r in recs:
        ts = r.get("last_activity") or r.get("ts")
        try:
            dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        except Exception:
            kept.append(r)
            continue
        if dt >= cutoff:
            kept.append(r)
        else:
            removed += 1
    ACTIVITY.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in kept), encoding="utf-8")
    print(f"activity: pruned {removed} records older than {days} days")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="activity", description="Zapis stanu sesji (zero tokenow)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("write")
    p.add_argument("--session", required=True)
    p.add_argument("--role", required=True)
    p.add_argument("--parent", default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--state", default="running")
    p.add_argument("--event", default="delegated")
    p.add_argument("--detail", default=None)
    p.add_argument("--tier", default=None)
    p.add_argument("--steps", type=int, default=None)
    p.add_argument("--context-percent", type=float, default=None)
    p.add_argument("--compactions", type=int, default=None)
    p.add_argument("--fork", default=None)
    p.set_defaults(func=cmd_write)

    p = sub.add_parser("touch")
    p.add_argument("--session", required=True)
    p.add_argument("--event", default="progress")
    p.add_argument("--detail", default=None)
    p.add_argument("--steps", type=int, default=None)
    p.add_argument("--context-percent", type=float, default=None)
    p.add_argument("--compactions", type=int, default=None)
    p.add_argument("--fork", default=None)
    p.set_defaults(func=cmd_touch)

    p = sub.add_parser("done")
    p.add_argument("--session", required=True)
    p.add_argument("--result", default="ok")
    p.add_argument("--detail", default=None)
    p.set_defaults(func=cmd_done)

    p = sub.add_parser("hang")
    p.add_argument("--session", required=True)
    p.add_argument("--reason", default="stall/timeout")
    p.add_argument("--detail", default=None)
    p.set_defaults(func=cmd_hang)

    p = sub.add_parser("exhausted")
    p.add_argument("--session", required=True)
    p.add_argument("--role", default=None)
    p.add_argument("--parent", default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--error", default="rate limit / quota")
    p.add_argument("--detail", default=None)
    p.set_defaults(func=cmd_exhausted)

    p = sub.add_parser("list")
    p.add_argument("--state", default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("prune")
    p.add_argument("--days", type=int, default=7)
    p.set_defaults(func=cmd_prune)

    args = ap.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
