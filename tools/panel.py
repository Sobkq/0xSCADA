#!/usr/bin/env python3
"""panel: lokalny panel debugowy (stdlib, 127.0.0.1, allowlista, bez sekretow).

MVP (E3.2): status, lista modeli, watchdog, ustaw model roli, zastosuj fallback.
Mutacje wymagaja tokenu sesji + potwierdzenia w UI. Brak arbitralnego shella.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from lib import modelinfo as mi
from vision import build_vision
from cost import append_cost, read_costs, summarize
from rotation import advise, load_profiles, merge_profile, save_profiles

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CONFIG = ROOT / "opencode.jsonc"
POLICY = ROOT / "ops" / "models-policy.yaml"
WHITELIST = ROOT / "ops" / "models-watch-whitelist.yaml"
CATALOG = ROOT / "ops" / "models-catalog.json"
CATALOG_URL = "https://models.dev/api.json" 
HTML_FILE = HERE / "debug-panel.html"
HOST = "127.0.0.1"
ROLES = mi.ROLES
MAX_BODY = 64 * 1024
MODEL_RE = re.compile(r"^[A-Za-z0-9._:/@#=+\-]+$")


def _cmd_watchdog() -> list[str]:
    return [sys.executable, str(HERE / "model-watch.py"), "--check-cli", "--check-availability"]


def _cmd_set_model(role: str, model: str) -> list[str]:
    return [sys.executable, str(HERE / "set-models.py"), "--set", role, model]


def _cmd_show_models() -> list[str]:
    return [sys.executable, str(HERE / "set-models.py"), "--show"]


def _cmd_pool_add(model: str, desc: str) -> list[str]:
    args = [sys.executable, str(HERE / "set-models.py"), "--pool-add", model]
    if desc:
        args.append(desc)
    return args


def _cmd_pool_remove(model: str) -> list[str]:
    return [sys.executable, str(HERE / "set-models.py"), "--pool-remove", model]


def _cmd_pool_desc(model: str, desc: str) -> list[str]:
    return [sys.executable, str(HERE / "set-models.py"), "--pool-desc", model, desc]


def eprint(msg: str) -> None:
    print(msg, file=sys.stderr)


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def load_role_models() -> dict[str, str | None]:
    return mi.load_role_models(CONFIG)


def load_policy_roles() -> dict:
    return mi.load_policy_roles(POLICY)


def load_watch_whitelist() -> dict:
    return mi.load_watch_whitelist(WHITELIST, ROOT)


def load_worker_pool() -> dict:
    return mi.load_worker_pool(POLICY)


def load_cost_view() -> dict:
    records = read_costs()
    return {"ok": True, "count": len(records), "summary": summarize(records), "recent": records[-20:]}


def load_rotation_view(model: str, steps: int, context_percent: float | None, compactions: int = 0) -> dict:
    profile = merge_profile(load_profiles(), model, None)
    return {"ok": True, "model": model,
            "advice": advise(profile, steps, context_percent, True, compactions=compactions)}


def load_state_view() -> dict:
    from state import current_focus, status_payload

    status = status_payload()
    path = ROOT / "work" / "state" / "STATE.md"
    state_md = read_text(path) if path.exists() else ""
    return {"ok": True, "focus": current_focus(status), "state_md": state_md}


def run_cmd(args: list[str], timeout: int = 60) -> dict:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout, cwd=str(ROOT))
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "")[-12000:],
            "stderr": (proc.stderr or "")[-4000:],
            "cmd": args[:2],  # nie echo pelnych sciezek/sekretow; tylko program + subkomenda
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "returncode": None, "stdout": "", "stderr": str(exc), "cmd": args[:2]}


def load_models_catalog() -> dict:
    out = {"updated_at": None, "source": None, "note": None, "models": {}, "exists": CATALOG.exists(), "path": str(CATALOG)}
    if not CATALOG.exists():
        return out
    try:
        data = json.loads(read_text(CATALOG))
        if isinstance(data, dict):
            out["updated_at"] = data.get("updated_at")
            out["source"] = data.get("source")
            out["note"] = data.get("note")
            models = data.get("models")
            if isinstance(models, dict):
                out["models"] = models
    except Exception as exc:
        out["note"] = f"Blad odczytu katalogu: {exc}"
    return out


def _catalog_entry_for(full_id: str, catalog_models: dict) -> dict:
    # full_id np. opencode-go/claude-haiku-5-5 lub opencode/big-pickle
    entry = catalog_models.get(full_id)
    if not isinstance(entry, dict) and "/" in full_id:
        provider, mid = full_id.split("/", 1)
        entry = catalog_models.get(mid) or catalog_models.get(f"{provider}/{mid}")
    if not isinstance(entry, dict):
        # heurystyka: nazwa z "free" => free, inaczej unknown
        is_free = "free" in full_id.lower()
        return {
            "id": full_id,
            "tier": "free" if is_free else "unknown",
            "input_per_1m": 0 if is_free else None,
            "output_per_1m": 0 if is_free else None,
            "name": full_id.split("/",1)[-1],
            "source": "heuristic" if is_free else None,
        }
    e = dict(entry)
    e.setdefault("id", full_id)
    e.setdefault("name", full_id.split("/",1)[-1])
    tier = e.get("tier")
    if tier not in ("free","paid","unknown"):
        inp, outp = e.get("input_per_1m"), e.get("output_per_1m")
        if inp == 0 and outp == 0: tier = "free"
        elif inp is not None: tier = "paid"
        else: tier = "unknown"
        e["tier"] = tier
    return e


def refresh_models_catalog() -> dict:
    # Jawna akcja uzytkownika. Allowlista URL (tylko models.dev/api.json). Bez sekretow.
    import urllib.request
    url = CATALOG_URL
    req = urllib.request.Request(url, headers={"User-Agent":"stock-folder-panel/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read(10 * 1024 * 1024)
        d = json.loads(raw.decode("utf-8", errors="replace"))
    except Exception as exc:
        return {"ok": False, "error": f"Nie udalo sie pobrac snapshotu cen: {exc}", "catalog": load_models_catalog()}

    def pick_provider(key: str):
        p = d.get(key) or {}
        return p.get("models") if isinstance(p, dict) else {}

    out = {
        "updated_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": f"{url} (providers: opencode-go, opencode)",
        "note": "Snapshot cen/inwentaryzacji. Ceny moga sie zmieniac; sprawdz zrodlo. Brak gwarancji dostepnosci/quota.",
        "models": {},
    }
    for provider_key, prefix in (("opencode-go","opencode-go"), ("opencode","opencode")):
        models = pick_provider(provider_key)
        if not isinstance(models, dict):
            continue
        for mid, m in models.items():
            if not isinstance(m, dict): continue
            cost = m.get("cost") or {}
            inp = cost.get("input"); outp = cost.get("output")
            is_free = (inp == 0 and outp == 0) or ("free" in str(mid).lower())
            tier = "free" if is_free else ("paid" if inp is not None else "unknown")
            full = f"{prefix}/{mid}"
            out["models"][full] = {
                "id": full,
                "provider": prefix,
                "name": m.get("name") or str(mid),
                "tier": tier,
                "input_per_1m": inp,
                "output_per_1m": outp,
                "cache_read_per_1m": cost.get("cache_read"),
                "context": (m.get("limit") or {}).get("context") if isinstance(m.get("limit"), dict) else None,
                "status": m.get("status"),
            }
    try:
        CATALOG.parent.mkdir(parents=True, exist_ok=True)
        CATALOG.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception as exc:
        return {"ok": False, "error": f"Snapshot pobrany, ale nie zapisano pliku: {exc}", "catalog": out}
    return {"ok": True, "catalog": load_models_catalog(), "count": len(out["models"])}


# Re-eksport dla zgodności (testy patchują panel.find_opencode_cli); implementacja w lib/modelinfo.
find_opencode_cli = mi.find_opencode_cli


def load_activity_summary() -> dict:
    return mi.load_activity_summary(ROOT / "work" / "state" / "activity.jsonl")


def list_models() -> dict:
    # Allowlista: bez shell. Najpierw PATH, potem znane lokalizacje desktop app.
    cli = find_opencode_cli()
    candidates: list[list[str]] = []
    if cli:
        candidates.append([cli, "models"])
    # fallback na nazwy z PATH (gdy find_opencode_cli nie zwrocil, np. nietypowy PATH)
    for name in ("opencode", "opencode-cli"):
        cmd = [name, "models"]
        if cmd not in candidates:
            candidates.append(cmd)
    errors = []
    for cmd in candidates:
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, cwd=str(ROOT))
        except (OSError, subprocess.TimeoutExpired) as exc:
            errors.append(f"{Path(cmd[0]).name}: {exc}")
            continue
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip().splitlines()[:1]
            errors.append(f"{Path(cmd[0]).name}: rc={proc.returncode}{(' ' + err[0]) if err else ''}")
            continue
        models = []
        for line in (proc.stdout or "").splitlines():
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            token = s.split()[0]
            if "/" in token:
                models.append(token)
        seen = set()
        uniq = []
        for m in models:
            if m not in seen:
                seen.add(m)
                uniq.append(m)
        catalog = load_models_catalog()
        cat_models = catalog.get("models") if isinstance(catalog.get("models"), dict) else {}
        items = [_catalog_entry_for(m, cat_models) for m in uniq]
        return {
            "ok": True,
            "source": Path(cmd[0]).name,
            "models": uniq,
            "items": items,
            "count": len(uniq),
            "catalog_updated_at": catalog.get("updated_at"),
            "catalog_source": catalog.get("source"),
            "catalog_exists": bool(catalog.get("exists")),
            "watch_whitelist": load_watch_whitelist(),
            "note": "Lista profili/modeli z lokalnego CLI (inwentaryzacja). To NIE jest weryfikacja dostepnosci/quota i nie dowodzi dzialania. Ceny pochodza z lokalnego snapshotu (jesli jest).",
        }
    catalog = load_models_catalog()
    return {
        "ok": False,
        "source": None,
        "models": [],
        "items": [],
        "count": 0,
        "catalog_updated_at": catalog.get("updated_at"),
        "catalog_source": catalog.get("source"),
        "catalog_exists": bool(catalog.get("exists")),
        "watch_whitelist": load_watch_whitelist(),
        "note": "Nie udalo sie pobrac modeli z lokalnego CLI (brak/blad). Wpisz recznie lub wklej liste. Lista != weryfikacja dostepnosci/quota.",
        "errors": errors[-3:],
    }


def validate_role(role: str) -> str | None:
    if role not in ROLES:
        return f"nieznana rola: {role!r}"
    return None


def validate_model(model: str) -> str | None:
    if not model or not isinstance(model, str):
        return "model jest wymagany"
    model = model.strip()
    if not model:
        return "model jest wymagany"
    if len(model) > 200:
        return "model za dlugi"
    if not MODEL_RE.match(model):
        return "model zawiera niedozwolone znaki"
    if "/" not in model:
        return "model musi miec format provider/model"
    return None


def get_status_payload() -> dict:
    models = load_role_models()
    policy_roles = load_policy_roles()
    roles = {}
    for role in ROLES:
        pr = policy_roles.get(role) if isinstance(policy_roles.get(role), dict) else {}
        fallbacks = mi.fallbacks_for_role(policy_roles, role)
        roles[role] = {
            "model": models.get(role),
            "fallbacks": fallbacks,
            "policy_model": pr.get("provider_model") if isinstance(pr, dict) else None,
        }
    # git info (read-only, stale)
    branch = run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], timeout=10)
    head = run_cmd(["git", "rev-parse", "--short", "HEAD"], timeout=10)
    return {
        "ok": True,
        "root": str(ROOT),
        "branch": branch["stdout"].strip() if branch["ok"] else None,
        "head": head["stdout"].strip() if head["ok"] else None,
        "roles": roles,
        "role_order": list(ROLES),
        "watch_whitelist": load_watch_whitelist(),
        "note": "Stan lokalny; brak gwarancji quota/dzialania modelu. Lista modeli != weryfikacja dostepnosci/quota.",
    }


def do_set_model(payload: dict) -> dict:
    role = str(payload.get("role") or "").strip()
    model = str(payload.get("model") or "").strip()
    err = validate_role(role) or validate_model(model)
    if err:
        return {"ok": False, "error": err}
    res = run_cmd(_cmd_set_model(role, model), timeout=30)
    res["action"] = "set_model"
    res["role"] = role
    res["model"] = model
    if res["ok"]:
        res["current"] = load_role_models().get(role)
    return res


def do_worker_pool(payload: dict) -> dict:
    action = str(payload.get("action") or "").strip()
    model = str(payload.get("model") or "").strip()
    desc = str(payload.get("description") or "").strip()
    pool = load_worker_pool()
    allow = pool.get("provider_allowlist") or []
    err = validate_model(model)
    if err:
        return {"ok": False, "error": err}
    if allow and mi.provider_of(model) not in allow:
        return {"ok": False, "error": f"provider spoza allowlisty {allow} (user: tylko {', '.join(allow)})"}
    if action in ("add", "desc") and not desc:
        return {"ok": False, "error": "opis wymagany (pisze user, nie agent)"}
    if action == "add":
        res = run_cmd(_cmd_pool_add(model, desc), timeout=30)
    elif action == "remove":
        res = run_cmd(_cmd_pool_remove(model), timeout=30)
    elif action == "desc":
        res = run_cmd(_cmd_pool_desc(model, desc), timeout=30)
    else:
        return {"ok": False, "error": "action: add|remove|desc"}
    res["action"] = f"worker_pool_{action}"
    res["model"] = model
    if res.get("ok"):
        res["pool"] = load_worker_pool()
    return res


def do_apply_fallback(payload: dict) -> dict:
    # "Zastosuj fallback" = ustaw model roli na wybrany model fallback (realny efekt przez set-models).
    role = str(payload.get("role") or "").strip()
    model = str(payload.get("model") or "").strip()
    err = validate_role(role) or validate_model(model)
    if err:
        return {"ok": False, "error": err}
    res = run_cmd(_cmd_set_model(role, model), timeout=30)
    res["action"] = "apply_fallback"
    res["role"] = role
    res["model"] = model
    if res["ok"]:
        res["current"] = load_role_models().get(role)
        res["note"] = "Fallback zastosowany jako aktualny model roli (efekt w opencode.jsonc)."
    return res


def do_add_fallback(role: str, model: str) -> dict:
    err = validate_role(role)
    if err:
        return {"ok": False, "error": err}
    err = validate_model(model)
    if err:
        return {"ok": False, "error": err}
    if not POLICY.exists():
        return {"ok": False, "error": "brak ops/models-policy.yaml"}
    text = read_text(POLICY)
    # find role line (flow style: role: { ..., fallback: ... })
    role_re = re.compile(r'^(\s*' + re.escape(role) + r':\s*\{)(.*?)(fallback:\s*)(\[.*?\])(.*?)(\}\s*)$', re.MULTILINE)
    m = role_re.search(text)
    if not m:
        return {"ok": False, "error": f"nie znaleziono roli '{role}' w models-policy.yaml (oczekiwany format flow)"}
    prefix = m.group(1)
    middle = m.group(2)
    fb_key = m.group(3)
    fb_val = m.group(4)
    suffix = m.group(5) + m.group(6)
    # parse current fallback items
    items = []
    # extract provider_model values from flow list
    for fm in re.finditer(r'provider_model:\s*"([^"]*)"', fb_val):
        items.append(fm.group(1))
    if model in items:
        return {"ok": True, "role": role, "model": model, "note": "Model juz jest na liscie fallbackow (brak duplikatu).", "applied": []}
    items.append(model)
    # build new flow list
    if len(items) == 1:
        new_fb = '[{provider_model: "' + items[0] + '"}]'
    else:
        new_fb = '[' + ', '.join('{provider_model: "' + it + '"}' for it in items) + ']'
    new_line = prefix + middle + fb_key + new_fb + suffix
    new_text = text[:m.start()] + new_line + text[m.end():]
    # Walidacja przed zapisem: nie uszkodz policy przez regex.
    try:
        import yaml  # type: ignore

        parsed = yaml.safe_load(new_text)
        role_data = (parsed or {}).get("roles", {}).get(role) if isinstance(parsed, dict) else None
        if not isinstance(role_data, dict):
            raise ValueError(f"brak roli {role} po zapisie")
        fbs = role_data.get("fallback") or []
        if not any((isinstance(x, dict) and x.get("provider_model") == model) or x == model for x in fbs):
            raise ValueError("fallback nie zapisal sie")
    except Exception as exc:
        return {"ok": False, "error": f"Walidacja policy nie przeszla, nie zapisano: {exc}"}
    try:
        tmp = POLICY.with_suffix(POLICY.suffix + ".tmp")
        tmp.write_text(new_text, encoding="utf-8")
        tmp.replace(POLICY)
    except Exception as exc:
        return {"ok": False, "error": f"blad zapisu policy: {exc}"}
    return {"ok": True, "role": role, "model": model, "note": f"Dodano fallback: {role} -> {model}", "applied": ["add-fallback"]}


def do_save_watch_whitelist(payload: dict) -> dict:
    # payload: {enabled: bool, allow_unlisted: bool, models: [str,...], confirm: true}
    if payload.get("confirm") is not True:
        return {"ok": False, "error": "confirm=true required"}
    enabled = bool(payload.get("enabled", False))
    allow_unlisted = bool(payload.get("allow_unlisted", False))
    models = payload.get("models")
    if not isinstance(models, list):
        return {"ok": False, "error": "models musi byc lista"}
    clean = []
    for m in models:
        if isinstance(m, str) and m.strip():
            value = m.strip()
            if "/" not in value or not MODEL_RE.match(value):
                return {"ok": False, "error": f"model '{value}' ma niedozwolone znaki lub brak '/'"}
            clean.append(value)
    # build yaml text manually (preserve structure minimally)
    lines = []
    lines.append("# models-watch-whitelist.yaml - jawna whitelist sprawdzania dostepnosci/quota")
    lines.append("# Edytowana przez panel (zgoda usera). Brak sekretow.")
    lines.append(f"enabled: {'true' if enabled else 'false'}")
    lines.append(f"allow_unlisted: {'true' if allow_unlisted else 'false'}")
    if clean:
        lines.append("models:")
        for m in clean:
            lines.append(f"  - {m}")
    else:
        lines.append("models: []")
    lines.append('note: "Lista profili/opencode != weryfikacja dostepnosci/quota. Checki moga byc kosztowne; domyslnie brak checkow."')
    lines.append('cost_warning: "Sprawdzanie dostepnosci/quota moze byc kosztowne lub odczuwalne; domyslnie tylko whitelist + jawna akcja."')
    try:
        WHITELIST.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except Exception as exc:
        return {"ok": False, "error": f"blad zapisu whitelisty: {exc}"}
    return {"ok": True, "enabled": enabled, "allow_unlisted": allow_unlisted, "count": len(clean), "note": "Whitelist zapisana."}


def do_probe_models(payload: dict) -> dict:
    # Jawna akcja usera (kosztowna, tworzy sesje). Allowlista modeli.
    if payload.get("confirm") is not True:
        return {"ok": False, "error": "confirm=true required"}
    models = payload.get("models")
    if not isinstance(models, list) or not models:
        return {"ok": False, "error": "Brak jawnie wybranych modeli do probe (kontrola kosztow)."}
    clean = []
    for m in models:
        if isinstance(m, str) and m.strip() and m.strip() != "<provider>/<model>":
            clean.append(m.strip())
    if not clean:
        return {"ok": False, "error": "Brak poprawnych modeli do probe."}
    # dedupe
    seen = set(); uniq = []
    for m in clean:
        if m not in seen:
            seen.add(m); uniq.append(m)
    # whitelist = kontrola kosztow; egzekwowana po stronie serwera, nie tylko w UI
    wl = load_watch_whitelist()
    wl_models = wl.get("models") if isinstance(wl.get("models"), list) else []
    if not wl.get("enabled"):
        return {"ok": False, "error": "Whitelist dostepnosci jest wylaczona. Wlacz ja w sekcji D i wybierz modele (kontrola kosztow)."}
    skipped: list[str] = []
    if not wl.get("allow_unlisted"):
        allowed = [m for m in uniq if m in wl_models]
        skipped = [m for m in uniq if m not in wl_models]
        if not allowed:
            return {"ok": False, "error": "Zaden wybrany model nie jest na whitelist. Dodaj do whitelisty albo allow_unlisted."}
        uniq = allowed
    results = []
    cli = find_opencode_cli()
    for model in uniq:
        entry = {"model": model, "ok": False, "status": "unknown", "detail": "", "cost": None, "tokens": None}
        if not cli:
            entry["status"] = "brak CLI"
            entry["detail"] = "Nie znaleziono opencode-cli."
            results.append(entry)
            continue
        timeout = 90
        try:
            import subprocess as _sp
            proc = _sp.run(
                [cli, "run", "-m", model, "--format", "json", "Reply with just: OK"],
                capture_output=True, text=True, timeout=timeout, cwd=str(ROOT)
            )
            stdout = proc.stdout or ""
            stderr = proc.stderr or ""
            # parse json lines
            texts = []
            cost = None; tokens = None; error_msg = None
            for line in stdout.splitlines():
                line = line.strip()
                if not line:
                    continue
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
                    tokens = (part.get("tokens") or {}).get("output")
                elif t == "error":
                    error_msg = str(obj.get("error") or obj.get("message") or "")
            if proc.returncode != 0:
                entry["status"] = "BLAD"
                entry["detail"] = (stderr.strip() or stdout.strip() or "nieznany blad")[:300]
                results.append(entry)
                continue
            if error_msg:
                low = error_msg.lower()
                if "rate" in low or "limit" in low or "quota" in low or "exhaust" in low or "429" in low:
                    entry["status"] = "❌ LIMIT WYCZERPANY"
                else:
                    entry["status"] = "BLAD"
                entry["detail"] = error_msg[:300]
                results.append(entry)
                continue
            # check text response
            joined = " ".join(texts).strip()
            if joined:
                entry["ok"] = True
                entry["status"] = "✅ OK"
                entry["detail"] = joined[:100]
            else:
                entry["status"] = "BRAK ODPOWIEDZI"
                entry["detail"] = "Model nie zwrocil tekstu."
            entry["cost"] = cost
            entry["tokens"] = tokens
            results.append(entry)
        except Exception as exc:
            entry["status"] = "TIMEOUT/BLAD"
            entry["detail"] = str(exc)[:300]
            results.append(entry)
    ok_count = sum(1 for r in results if r["ok"])
    exhausted = [r["model"] for r in results if "LIMIT" in r["status"]]
    for r in results:
        if r.get("cost") is not None or r.get("tokens") is not None:
            try:
                append_cost(
                    "probe", str(r["model"]), tokens_out=r.get("tokens"),
                    cost=r.get("cost"), note=str(r.get("status") or ""),
                )
            except Exception as exc:
                eprint(f"panel: nie zapisano kosztu probe: {exc}")
    return {
        "ok": True,
        "action": "probe-models",
        "probed": len(results),
        "ok_count": ok_count,
        "exhausted": exhausted,
        "skipped_not_in_whitelist": skipped,
        "results": results,
        "note": "Probe tworzy sesje i zuzywa tokeny (koszt). Raport-only: nie zmienia configu. Status 'LIMIT WYCZERPANY' = model nie odpowiedzial z powodu limitu/quota.",
    }


def do_save_context_profile(payload: dict) -> dict:
    if payload.get("confirm") is not True:
        return {"ok": False, "error": "confirm=true required"}
    model = str(payload.get("model") or "").strip()
    err = validate_model(model)
    if err:
        return {"ok": False, "error": err}
    try:
        data = load_profiles()
    except Exception as exc:
        return {"ok": False, "error": f"blad odczytu profilu: {exc}"}
    if payload.get("reset") is True:
        (data.get("per_model") or {}).pop(model, None)
        try:
            save_profiles(data)
        except Exception as exc:
            return {"ok": False, "error": f"zapis profilu: {exc}"}
        return {"ok": True, "model": model, "reset": True, "note": "Nadpisania profilu usuniete."}
    entry = dict((data.get("per_model") or {}).get(model) or {})
    for key in ("soft_percent", "hard_percent"):
        if payload.get(key) is not None and payload.get(key) != "":
            try:
                entry[key] = int(payload[key])
            except (TypeError, ValueError):
                return {"ok": False, "error": f"{key} musi byc liczba"}
    data.setdefault("per_model", {})[model] = entry
    try:
        merged = merge_profile(data, model, payload.get("tier"))
        save_profiles(data)
    except Exception as exc:
        return {"ok": False, "error": f"walidacja/zapis profilu: {exc}"}
    return {"ok": True, "model": model, "profile": merged, "saved": entry,
            "note": "Profil zapisany w ops/models/context-profiles.json."}


def do_watchdog(payload: dict) -> dict:
    # Allowlista: stale flagi. Brak argumentow uzytkownika.
    _ = payload
    res = run_cmd(_cmd_watchdog(), timeout=120)
    res["action"] = "watchdog"
    # probuj sparsowac stdout jako JSON raportu
    report = None
    try:
        report = json.loads(res.get("stdout") or "")
    except Exception:
        report = None
    res["report"] = report
    return res


class PanelHandler(BaseHTTPRequestHandler):
    server_version = "StockPanel/0.1"
    sys_version = ""

    def log_message(self, fmt: str, *args: object) -> None:  # ciszej, bez sekretow
        eprint(f"panel: {self.address_string()} {fmt % args}")

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        # lokalny panel; brak CORS wildcard potrzebnego
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, status: int, text: str) -> None:
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict | None:
        length = int(self.headers.get("Content-Length") or "0")
        if length < 0 or length > MAX_BODY:
            self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"ok": False, "error": "body too large"})
            return None
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "invalid json"})
            return None
        if not isinstance(data, dict):
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "json object required"})
            return None
        return data

    def _check_token(self) -> bool:
        token = self.headers.get("X-Panel-Token") or ""
        expected = getattr(self.server, "panel_token", "")
        if not expected or not secrets.compare_digest(token, expected):
            self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "unauthorized (missing/invalid token)"})
            return False
        return True

    def _serve_index(self) -> None:
        if not HTML_FILE.exists():
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "debug-panel.html not found"})
            return
        html = read_text(HTML_FILE)
        token = getattr(self.server, "panel_token", "")
        # Wstrzyknij token sesji i znacznik trybu API. Nie zapisujemy tokenu na dysku.
        inject = (
            "<script>window.__PANEL_TOKEN__=" + json.dumps(token) + ";"
            "window.__PANEL_API__=true;</script>"
        )
        if "</head>" in html:
            html = html.replace("</head>", inject + "\n</head>", 1)
        else:
            html = inject + "\n" + html
        self._send_html(HTTPStatus.OK, html)

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            return self._serve_index()
        if path == "/api/status":
            if not self._check_token():
                return
            return self._send_json(HTTPStatus.OK, get_status_payload())
        if path == "/api/models":
            if not self._check_token():
                return
            return self._send_json(HTTPStatus.OK, list_models())
        if path == "/api/watch-whitelist":
            if not self._check_token():
                return
            return self._send_json(HTTPStatus.OK, {"ok": True, "whitelist": load_watch_whitelist()})
        if path == "/api/catalog":
            if not self._check_token():
                return
            return self._send_json(HTTPStatus.OK, {"ok": True, "catalog": load_models_catalog()})
        if path == "/api/activity":
            if not self._check_token():
                return
            return self._send_json(HTTPStatus.OK, {"ok": True, "activity": load_activity_summary()})
        if path == "/api/vision":
            if not self._check_token():
                return
            return self._send_json(HTTPStatus.OK, build_vision())
        if path == "/api/context-profiles":
            if not self._check_token():
                return
            try:
                return self._send_json(HTTPStatus.OK, {"ok": True, "profiles": load_profiles()})
            except Exception as exc:
                return self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
        if path == "/api/worker-pool":
            if not self._check_token():
                return
            return self._send_json(HTTPStatus.OK, {"ok": True, "pool": load_worker_pool()})
        if path == "/api/cost":
            if not self._check_token():
                return
            return self._send_json(HTTPStatus.OK, load_cost_view())
        if path == "/api/rotation":
            if not self._check_token():
                return
            query = parse_qs(urlparse(self.path).query)
            model = (query.get("model") or [""])[0].strip()
            err = validate_model(model)
            if err:
                return self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": err})
            try:
                steps = int((query.get("steps") or ["0"])[0] or 0)
                raw_context = (query.get("context") or [""])[0]
                context = float(raw_context) if raw_context else None
                compactions = int((query.get("compactions") or ["0"])[0] or 0)
            except ValueError:
                return self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "steps/context/compactions muszą być liczbami"})
            return self._send_json(HTTPStatus.OK, load_rotation_view(model, steps, context, compactions))
        if path == "/api/state":
            if not self._check_token():
                return
            return self._send_json(HTTPStatus.OK, load_state_view())
        if path == "/api/ping":
            # Token-free: pozwala file:// wykryc dzialajacy serwer (auto-connect)
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps({"ok": True, "panel": True}).encode("utf-8"))
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path not in ("/api/watchdog", "/api/set-model", "/api/apply-fallback", "/api/add-fallback", "/api/catalog/refresh", "/api/watch-whitelist", "/api/probe-models", "/api/context-profiles", "/api/worker-pool"):
            return self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "not found"})
        if not self._check_token():
            return
        payload = self._read_json_body()
        if payload is None:
            return
        # potwierdzenie mutacji/akcji jawnych wymagane przez UI (serwer tez sprawdza flage)
        if path in ("/api/set-model", "/api/apply-fallback", "/api/add-fallback", "/api/catalog/refresh", "/api/watch-whitelist", "/api/probe-models", "/api/context-profiles", "/api/worker-pool"):
            if payload.get("confirm") is not True:
                return self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "confirm=true required"})
        if path == "/api/catalog/refresh":
            result = refresh_models_catalog()
            return self._send_json(HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST, result)
        if path == "/api/watchdog":
            # watchdog jest read-only, ale i tak wymaga tokenu; confirm opcjonalny
            result = do_watchdog(payload)
            return self._send_json(HTTPStatus.OK, result)
        if path == "/api/set-model":
            result = do_set_model(payload)
            return self._send_json(HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST, result)
        if path == "/api/apply-fallback":
            result = do_apply_fallback(payload)
            return self._send_json(HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST, result)
        if path == "/api/add-fallback":
            role = str(payload.get("role") or "").strip()
            model = str(payload.get("model") or "").strip()
            result = do_add_fallback(role, model)
            return self._send_json(HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST, result)
        if path == "/api/watch-whitelist":
            result = do_save_watch_whitelist(payload)
            return self._send_json(HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST, result)
        if path == "/api/probe-models":
            result = do_probe_models(payload)
            return self._send_json(HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST, result)
        if path == "/api/context-profiles":
            result = do_save_context_profile(payload)
            return self._send_json(HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST, result)
        if path == "/api/worker-pool":
            result = do_worker_pool(payload)
            return self._send_json(HTTPStatus.OK if result.get("ok") else HTTPStatus.BAD_REQUEST, result)
        return self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "not found"})


class PanelServer(ThreadingHTTPServer):
    allow_reuse_address = False  # port=0 wybiera OS; nie wymuszamy reuse

    def __init__(self, server_address, handler):
        super().__init__(server_address, handler)
        self.panel_token = secrets.token_urlsafe(24)


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="panel", description="Lokalny panel debugowy (127.0.0.1, allowlista).")
    p.add_argument("--host", default=HOST, help="Host (domyslnie 127.0.0.1; tylko localhost)")
    p.add_argument("--port", type=int, default=8765, help="Port (domyslnie 8765; 0 = wybiera OS)")
    p.add_argument("--no-open", action="store_true", help="Nie otwieraj przegladarki")
    return p.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv[1:])
    host = args.host
    if host not in ("127.0.0.1", "localhost", "::1"):
        eprint("panel: dozwolony jest tylko bind lokalny (127.0.0.1/localhost)")
        return 2
    if host == "localhost":
        host = "127.0.0.1"
    port = int(args.port)
    for _attempt in range(10):
        try:
            server = PanelServer((host, port), PanelHandler)
            break
        except OSError:
            if port != 0:
                port += 1
            else:
                print(f"panel: nie mozna zbindowac {host}:{port}", file=sys.stderr)
                return 1
    else:
        print(f"panel: nie mozna zbindowac {host}:{port}", file=sys.stderr)
        return 1
    port = server.server_address[1]
    url = f"http://{host}:{port}/"
    print("")
    print("=" * 60)
    print("  PANEL STEROWALNY - OTWORZ TEN ADRES W PRZEGLADARCE:")
    print(f"  {url}")
    print("=" * 60)
    print("  Auto-connect: otworz tools/debug-panel.html (file://) - przekieruje automatycznie.")
    print("  Ctrl+C aby zatrzymac")
    print("")

    if not args.no_open:
        # open in background thread so server is ready
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\npanel: stop")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
