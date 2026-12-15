#!/usr/bin/env python3
"""model-watch v1 (stock-repo).

Wykrywanie dostępności modelu + zawieszonych sesji + 'rodzic czeka na podagenta'.

TRZY TRYBY UŻYCIA (opisane też w raporcie polem `modes`/`usage_modes`):
- na zawołanie (CLI): `--activity`, `--check-cli`, `--check-availability`,
  `--self-test`, `--demo`; operator wywołuje i czyta raport;
- przed użyciem (bramka): `pre_delegation_gate(...)` / `--pre-delegation`
  (`--gate`) wywoływana PRZED delegacją; brief delegacji wywołuje bramkę przed
  zleceniem workera; bez zmiany `.opencode/skills/delegate-work/SKILL.md`;
- okresowo (adapter): `periodic_adapter(...)` / `--periodic` zwraca opis
  wywołania dla ZEWNĘTRZNEGO harmonogramu; domyślnie `enabled: false`; to
  narzędzie NIE uruchamia schedulera, pętli ani oczekiwania.

UCZCIWIE (nie udawaj):
- to jest raport, NIE automatyka; domyślnie NIC nie zmieniamy, nie zabijamy sesji,
  nie restartujemy podagenta, nie zmieniamy modelu, nie pushujemy, nie auto-approve,
  nie omijamy `deny`, nie ukrywamy podmiany, nie zmieniamy celu/scope/kryteriów.
- polityka: ops/models-policy.yaml (templates/models-policy.yaml); `enabled=false`,
  `manual_override`, fallback `ask`; guardrails wymuszone w kodzie.
- `opencode-cli` NIE jest twierdzone jako działające; CLI honest: `unknown`;
  NIE twierdzimy dostępności modelu ani quota; `session.*` NIE zweryfikowane;
  NIE wymyślamy. Wtyczka v0 nie jest tu budowana.
- aktywność sesji czytamy z `--activity <plik.json|jsonl>` albo stdin; format jawny;
  to nie jest sprawdzone źródło OpenCode.
- wyniki wskazują `target_session` (sesja-odbiorca do podjęcia działania), ale
  decyzję i działanie podejmuje człowiek/sesja-odbiorca, nigdy ten raport.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "lib"))
try:
    import common  # type: ignore
except Exception:  # pragma: no cover
    common = None

TOOL = "model-watch"
ROOT = (common.ROOT if common else HERE.parent).resolve()
POLICY_PATH = ROOT / "ops" / "models-policy.yaml"
CONFIG = ROOT / "opencode.jsonc"
WHITELIST_PATH = ROOT / "ops" / "models-watch-whitelist.yaml"
PROFILES_PATH = ROOT / "ops" / "models" / "context-profiles.json"

RUNNING_STATES = {"running", "in_progress", "waiting", "waiting_on_child", "background"}
WAITING_PARENT_STATES = {"waiting_on_child", "waiting", "background"}
DONE_STATES = {"done", "idle", "finished", "cancelled", "blocked"}
EXHAUSTED_STATES = {"exhausted", "rate_limited", "quota_exhausted"}
EXHAUSTED_PATTERNS = re.compile(
    r"(rate.?limit|quota|exhausted|too many requests|429|insufficient.*credit|limit reached|out of (free )?credits)",
    re.IGNORECASE,
)
PLACEHOLDER_MODELS = {"", "<provider>/<model>", "<...>", "<provider>/<model>#<variant>"}
KNOWN_CLI = [
    os.environ.get("OPENCODE_CLI"),
    shutil.which("opencode-cli"),
    shutil.which("opencode"),
    # portable Windows fallback (NIE hard-kodowany user); produkt app folder @opencode-aidesktop
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\@opencode-aidesktop\resources\opencode-cli.exe"),
    os.path.expandvars(r"~/.local/share/opencode/opencode-cli"),
]

# guardrails wymuszone w kodzie - nie da się ich wyłączyć przez politykę
FORCED_GUARDRAILS = {
    "never_bypass_deny": True,
    "never_auto_approve_ask": True,
    "never_push": True,
    "never_change_intent_scope_criteria": True,
    "never_hide_swap": True,
    "never_claim_success_without_proof": True,
    "secrets_redacted": True,
    # model-watch dodatkowo NIGDY nie wykonuje akcji (kill/restart/model-write/push)
    "report_only": True,
    "never_kill_session": True,
    "never_restart_session": True,
    "never_write_model": True,
}

USAGE_MODES: list[dict] = [
    {
        "id": "on-demand-cli",
        "name": "na zawołanie (CLI)",
        "description": "Operator wywołuje flagi --activity/--check-cli/--check-availability/--self-test/--demo i otrzymuje raport.",
        "entrypoint": "py -3 tools/model-watch.py --check-cli",
        "applied": [],
    },
    {
        "id": "pre-delegation-gate",
        "name": "przed użyciem (bramka przed delegacją)",
        "description": "pre_delegation_gate(...) jest wywoływana PRZED delegacją; brief delegacji wywołuje bramkę przed zleceniem workera.",
        "entrypoint": "py -3 tools/model-watch.py --pre-delegation --activity <plik.json>",
        "applied": [],
    },
    {
        "id": "periodic-adapter",
        "name": "okresowo (adapter zewnętrznego harmonogramu)",
        "description": "periodic_adapter(...) zwraca opis adaptera/komendę dla zewnętrznego harmonogramu; domyślnie enabled=false; brak schedulera, pętli i oczekiwania.",
        "entrypoint": "py -3 tools/model-watch.py --periodic",
        "applied": [],
    },
]

DEFAULT_TARGET_SESSION = "main"
TARGET_SESSION_RULE = "parent_id when parent is waiting; otherwise main (safe default)"


def eprint(msg: str) -> None:
    print(msg, file=sys.stderr)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def parse_ts(value) -> datetime | None:
    if not value:
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if not text:
        return None
    try:
        # ISO 8601; 'Z' -> '+00:00'
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def load_policy(path: Path = POLICY_PATH) -> dict:
    if not path.exists():
        return {}
    try:
        if common is not None:
            data = common.load_yaml(path)
        else:
            import yaml  # type: ignore

            data = yaml.safe_load(path.read_text(encoding="utf-8-sig")) or {}
    except Exception as exc:  # nie zgadujemy polityki
        eprint(f"{TOOL}: nie mogę wczytać polityki {path}: {exc}; używam bezpiecznych domyślnych")
        return {}
    return data if isinstance(data, dict) else {}




def load_watch_whitelist(path: Path = WHITELIST_PATH) -> dict:
    """Wczytaj whitelist? modeli do sprawdzania dostepnosci/quota.

    Domyslnie OSTROZNIE: brak pliku / enabled=false / pusta lista => brak checkow.
    Plik jest jawny, bez sekretow. Nie wymyslamy modeli.
    """
    default = {
        "enabled": False,
        "allow_unlisted": False,
        "models": [],
        "note": "Brak whitelisty lub wylaczona: nie sprawdzam dostepnosci/quota (unknown).",
        "path": str(path),
        "loaded": False,
    }
    if not path.exists():
        return default
    try:
        if common is not None:
            data = common.load_yaml(path)
        else:
            import yaml  # type: ignore
            data = yaml.safe_load(path.read_text(encoding="utf-8-sig")) or {}
    except Exception as exc:
        eprint(f"{TOOL}: nie moge wczytac whitelisty {path}: {exc}; domyslnie brak checkow")
        return default
    if not isinstance(data, dict):
        return default
    models_raw = data.get("models")
    models: list[str] = []
    if isinstance(models_raw, list):
        for item in models_raw:
            if isinstance(item, str) and item.strip():
                models.append(item.strip())
            elif isinstance(item, dict):
                pm = item.get("provider_model") or item.get("model") or item.get("id")
                if isinstance(pm, str) and pm.strip():
                    models.append(pm.strip())
    # dedupe preserve order
    seen = set(); uniq = []
    for m in models:
        if m not in seen:
            seen.add(m); uniq.append(m)
    enabled = bool(data.get("enabled", False))
    allow_unlisted = bool(data.get("allow_unlisted", False))
    return {
        "enabled": enabled,
        "allow_unlisted": allow_unlisted,
        "models": uniq,
        "note": str(data.get("note") or ("Whitelist aktywna." if enabled else "Whitelist wylaczona: brak checkow dostepnosci/quota.")),
        "path": str(path),
        "loaded": True,
    }
def policy_defaults(policy: dict) -> dict:
    d = policy.get("defaults") if isinstance(policy.get("defaults"), dict) else {}
    wd = policy.get("watchdog") if isinstance(policy.get("watchdog"), dict) else {}
    return {
        "enabled": bool(policy.get("enabled", False)),
        "manual_override": bool(policy.get("manual_override", True)),
        "stall_timeout_seconds": int(d.get("stall_timeout_seconds", wd.get("stall_timeout_seconds", 120)) or 120),
        "max_retries": int(d.get("max_retries", 2) or 0),
        "restart_child": bool(d.get("restart_child", False)),
        "notify": bool(d.get("notify", True)),
        "on_hang": str(d.get("on_hang", "ask")),
        "on_exhausted": str(d.get("on_exhausted", "ask")),
        "on_exhausted_mid_task": str(d.get("on_exhausted_mid_task", "ask")),
        "fallback_order": policy.get("fallback_order") or [],
        "compaction_model": d.get("compaction_model"),
        "watchdog_enabled": bool(wd.get("enabled", False)),
        "poll_seconds": int(wd.get("poll_seconds", 60) or 60),
        "check_availability": bool(wd.get("check_availability", True)),
        "detect_parent_waiting_on_hung_subagent": bool(wd.get("detect_parent_waiting_on_hung_subagent", True)),
        "blocked_not_wait_forever": bool(wd.get("blocked_not_wait_forever", True)),
        "rotation": policy.get("rotation") or {},
    }


def find_cli() -> str | None:
    for cand in KNOWN_CLI:
        if cand and Path(cand).exists():
            return cand
        if cand and shutil.which(cand):
            return shutil.which(cand)
    return None


def check_cli() -> dict:
    cli = find_cli()
    result = {
        "cli_found": bool(cli),
        "cli_path": cli,
        "cli_ok": False,
        "cli_version": None,
        "note": "unknown: wynik `--version` NIE jest dowodem dostępności modelu ani surface `session.*`.",
    }
    if not cli:
        result["note"] += " CLI nie znalezione (nie w PATH i brak znanego pliku)."
        return result
    try:
        out = subprocess.run([cli, "--version"], capture_output=True, text=True, timeout=15)
        result["cli_ok"] = out.returncode == 0
        result["cli_version"] = (out.stdout or out.stderr).strip() or None
    except (OSError, subprocess.TimeoutExpired) as exc:
        result["note"] += f" `--version` nieudane: {exc}."
    return result


def check_availability(provider_model: str | None, use_cli: bool = True, cli_status: dict | None = None, whitelist: dict | None = None) -> dict:
    """Availability polling, ale UCZCIWIE: nie twierdzimy o dostępności ani quota.

    Bez zweryfikowanego CLI (udany `--version`) albo dla placeholdera
    `<provider>/<model>` zwracamy `unknown`: `available=None`, `quota=None`,
    `checked=False`. NIE twierdzimy, że model jest dostępny ani że quota jest OK.
    """
    res = {
        "provider_model": provider_model,
        "available": None,  # unknown
        "quota": None,      # nie sprawdzamy quota
        "checked": False,
        "source": None,
        "note": "unknown: nie potwierdzono dostępności; NIE twierdzę, że model istnieje ani że nie jest wyczerpany.",
    }
    if not provider_model or str(provider_model).strip() in PLACEHOLDER_MODELS:
        res["note"] = "unknown: brak prawdziwego `<provider>/<model>` (placeholder); NIE twierdzę, że model jest dostępny ani że quota jest OK."
        return res
    wl = whitelist or {}
    wl_enabled = bool(wl.get("enabled", False))
    wl_models = wl.get("models") if isinstance(wl.get("models"), list) else []
    allow_unlisted = bool(wl.get("allow_unlisted", False))
    if not wl_enabled:
        res["source"] = "whitelist-disabled"
        res["whitelist"] = {"enabled": False, "listed": False}
        res["note"] = "unknown: whitelist sprawdzania dostepnosci wylaczona (domyslnie ostroznie). NIE wykonano checku; NIE twierdze o dostepnosci/quota."
        return res
    listed = str(provider_model) in wl_models
    if not listed and not allow_unlisted:
        res["source"] = "not-in-whitelist"
        res["whitelist"] = {"enabled": True, "listed": False}
        res["note"] = "unknown: model poza whitelist? dostepnosci (ops/models-watch-whitelist.yaml). Brak checku (kontrola kosztow). NIE twierdze o dostepnosci/quota."
        return res
    res["whitelist"] = {"enabled": True, "listed": listed, "allow_unlisted": allow_unlisted}
    if not use_cli:
        res["note"] = "unknown: CLI nie użyte (--no-cli); nie twierdzę o dostępności ani o quota."
        return res
    status = cli_status if cli_status is not None else check_cli()
    if not status.get("cli_ok"):
        res["source"] = "unverified-cli"
        res["note"] = "unknown: opencode-cli nie zweryfikowane (brak udanego `--version`); NIE twierdzę, że model jest dostępny ani że quota jest OK."
        return res
    cli = status.get("cli_path") or find_cli()
    if not cli:
        res["source"] = "unverified-cli"
        return res
    try:
        out = subprocess.run([cli, "models"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        res["source"] = f"cli-error:{exc}"
        return res
    if out.returncode != 0:
        res["source"] = "cli-models-failed"
        res["note"] = "unknown: `models` zwróciło błąd; nie twierdzę o dostępności ani o quota."
        return res
    listed = [ln.strip() for ln in (out.stdout or "").splitlines() if ln.strip()]
    res["checked"] = True
    res["source"] = "verified-cli:models"
    # nie wymyślamy; raportujemy tylko co zweryfikowane CLI zwróciło
    res["available"] = provider_model in listed or any(provider_model in ln for ln in listed)
    res["quota"] = None
    res["note"] = "wg listy zweryfikowanego CLI; quota/limit NIE zweryfikowane; NIE gwarancja, że zadziała."
    return res


def current_role_models() -> dict:
    """Read-only: aktualne `agents.<rola>.model` z opencode.jsonc (nie sekrety, `<...>` możliwe)."""
    if not CONFIG.exists():
        return {}
    try:
        text = CONFIG.read_text(encoding="utf-8-sig")
    except OSError:
        return {}
    roles = ("compaction", "main", "worker", "scribe", "reviewer", "critic")
    out: dict[str, str] = {}
    import re as _re

    for role in roles:
        m = _re.search(r'"' + _re.escape(role) + r'"\s*:\s*\{\s*"model"\s*:\s*"([^"]*)"', text)
        if m:
            out[role] = m.group(1)
    return out


def load_activity(source: str | None) -> list[dict]:
    """Wczytaj listę sesji. `source`=@- -> stdin; plik .json/.jsonl; inaczej [] (nie zgadujemy)."""
    raw = ""
    try:
        if source in (None, "", "-", "@-"):
            if source in ("-", "@-"):
                raw = sys.stdin.read()
        elif source.startswith("@"):
            raw = Path(source[1:]).read_text(encoding="utf-8-sig")
        else:
            raw = Path(source).read_text(encoding="utf-8-sig")
    except OSError as exc:
        eprint(f"{TOOL}: nie mogę wczytać aktywności '{source}': {exc}")
        return []
    raw = raw.strip()
    if not raw:
        return []
    records: list[dict] = []
    # JSON lista, JSON objekt {sessions:[...]}, albo JSONL
    try:
        data = json.loads(raw)
        if isinstance(data, list):
            records = [r for r in data if isinstance(r, dict)]
        elif isinstance(data, dict):
            seq = data.get("sessions") or data.get("records") or data.get("events") or []
            records = [r for r in seq if isinstance(r, dict)] if isinstance(seq, list) else []
    except json.JSONDecodeError:
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if isinstance(obj, dict):
                    records.append(obj)
            except json.JSONDecodeError:
                continue
    return records


def _is_exhausted(rec: dict) -> bool:
    state = str(rec.get("state", "")).lower()
    if state in EXHAUSTED_STATES:
        return True
    event = str(rec.get("event", "")).lower()
    detail = json.dumps(rec.get("detail", ""), ensure_ascii=False)
    blob = " ".join([event, detail, str(rec.get("error", "")), str(rec.get("message", ""))])
    return bool(EXHAUSTED_PATTERNS.search(blob))


def resolve_target_session(parent_id, parent_waiting: bool) -> str:
    """Zdeterminowana reguła: rodzic czeka -> parent_id; inaczej `main`."""
    if parent_waiting and parent_id:
        return str(parent_id)
    return DEFAULT_TARGET_SESSION


def _load_profiles() -> dict:
    try:
        data = json.loads(PROFILES_PATH.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _stall_for(model, tier, profiles: dict, default: int) -> int:
    """Stall timeout jest globalny (models-policy); stare klucze profili są ignorowane."""
    _ = (model, tier, profiles)
    return max(1, int(default))


def analyze(records: list[dict], cfg: dict, now: datetime | None = None, profiles: dict | None = None) -> dict:
    now = now or _now()
    default_stall = max(1, int(cfg.get("stall_timeout_seconds", 120)))
    if profiles is None:
        profiles = _load_profiles()
    by_id = {str(r.get("session_id") or r.get("id")): r for r in records if (r.get("session_id") or r.get("id"))}
    findings: list[dict] = []

    for rec in records:
        sid = str(rec.get("session_id") or rec.get("id") or "")
        state = str(rec.get("state", "")).lower()
        last = parse_ts(rec.get("last_activity") or rec.get("last_activity_ts") or rec.get("updated") or rec.get("ts"))
        exhausted = _is_exhausted(rec)
        role = rec.get("role")
        parent_id = rec.get("parent_id") or rec.get("parent")
        parent = by_id.get(str(parent_id)) if parent_id else None
        parent_waiting = bool(parent and str(parent.get("state", "")).lower() in WAITING_PARENT_STATES)
        stall = _stall_for(rec.get("model"), rec.get("tier"), profiles, default_stall)

        is_child = bool(parent_id) or str(role or "").lower() not in ("main", "", "root")
        done = state in DONE_STATES
        running = state in RUNNING_STATES or (not done and not exhausted)
        age = (now - last).total_seconds() if last else None
        no_progress = age is None or age >= stall
        hung = bool(running and no_progress and not exhausted)
        target = resolve_target_session(parent_id, parent_waiting)

        base = {
            "session_id": sid or None,
            "role": role,
            "parent_id": parent_id,
            "state": state or None,
            "model": rec.get("model"),
            "age_seconds": age,
            "stall_timeout_seconds": stall,
            "last_activity": rec.get("last_activity") or rec.get("last_activity_ts") or rec.get("updated"),
            "target_session": target,
            "target_session_rule": TARGET_SESSION_RULE,
        }

        if exhausted:
            mid_task = bool(is_child and not done)
            findings.append({
                **base,
                "kind": "exhausted_mid_task" if mid_task else "exhausted",
                "parent_waiting_on_child": parent_waiting,
                "target_session": target,
                "proposed_action": cfg.get("on_exhausted_mid_task") if mid_task else cfg.get("on_exhausted"),
            })
        elif hung:
            kind = "parent_waiting_on_hung_subagent" if (is_child and parent_waiting) else ("hung_child" if is_child else "hung_session")
            findings.append({
                **base,
                "kind": kind,
                "parent_waiting_on_child": parent_waiting,
                "target_session": target,
                "proposed_action": cfg.get("on_hang"),
            })

    return {"now": now.isoformat(), "stall_timeout_seconds": default_stall, "sessions_seen": len(records), "findings": findings}


def build_report(activity: list[dict], policy: dict, cfg: dict, check_cli_flag: bool, check_avail_flag: bool,
                 now: datetime | None = None, invocation: dict | None = None, whitelist: dict | None = None) -> dict:
    analysis = analyze(activity, cfg, now=now)
    guardrails = {**(policy.get("guardrails") if isinstance(policy.get("guardrails"), dict) else {}), **FORCED_GUARDRAILS}
    wl = whitelist if isinstance(whitelist, dict) else load_watch_whitelist()
    report = {
        "tool": TOOL,
        "version": "v1",
        "mode": "report-only",
        "applied": [],  # NIGDY nic nie wykonujemy
        "enabled": cfg["enabled"],
        "manual_override": cfg["manual_override"],
        "watchdog_enabled": cfg["watchdog_enabled"],
        "detect_parent_waiting_on_hung_subagent": cfg["detect_parent_waiting_on_hung_subagent"],
        "modes": USAGE_MODES,
        "usage_modes": [m["id"] for m in USAGE_MODES],
        "target_session_rule": TARGET_SESSION_RULE,
        "guardrails": guardrails,
        "on_hang": cfg["on_hang"],
        "on_exhausted": cfg["on_exhausted"],
        "on_exhausted_mid_task": cfg["on_exhausted_mid_task"],
        "fallback_order_configured": bool(cfg["fallback_order"]),
        "compaction_model": cfg["compaction_model"],
        "note": "raport; NIE wykonano kill/restart/model-write/push; NIE auto-approve; NIE ukrywamy; proposed_action=do decyzji sesji-odbiorcy, fallback 'ask'.",
        "availability_whitelist": {
            "path": wl.get("path"),
            "enabled": bool(wl.get("enabled", False)),
            "allow_unlisted": bool(wl.get("allow_unlisted", False)),
            "models": wl.get("models", []),
            "note": wl.get("note"),
            "cost_warning": "Sprawdzanie dostepnosci/quota moze byc kosztowne lub odczuwalne; domyslnie tylko whitelist + jawna akcja.",
        },
        "analysis": analysis,
    }
    if invocation is not None:
        report["invocation"] = invocation
    cli_status = check_cli() if (check_cli_flag or check_avail_flag) else None
    if cli_status is not None:
        report["cli"] = cli_status
    if check_avail_flag:
        models = current_role_models()
        comp = cfg.get("compaction_model")
        wl_models_for_targets = wl.get("models") if isinstance(wl.get("models"), list) else []
        targets = sorted(set([m for m in models.values() if m] + ([comp] if comp else []) + [m for m in wl_models_for_targets if isinstance(m, str) and m.strip()]))
        report["role_models"] = models
        # Kontrola kosztow: sprawdzaj tylko modele z whitelisty (jawna lista).
        wl_enabled = bool(wl.get("enabled", False))
        wl_models = wl.get("models") if isinstance(wl.get("models"), list) else []
        allow_unlisted = bool(wl.get("allow_unlisted", False))
        if not wl_enabled:
            targets_to_check = []
            report["availability_note"] = "Whitelist wylaczona: pominieto checki dostepnosci (brak kosztownych/niejawnych sprawdzen)."
        elif allow_unlisted:
            targets_to_check = targets or [None]
        else:
            targets_to_check = [m for m in (targets or []) if m in wl_models]
            skipped = [m for m in (targets or []) if m not in wl_models]
            if skipped:
                report["availability_skipped_not_in_whitelist"] = skipped
            if not targets_to_check:
                report["availability_note"] = "Brak modeli z biezacej konfiguracji na whitelistcie; nie wykonano checkow."
        report["availability_targets_considered"] = targets
        report["availability"] = [check_availability(m, cli_status=cli_status, whitelist=wl) for m in (targets_to_check or [None])]
        if targets_to_check == [] and not wl_enabled:
            # keep one explicit unknown entry to make report readable
            report["availability"] = [{"provider_model": None, "available": None, "quota": None, "checked": False, "source": "whitelist-disabled", "note": "unknown: whitelist sprawdzania dostepnosci wylaczona; brak checkow.", "whitelist": {"enabled": False, "listed": False}}]
    return report


def pre_delegation_gate(activity: list[dict] | None = None, policy: dict | None = None, cfg: dict | None = None,
                        *, source: str | None = None, check_cli_flag: bool = False, check_avail_flag: bool = False,
                        now: datetime | None = None) -> dict:
    """Tryb „przed użyciem": bramka wywoływana PRZED delegacją.

    Brief delegacji (main → worker) wywołuje bramkę przed zleceniem workera;
    ten plik NIE zmienia `.opencode/skills/delegate-work/SKILL.md` — bramka jest
    samodzielną funkcją i opcjonalną flagą CLI. Wywołanie jest read-only i
    raport-only: zwraca ten sam bezpieczny raport, jawnie `applied: []`, bez
    kill/restart/model-write/push/auto-approve. Gdy wykryto problem, raport
    zawiera `target_session` — sesję-odbiorcę, która ma podjąć działanie.
    """
    if policy is None:
        policy = load_policy()
    if cfg is None:
        cfg = policy_defaults(policy)
    if activity is None:
        activity = load_activity(source)
    report = build_report(
        activity or [], policy, cfg,
        check_cli_flag=check_cli_flag, check_avail_flag=check_avail_flag, now=now,
        invocation={
            "mode": "pre-delegation",
            "called_before_delegation": True,
            "read_only": True,
            "report_only": True,
            "brief_note": "brief delegacji wywołuje bramkę przed zleceniem workera; decyzję podejmuje sesja-odbiorca",
        },
    )
    report["applied"] = []
    return report


def periodic_adapter(policy: dict | None = None, cfg: dict | None = None, *, explicit_consent: bool = False,
                     interval_seconds: int | None = None, activity_source: str = "<activity.json>") -> dict:
    """Tryb okresowy: adapter do ZEWNETRZNEGO harmonogramu, nigdy scheduler.

    Zwraca opis adaptera i komendę do wywołania przez zewnętrzny harmonogram.
    `enabled` jest false, chyba że polityka `watchdog.enabled` jest true ORAZ
    istnieje osobna zgoda (`explicit_consent`). NIE uruchamia harmonogramu,
    pętli, oczekiwania ani żadnej akcji; `applied: []`.
    """
    if policy is None:
        policy = load_policy()
    if cfg is None:
        cfg = policy_defaults(policy)
    wd = policy.get("watchdog") if isinstance(policy.get("watchdog"), dict) else {}
    policy_enabled = bool(wd.get("enabled", False))
    interval = int(interval_seconds or cfg.get("poll_seconds", 60) or 60)
    command = f"py -3 tools/model-watch.py --periodic --activity {activity_source} --check-cli"
    return {
        "tool": TOOL,
        "mode": "periodic-adapter",
        "adapter_kind": "external-scheduler",
        "enabled": bool(policy_enabled and explicit_consent),
        "policy_enabled": policy_enabled,
        "explicit_consent": bool(explicit_consent),
        "interval_seconds": interval,
        "command": command,
        "schedule_example": f"zewnętrzny harmonogram: wywołaj powyższą komendę co {interval}s (NIE konfigurowane przez to narzędzie)",
        "runs_scheduler": False,
        "starts_loop": False,
        "waits_or_sleeps": False,
        "applied": [],
        "modes": USAGE_MODES,
        "usage_modes": [m["id"] for m in USAGE_MODES],
        "guardrails": dict(FORCED_GUARDRAILS),
        "note": "Adapter opisuje wywołanie dla zewnętrznego harmonogramu; NIE włącza się bez osobnej zgody; NIE uruchamia schedulera/pętli/czekania; wynikiem jest raport z target_session.",
    }


# ---------------- self-test (weryfikuje NASZĄ logikę, nie opencode-cli) ----------------
def self_test() -> int:
    cfg = {
        "stall_timeout_seconds": 120, "on_hang": "ask", "on_exhausted": "ask",
        "on_exhausted_mid_task": "ask", "fallback_order": [], "compaction_model": "<provider>/<model>",
        "enabled": False, "manual_override": True, "watchdog_enabled": False,
        "poll_seconds": 60, "detect_parent_waiting_on_hung_subagent": True,
    }
    now = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc)
    recent = "2026-12-06T11:59:50Z"   # 10s temu
    old = "2026-12-06T11:55:00Z"      # 300s temu
    activity = [
        {"session_id": "P", "role": "main", "state": "waiting_on_child", "last_activity": recent, "parent_id": None},
        {"session_id": "C", "role": "worker-deep", "state": "running", "last_activity": old, "parent_id": "P", "model": "x/y"},
        {"session_id": "I", "role": "worker", "state": "running", "last_activity": recent, "parent_id": None},
        {"session_id": "H", "role": "worker-fast", "state": "running", "last_activity": old, "parent_id": "I"},
        {"session_id": "D", "role": "worker-fast", "state": "running", "last_activity": recent, "parent_id": "P"},
        {"session_id": "E", "role": "worker-fast", "state": "exhausted", "last_activity": recent, "parent_id": "P"},
        {"session_id": "J", "role": "worker-fast", "state": "exhausted", "last_activity": recent, "parent_id": "I"},
        {"session_id": "F", "role": "main", "state": "running", "last_activity": recent, "parent_id": None,
         "event": "session.usage.updated", "detail": {"limit": "quota exhausted", "used": 999}},
        {"session_id": "G", "role": "worker-fast", "state": "done", "last_activity": old, "parent_id": "P"},
    ]
    res = analyze(activity, cfg, now=now)
    by_sid = {f["session_id"]: f for f in res["findings"]}
    kinds = {f["kind"] for f in res["findings"]}
    gate = pre_delegation_gate(activity=activity, policy={}, cfg=cfg, now=now)
    adapter = periodic_adapter(policy={"watchdog": {"enabled": False}}, cfg=cfg)
    report = build_report(activity, {}, cfg, False, False, now=now)
    checks = [
        ("kind: exhausted", "exhausted" in kinds and by_sid.get("F", {}).get("kind") == "exhausted"),
        ("kind: exhausted_mid_task", by_sid.get("E", {}).get("kind") == "exhausted_mid_task"),
        ("kind: hung_child", by_sid.get("H", {}).get("kind") == "hung_child"),
        ("kind: parent_waiting_on_hung_subagent", by_sid.get("C", {}).get("kind") == "parent_waiting_on_hung_subagent"),
        ("target_session: waiting parent -> parent_id", by_sid.get("C", {}).get("target_session") == "P" and by_sid.get("E", {}).get("target_session") == "P"),
        ("target_session: otherwise safe default main", by_sid.get("H", {}).get("target_session") == DEFAULT_TARGET_SESSION and by_sid.get("J", {}).get("target_session") == DEFAULT_TARGET_SESSION),
        ("applied: [] in every report", report["applied"] == [] and gate["applied"] == [] and adapter["applied"] == []),
        ("modes: three usage modes", report["usage_modes"] == ["on-demand-cli", "pre-delegation-gate", "periodic-adapter"]),
        ("pre-delegation gate read-only before delegation", gate["invocation"]["mode"] == "pre-delegation" and gate["invocation"]["called_before_delegation"]),
        ("periodic adapter disabled without scheduler", adapter["enabled"] is False and not adapter["runs_scheduler"] and not adapter["waits_or_sleeps"]),
        ("recent D not hung", "D" not in by_sid),
        ("done G not reported", "G" not in by_sid),
    ]
    ok = all(passed for _, passed in checks)
    for name, passed in checks:
        print(f"{'OK ' if passed else 'FAIL'} {name}")
    # guardrails wymuszone
    gr = FORCED_GUARDRAILS
    print("OK  forced guardrails" if all(gr.values()) else "FAIL forced guardrails")
    ok = ok and all(gr.values())
    print(f"{TOOL} self-test: {'OK' if ok else 'FAIL'} (weryfikuje NASZĄ logikę, NIE opencode-cli/session.*)")
    return 0 if ok else 1


def demo() -> int:
    now = _now()
    old = (now.timestamp() - 600)
    sample = [
        {"session_id": "main-1", "role": "main", "state": "waiting_on_child", "last_activity": now.isoformat()},
        {"session_id": "sub-1", "role": "worker-deep", "state": "running", "last_activity": old, "parent_id": "main-1"},
    ]
    policy = load_policy()
    cfg = policy_defaults(policy)
    invocation = {"mode": "on-demand-cli", "called_before_delegation": False, "read_only": True}
    print(json.dumps(build_report(sample, policy, cfg, check_cli_flag=True, check_avail_flag=False, invocation=invocation), ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str]) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass
    p = argparse.ArgumentParser(prog="model-watch", description="Wykrywanie dostępności modeli i zawieszonych sesji (trzy tryby, raport-only, uczciwie).")
    p.add_argument("--activity", help="plik .json/.jsonl lub @plik; '-'=stdin; brak=brak danych (nie zgadujemy)")
    p.add_argument("--now", help="ISO8601 'teraz' (testowalność)")
    p.add_argument("--policy", default=str(POLICY_PATH), help="ścieżka ops/models-policy.yaml")
    p.add_argument("--check-cli", action="store_true", help="sprawdź obecność opencode-cli + --version (unknown; nie twierdzimy dostępności modelu)")
    p.add_argument("--check-availability", action="store_true", help="dostępność honest: unknown bez zweryfikowanego CLI lub dla placeholdera; NIE twierdzimy quota")
    p.add_argument("--no-cli", action="store_true", help="nie wołaj CLI (tylko nasza logika)")
    p.add_argument("--check-hung", action="store_true", help="sprawdz tylko zawieszenia (hung/exhausted) z pliku aktywnosci; bez availability/CLI; 0 tokenow")
    p.add_argument("--probe", action="store_true", help="probe modeli (kosztowne, tworzy sesje); sprawdza czy model odpowiada")
    p.add_argument("--probe-models", help="lista modeli do probe (przecinki); domyslnie: z activity/whitelist")
    p.add_argument("--dry-run", action="store_true", default=True, help="domyślnie; nic nie mutujemy (zawsze)")
    p.add_argument("--out", help="zapisz raport JSON (wygenerowany; NIE prawda autorytarna)")
    p.add_argument("--pre-delegation", "--gate", dest="pre_delegation", action="store_true", help="bramka przed delegacją: read-only, raport-only, target_session do działania")
    p.add_argument("--periodic", action="store_true", help="zwróć opis adaptera do zewnętrznego harmonogramu (enabled: false; bez schedulera)")
    p.add_argument("--self-test", action="store_true", help="weryfikacja NASZEJ logiki na danych syntetycznych (4 kindy)")
    p.add_argument("--demo", action="store_true", help="przykład raportu")
    args = p.parse_args(argv[1:])

    if args.self_test:
        return self_test()
    if args.demo:
        return demo()

    policy = load_policy(Path(args.policy))
    cfg = policy_defaults(policy)
    now = parse_ts(args.now) if args.now else None
    if args.periodic:
        descriptor = periodic_adapter(policy=policy, cfg=cfg, activity_source=args.activity or "<activity.json>")
        print(json.dumps(descriptor, ensure_ascii=False, indent=2))
        return 0

    if args.probe:
        activity = load_activity(args.activity) if args.activity else []
        models = []
        if args.probe_models:
            models = [m.strip() for m in args.probe_models.split(",") if m.strip()]
        else:
            seen = set()
            for rec in activity:
                m = rec.get("model")
                if isinstance(m, str) and m.strip() and m.strip() != "<provider>/<model>" and m not in seen:
                    seen.add(m); models.append(m.strip())
            if not models:
                wl = load_watch_whitelist() if "load_watch_whitelist" in globals() else {}
                wlm = wl.get("models") if isinstance(wl, dict) and isinstance(wl.get("models"), list) else []
                models = [m for m in wlm if isinstance(m, str) and m.strip()]
        seen = set(); uniq = []
        for m in models:
            if m not in seen:
                seen.add(m); uniq.append(m)
        if not uniq:
            print(json.dumps({"ok": False, "error": "Brak modeli do probe. Podaj --probe-models lub wlacz whitelist."}, ensure_ascii=False, indent=2))
            return 1
        import subprocess as _sp
        cli = find_cli() if "find_cli" in globals() else None
        results = []
        for model in uniq:
            entry = {"model": model, "ok": False, "status": "unknown", "detail": "", "cost": None}
            if not cli:
                entry["status"] = "brak CLI"
                entry["detail"] = "Nie znaleziono opencode-cli."
                results.append(entry)
                continue
            try:
                proc = _sp.run([cli, "run", "-m", model, "--format", "json", "Reply with just: OK"],
                               capture_output=True, text=True, timeout=45, cwd=str(ROOT))
                stdout = proc.stdout or ""
                stderr = proc.stderr or ""
                texts = []; error_msg = None; cost = None
                for line in stdout.splitlines():
                    line = line.strip()
                    if not line: continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    t = obj.get("type")
                    if t == "text":
                        part = obj.get("part") or {}
                        texts.append(str(part.get("text") or ""))
                    elif t == "step_finish":
                        part = obj.get("part") or {}
                        cost = part.get("cost")
                    elif t == "error":
                        error_msg = str(obj.get("error") or obj.get("message") or "")
                if proc.returncode != 0:
                    entry["status"] = "BLAD"
                    entry["detail"] = (stderr.strip() or stdout.strip() or "nieznany blad")[:300]
                elif error_msg:
                    low = error_msg.lower()
                    if "rate" in low or "limit" in low or "quota" in low or "exhaust" in low or "429" in low:
                        entry["status"] = "LIMIT WYCZERPANY"
                    else:
                        entry["status"] = "BLAD"
                    entry["detail"] = error_msg[:300]
                else:
                    joined = " ".join(texts).strip()
                    if joined:
                        entry["ok"] = True
                        entry["status"] = "OK (odpowiedzial)"
                        entry["detail"] = joined[:100]
                    else:
                        entry["status"] = "BRAK ODPOWIEDZI"
                        entry["detail"] = "Model nie zwrocil tekstu."
                entry["cost"] = cost
                results.append(entry)
            except Exception as exc:
                entry["status"] = "TIMEOUT/BLAD"
                entry["detail"] = str(exc)[:300]
                results.append(entry)
        ok_count = sum(1 for r in results if r["ok"])
        exhausted = [r["model"] for r in results if "LIMIT" in r["status"]]
        report = {
            "tool": TOOL, "version": "v1", "mode": "probe", "applied": [],
            "probed": len(results), "ok_count": ok_count, "exhausted": exhausted,
            "results": results,
            "note": "Probe tworzy sesje i zuzywa tokeny (koszt). Raport-only: nie zmienia configu.",
        }
        text = json.dumps(report, ensure_ascii=False, indent=2)
        print(text)
        if args.out:
            try:
                Path(args.out).write_text(text + "\n", encoding="utf-8")
            except OSError as exc:
                eprint(f"{TOOL}: nie moge zapisac {args.out}: {exc}")
                return 1
        return 0 if not exhausted else 3

    if args.check_hung:
        activity = load_activity(args.activity)
        report = build_report(activity, policy, cfg, check_cli_flag=False, check_avail_flag=False, now=now,
                              invocation={"mode": "check-hung", "called_before_delegation": False, "read_only": True, "report_only": True})
        report["analysis"]["findings"] = [f for f in report["analysis"]["findings"] if f.get("kind") in ("hung_child", "hung_session", "exhausted", "exhausted_mid_task", "parent_waiting_on_hung_subagent")]
        text = json.dumps(report, ensure_ascii=False, indent=2)
        print(text)
        if args.out:
            try:
                Path(args.out).write_text(text + "\n", encoding="utf-8")
            except OSError as exc:
                eprint(f"{TOOL}: nie moge zapisac {args.out}: {exc}")
                return 1
        return 3 if report["analysis"]["findings"] else 0

    check_cli_flag = args.check_cli or (not args.no_cli and cfg["check_availability"] and not args.activity)
    check_avail_flag = args.check_availability and not args.no_cli
    if args.pre_delegation:
        report = pre_delegation_gate(source=args.activity, policy=policy, cfg=cfg,
                                     check_cli_flag=check_cli_flag, check_avail_flag=check_avail_flag, now=now)
    else:
        activity = load_activity(args.activity)
        report = build_report(activity, policy, cfg, check_cli_flag=check_cli_flag, check_avail_flag=check_avail_flag, now=now,
                              invocation={"mode": "on-demand-cli", "called_before_delegation": False, "read_only": True, "report_only": True})

    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if args.out:
        try:
            Path(args.out).write_text(text + "\n", encoding="utf-8")
        except OSError as exc:
            eprint(f"{TOOL}: nie mogę zapisać {args.out}: {exc}")
            return 1
    # exit code: 0 = brak findings; 3 = są findings (do nadzoru); nie oznacza błędu narzędzia; nic nie wykonano
    return 3 if report["analysis"]["findings"] else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
