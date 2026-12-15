"""Wspólne źródło ról i odczytu modeli/activity.

Jedno miejsce zamiast kopii w panel.py, vision.py i set-models.py.
Nie uruchamia modeli i nie zna ich dostępności.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

ROLES = ("compaction", "main", "worker", "scribe", "reviewer", "critic")


def find_opencode_cli() -> str | None:
    """Allowlista znanych lokalizacji CLI (bez shella). None = nie znaleziono."""
    candidates = [
        shutil.which("opencode"),
        shutil.which("opencode-cli"),
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\@opencode-aidesktop\resources\opencode-cli.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\opencode\opencode-cli.exe"),
        os.path.expanduser(r"~/.local/share/opencode/opencode-cli"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return str(candidate)
    return None


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def _rel(path: Path, root: Path | None) -> str:
    if root is None:
        return path.name
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def load_role_models(config: Path) -> dict[str, str | None]:
    out: dict[str, str | None] = {role: None for role in ROLES}
    if not config.exists():
        return out
    text = _read(config)
    for role in ROLES:
        match = re.search(r'"' + re.escape(role) + r'"\s*:\s*\{\s*"model"\s*:\s*"([^"]*)"', text)
        out[role] = match.group(1) if match else None
    return out


def _parse_policy_fallback(text: str) -> dict:
    roles: dict[str, dict] = {}
    current: str | None = None
    current_fb: list | None = None
    for line in text.splitlines():
        match = re.match(r"^  ([a-z\-]+):\s*$", line)
        if match and match.group(1) in ROLES:
            current = match.group(1)
            roles[current] = {"provider_model": None, "fallback": []}
            current_fb = None
            continue
        if not current:
            continue
        pm = re.match(r'^\s+provider_model:\s*"([^"]*)"', line)
        if pm:
            roles[current]["provider_model"] = pm.group(1)
        if line.strip().startswith("fallback:"):
            current_fb = roles[current]["fallback"]
            if line.strip() == "fallback: []":
                current_fb = []
        fb = re.match(r'^\s+-\s+provider_model:\s*"([^"]*)"', line)
        if fb and isinstance(current_fb, list):
            current_fb.append({"provider_model": fb.group(1)})
    return {"roles": roles}


def load_policy_roles(policy: Path) -> dict:
    if not policy.exists():
        return {}
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(_read(policy)) or {}
    except Exception:
        data = _parse_policy_fallback(_read(policy))
    roles = data.get("roles") if isinstance(data, dict) else None
    return roles if isinstance(roles, dict) else {}


def fallbacks_for_role(policy_roles: dict, role: str) -> list[str]:
    item = policy_roles.get(role) if isinstance(policy_roles, dict) else None
    raw = item.get("fallback") if isinstance(item, dict) else []
    out: list[str] = []
    for entry in raw if isinstance(raw, list) else []:
        if isinstance(entry, dict) and entry.get("provider_model"):
            out.append(str(entry["provider_model"]))
        elif isinstance(entry, str):
            out.append(entry)
    return out


def load_watch_whitelist(path: Path, root: Path | None = None) -> dict:
    out = {
        "path": _rel(path, root),
        "exists": path.exists(),
        "enabled": False,
        "allow_unlisted": False,
        "models": [],
        "note": "Brak pliku whitelisty.",
        "cost_warning": "Sprawdzanie dostepnosci/quota moze byc kosztowne lub odczuwalne; domyslnie tylko whitelist + jawna akcja.",
    }
    if not path.exists():
        return out
    try:
        try:
            import yaml  # type: ignore

            data = yaml.safe_load(_read(path)) or {}
        except Exception:
            data = {}
            models: list[str] = []
            for line in _read(path).splitlines():
                stripped = line.strip()
                if stripped.startswith("enabled:"):
                    data["enabled"] = stripped.split(":", 1)[1].strip().lower() == "true"
                elif stripped.startswith("allow_unlisted:"):
                    data["allow_unlisted"] = stripped.split(":", 1)[1].strip().lower() == "true"
                elif stripped.startswith("note:"):
                    data["note"] = stripped.split(":", 1)[1].strip().strip('"')
                elif stripped.startswith("- "):
                    value = stripped[2:].strip().strip('"').strip("'")
                    if value and not value.startswith("#"):
                        models.append(value)
            if models:
                data["models"] = models
        if not isinstance(data, dict):
            return out
        clean = []
        for entry in data.get("models") or []:
            if isinstance(entry, str) and entry.strip():
                clean.append(entry.strip())
            elif isinstance(entry, dict):
                value = entry.get("provider_model") or entry.get("model") or entry.get("id")
                if isinstance(value, str) and value.strip():
                    clean.append(value.strip())
        out["enabled"] = bool(data.get("enabled", False))
        out["allow_unlisted"] = bool(data.get("allow_unlisted", False))
        out["models"] = clean
        out["note"] = str(data.get("note") or out["note"])
    except Exception as exc:
        out["note"] = f"Blad odczytu whitelisty: {exc}"
    return out


def load_activity_summary(path: Path) -> dict:
    if not path.exists():
        return {
            "exists": False,
            "path": str(path),
            "sessions": [],
            "counts": {"running": 0, "done": 0, "hung": 0, "exhausted": 0, "blocked": 0},
        }
    latest: dict[str, dict] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        sid = str(rec.get("session_id") or "")
        if sid:
            latest[sid] = rec
    sessions = []
    counts = {"running": 0, "done": 0, "hung": 0, "exhausted": 0, "blocked": 0, "other": 0}
    for sid, rec in latest.items():
        state = str(rec.get("state") or "").lower()
        counts[state if state in counts else "other"] += 1
        sessions.append({
            "session_id": sid,
            "role": rec.get("role"),
            "state": state or "unknown",
            "model": rec.get("model"),
            "parent_id": rec.get("parent_id"),
            "last_activity": rec.get("last_activity"),
            "event": rec.get("event"),
            "steps": rec.get("steps"),
            "context_percent": rec.get("context_percent"),
            "compactions": rec.get("compactions"),
            "fork": rec.get("fork"),
            "tier": rec.get("tier"),
        })
    return {"exists": True, "path": str(path), "sessions": sessions, "counts": counts}


def load_context_profiles(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(_read(path))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def provider_of(model: str) -> str:
    """'opencode-go/x' -> 'opencode-go'; brak '/' -> ''."""
    return model.split("/", 1)[0] if "/" in model else ""


def load_worker_pool(policy: Path) -> dict:
    """Pula modeli workerów z models-policy.yaml: provider_allowlist + models[{provider_model, description}].

    Opisy są usera; parser ich nie zmienia poza rozpakowaniem escaped quotes.
    """
    out: dict = {"exists": policy.exists(), "provider_allowlist": [], "models": []}
    if not policy.exists():
        return out
    in_pool = False
    current: dict | None = None
    for line in _read(policy).splitlines():
        if re.match(r"^worker_pool:\s*$", line):
            in_pool = True
            continue
        if in_pool and re.match(r"^\S", line):
            break
        if not in_pool:
            continue
        match = re.match(r"^\s+provider_allowlist:\s*\[(.*?)\]\s*(?:#.*)?$", line)
        if match:
            out["provider_allowlist"] = [
                item.strip().strip("\"'") for item in match.group(1).split(",") if item.strip()
            ]
            continue
        match = re.match(r'^\s+-\s+provider_model:\s*"([^"]+)"', line)
        if match:
            current = {"provider_model": match.group(1), "description": ""}
            out["models"].append(current)
            continue
        match = re.match(r'^\s+description:\s*"(.*)"\s*(?:#.*)?$', line)
        if match and current is not None:
            current["description"] = match.group(1).replace('\\"', '"')
    return out
