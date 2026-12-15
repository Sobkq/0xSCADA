#!/usr/bin/env python3
"""rotation: doradza rotacje sesji per model (kontekst = brama, kroki = przypomnienie).

Profil w ops/models/context-profiles.json: defaults + per_model (tylko progi soft/hard).
Jedna kompaktacja na sesje; po niej nastepny limit kontekstu = rotacja.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROFILES = ROOT / "ops" / "models" / "context-profiles.json"
POLICY = ROOT / "ops" / "models-policy.yaml"
ACTIVITY = ROOT / "work" / "state" / "activity.jsonl"
KEYS = ("soft_percent", "hard_percent")


def policy_max_compactions() -> int:
    """Jedno źródło: ops/models-policy.yaml rotation.max_compactions (domyślnie 1)."""
    if not POLICY.exists():
        return 1
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(POLICY.read_text(encoding="utf-8-sig")) or {}
    except Exception:
        return 1
    rotation = data.get("rotation") if isinstance(data, dict) else {}
    try:
        return max(1, int((rotation or {}).get("max_compactions", 1)))
    except (TypeError, ValueError):
        return 1


def load_profiles(path: Path = PROFILES) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("profil musi byc obiektem JSON")
    return data


def save_profiles(data: dict, path: Path = PROFILES) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _merge(base: dict, extra: dict | None) -> dict:
    out = dict(base)
    if isinstance(extra, dict):
        for key, value in extra.items():
            if key in KEYS:
                out[key] = value
    return out


def merge_profile(data: dict, model: str, tier: str | None = None) -> dict:
    """defaults <- per_model. `tier` zostaje dla zgodnosci API, ale nie zmienia progow."""
    profile = _merge(data.get("defaults") or {}, None)
    profile = _merge(profile, (data.get("per_model") or {}).get(model) or {})
    profile["model"] = model
    profile["tier"] = tier
    validate_profile(profile)
    return profile


def validate_profile(profile: dict) -> None:
    soft = int(profile["soft_percent"])
    hard = int(profile["hard_percent"])
    if not (0 < soft < hard <= 100):
        raise ValueError(f"wymagane 0 < soft < hard <= 100, jest {soft}/{hard}")


def advise(profile: dict, steps: int, context_percent: float | None, safe_boundary: bool,
           compactions: int = 0, max_compactions: int | None = None) -> dict:
    """Zwraca decyzje rotacji. Nie zabija sesji - to doradca."""
    soft = float(profile["soft_percent"])
    hard = float(profile["hard_percent"])
    limit = int(
        max_compactions if max_compactions is not None
        else profile.get("max_compactions", policy_max_compactions())
    )
    steps = max(0, int(steps))
    compactions = max(0, int(compactions))
    ctx = None if context_percent is None else max(0.0, float(context_percent))

    result = {
        "model": profile.get("model"),
        "tier": profile.get("tier"),
        "steps": steps,
        "compactions": compactions,
        "max_compactions": limit,
        "context_percent": ctx,
        "safe_boundary": bool(safe_boundary),
        "rotate": False,
        "force": False,
        "reason": "below-threshold",
        "profile": {k: profile.get(k) for k in KEYS},
    }

    if ctx is not None and ctx >= hard:
        result.update(rotate=True, force=True, reason="hard-context")
        return result

    if ctx is not None and ctx >= soft:
        if compactions >= limit:
            if safe_boundary:
                result.update(rotate=True, reason="compaction-limit")
            else:
                result.update(reason="compaction-limit-wait-boundary")
            return result
        if safe_boundary:
            result.update(rotate=True, reason="soft-context")
        else:
            result.update(reason="soft-context-wait-boundary")
        return result

    return result


def latest_activity(path: Path, session: str) -> dict | None:
    if not path.exists():
        return None
    found = None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if str(rec.get("session_id")) == str(session):
            found = rec
    return found


def advise_from_activity(data: dict, path: Path, session: str, safe_boundary: bool) -> dict:
    rec = latest_activity(path, session)
    if rec is None:
        raise ValueError(f"brak rekordu activity dla sesji {session}")
    model = str(rec.get("model") or "")
    if not model:
        raise ValueError(f"sesja {session} nie ma modelu w activity")
    profile = merge_profile(data, model, rec.get("tier"))
    decision = advise(
        profile,
        int(rec.get("steps") or 0),
        rec.get("context_percent"),
        safe_boundary,
        compactions=int(rec.get("compactions") or 0),
    )
    decision["session_id"] = session
    decision["activity"] = {
        k: rec.get(k) for k in ("model", "tier", "state", "steps", "context_percent", "compactions", "fork", "last_activity")
    }
    return decision


def _fmt(profile: dict) -> str:
    return (
        f"{profile.get('model')}: soft={profile.get('soft_percent')}% "
        f"hard={profile.get('hard_percent')}%"
    )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="rotation", description="Profil kontekstu i doradca rotacji per model.")
    parser.add_argument("--show", action="store_true", help="Pokaz profile (domyslnie).")
    parser.add_argument("--advise", action="store_true", help="Doradz, czy rotowac (JSON).")
    parser.add_argument("--from-activity", action="store_true", help="Uzyj najnowszego rekordu activity dla --session.")
    parser.add_argument("--session", help="ID sesji (z --from-activity).")
    parser.add_argument("--activity", help="Sciezka activity.jsonl (domyslnie work/state/activity.jsonl).")
    parser.add_argument("--model", help="provider/model")
    parser.add_argument("--tier", choices=("fast", "deep"), help="Tier zadania (etykieta).")
    parser.add_argument("--steps", type=int, default=0, help="Liczba krokow narzedziowych (przypomnienie).")
    parser.add_argument("--context-percent", type=float, default=None, help="Zajete okno kontekstu w %% (jezeli znane).")
    parser.add_argument("--compactions", type=int, default=0, help="Liczba kompaktacji w sesji.")
    parser.add_argument("--max-compactions", type=int, default=None, help="Nadpisz limit z models-policy.")
    parser.add_argument("--safe-boundary", action="store_true", help="Czy jest bezpieczna granica (task/handoff/review done).")
    parser.add_argument("--set", action="store_true", help="Zapisz profil modelu.")
    parser.add_argument("--reset", action="store_true", help="Usun profil modelu.")
    parser.add_argument("--soft", type=int)
    parser.add_argument("--hard", type=int)
    args = parser.parse_args(argv[1:])

    try:
        data = load_profiles()
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"rotation: nie mozna wczytac profilu: {exc}", file=sys.stderr)
        return 1

    if args.set or args.reset:
        if not args.model:
            print("rotation: --set/--reset wymaga --model", file=sys.stderr)
            return 1
        per_model = data.setdefault("per_model", {})
        if args.reset:
            per_model.pop(args.model, None)
        else:
            entry = dict(per_model.get(args.model) or {})
            if args.soft is not None:
                entry["soft_percent"] = args.soft
            if args.hard is not None:
                entry["hard_percent"] = args.hard
            per_model[args.model] = entry
        try:
            merge_profile(data, args.model, args.tier)
            save_profiles(data)
        except (ValueError, OSError) as exc:
            print(f"rotation: blad zapisu: {exc}", file=sys.stderr)
            return 1
        print(f"rotation: zapisano {args.model}")
        return 0

    if args.from_activity:
        if not args.session:
            print("rotation: --from-activity wymaga --session", file=sys.stderr)
            return 1
        path = Path(args.activity) if args.activity else ACTIVITY
        try:
            decision = advise_from_activity(data, path, args.session, args.safe_boundary)
        except ValueError as exc:
            print(f"rotation: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(decision, ensure_ascii=False, indent=2))
        return 0

    if args.advise:
        if not args.model:
            print("rotation: --advise wymaga --model", file=sys.stderr)
            return 1
        try:
            profile = merge_profile(data, args.model, args.tier)
        except ValueError as exc:
            print(f"rotation: {exc}", file=sys.stderr)
            return 1
        decision = advise(profile, args.steps, args.context_percent, args.safe_boundary,
                          args.compactions, args.max_compactions)
        print(json.dumps(decision, ensure_ascii=False, indent=2))
        return 0

    print(_fmt(merge_profile(data, "<defaults>", None)))
    for model in sorted((data.get("per_model") or {}).keys()):
        print(_fmt(merge_profile(data, model, None)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
