#!/usr/bin/env python3
"""set-models: prosty sposób ustawiania modeli per rola w opencode.jsonc."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib import common as c  # noqa: E402
from lib import modelinfo  # noqa: E402

ROOT = c.ROOT  # respektuje STOCK_REPO_ROOT (testy nie dotykaja realnego configu)
CONFIG = ROOT / "opencode.jsonc"
POLICY = ROOT / "ops" / "models-policy.yaml"
ROLES = modelinfo.ROLES
ROLE_HINT = {
    "compaction": "kompaktacja kontekstu (fallback)",
    "main": "T1 — rozmowa, plan, nadzór, push",
    "worker": "T2/T3 — realizacja zadania (profil z puli)",
    "scribe": "T3 — dokumentacja",
    "reviewer": "T1 — niezależny review",
    "critic": "T3 — mikro-review komponentu",
}
LINE_RE = re.compile(r'^\s*"(?P<role>[\w-]+)"\s*:\s*\{\s*"model"\s*:\s*"(?P<model>[^"]*)"\s*\}', re.MULTILINE)


def fail(msg: str) -> None:
    print(f"set-models: {msg}", file=sys.stderr)
    raise SystemExit(1)


def read_config() -> str:
    if not CONFIG.exists():
        fail(f"brak {CONFIG.relative_to(ROOT)}")
    return CONFIG.read_text(encoding="utf-8")


def current(text: str) -> dict[str, str]:
    return {m.group("role"): m.group("model") for m in LINE_RE.finditer(text)}


def available_models() -> list[str]:
    cli = modelinfo.find_opencode_cli()
    if not cli:
        print("set-models: nie znalazłem 'opencode-cli' (allowlista); wpisz model ręcznie", file=sys.stderr)
        return []
    try:
        out = subprocess.run([cli, "models"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"set-models: nie mogę uruchomić 'opencode models' ({exc}); wpisz model ręcznie", file=sys.stderr)
        return []
    if out.returncode != 0:
        print("set-models: 'opencode models' zwrócił błąd; wpisz model ręcznie", file=sys.stderr)
        return []
    return [line.strip() for line in out.stdout.splitlines() if "/" in line and " " not in line.strip()]


def set_model(text: str, role: str, model: str) -> str:
    if role not in ROLES:
        fail(f"nieznana rola '{role}'. Dostępne: {', '.join(ROLES)}")
    if not model or '"' in model:
        fail("model nie może być pusty ani zawierać cudzysłowu")
    if role not in current(text):
        fail("w opencode.jsonc nie znalazłem bloku agents.<rola>.model")

    def repl(m: re.Match[str]) -> str:
        if m.group("role") != role:
            return m.group(0)
        return m.group(0)[: m.start("model") - m.start(0)] + model + m.group(0)[m.end("model") - m.start(0) :]

    return LINE_RE.sub(repl, text)


def cmd_show() -> int:
    models = current(read_config())
    width = max(len(r) for r in ROLES)
    for role in ROLES:
        print(f"{role.ljust(width)}  {models.get(role, '<brak>').ljust(45)}  {ROLE_HINT[role]}")
    return 0


def cmd_set_all(model: str) -> int:
    text = read_config()
    for role in ROLES:
        text = set_model(text, role, model)
    CONFIG.write_text(text, encoding="utf-8")
    print(f"set-models: wszystkie role -> {model}")
    return 0


def cmd_list() -> int:
    models = available_models()
    if not models:
        return 1
    for m in models:
        print(m)
    return 0


# ------------------------------------------------------------------ worker pool
# Pula modeli workerów żyje w ops/models-policy.yaml (sekcja worker_pool).
# Opisy pisze user; narzędzie ich nie wymyśla.

def _escape_desc(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def _pool_block(allow: list[str], models: list[dict]) -> str:
    lines = ["worker_pool:", f"  provider_allowlist: [{', '.join(allow)}]", "  models:"]
    for entry in models:
        lines.append(f'    - provider_model: "{entry["provider_model"]}"')
        lines.append(f'      description: "{_escape_desc(entry["description"])}"')
    return "\n".join(lines) + "\n"


def write_pool(allow: list[str], models: list[dict]) -> None:
    if not POLICY.exists():
        fail(f"brak {POLICY.relative_to(ROOT)}")
    lines = POLICY.read_text(encoding="utf-8").splitlines(keepends=True)
    start = end = None
    for i, line in enumerate(lines):
        if re.match(r"^worker_pool:\s*$", line):
            start = i
            j = i + 1
            while j < len(lines) and not re.match(r"^\S", lines[j]):
                j += 1
            end = j
            break
    block = _pool_block(allow, models)
    if start is None:
        text = "".join(lines)
        if text and not text.endswith("\n"):
            text += "\n"
        POLICY.write_text(text + "\n" + block, encoding="utf-8")
    else:
        POLICY.write_text("".join(lines[:start]) + block + "".join(lines[end:]), encoding="utf-8")


def _pool() -> dict:
    pool = modelinfo.load_worker_pool(POLICY)
    allow = list(pool.get("provider_allowlist") or [])
    models = [dict(entry) for entry in pool.get("models") or []]
    return {"provider_allowlist": allow, "models": models}


def _validate_pool_model(allow: list[str], model: str) -> None:
    if not model or " " in model or '"' in model:
        fail("model nie może być pusty ani zawierać spacji/cudzysłowu")
    provider = modelinfo.provider_of(model)
    if allow and provider not in allow:
        fail(f"provider '{provider}' spoza allowlisty {allow}; user wymaga opencode-go")


def cmd_pool_show() -> int:
    pool = _pool()
    allow = ", ".join(pool["provider_allowlist"]) or "<brak>"
    print(f"worker_pool (provider_allowlist: {allow})")
    if not pool["models"]:
        print("  <pula pusta>")
    for entry in pool["models"]:
        print(f"  {entry['provider_model'].ljust(45)} {entry['description']}")
    return 0


def cmd_pool_add(model: str, desc: str) -> int:
    pool = _pool()
    _validate_pool_model(pool["provider_allowlist"], model)
    if any(entry["provider_model"] == model for entry in pool["models"]):
        fail(f"{model} już jest w puli; opis zmienisz przez --pool-desc")
    if not desc:
        desc = input("Opis charakterystyki (pisany przez usera): ").strip()
    if not desc:
        fail("opis jest wymagany; agent go nie wymyśla")
    pool["models"].append({"provider_model": model, "description": desc})
    write_pool(pool["provider_allowlist"], pool["models"])
    print(f"set-models: pula + {model}")
    return 0


def cmd_pool_remove(model: str) -> int:
    pool = _pool()
    kept = [entry for entry in pool["models"] if entry["provider_model"] != model]
    if len(kept) == len(pool["models"]):
        fail(f"{model} nie ma w puli")
    write_pool(pool["provider_allowlist"], kept)
    print(f"set-models: pula - {model}")
    return 0


def cmd_pool_desc(model: str, desc: str) -> int:
    pool = _pool()
    for entry in pool["models"]:
        if entry["provider_model"] == model:
            entry["description"] = desc
            write_pool(pool["provider_allowlist"], pool["models"])
            print(f"set-models: opis {model} zaktualizowany")
            return 0
    fail(f"{model} nie ma w puli")
    return 1


def interactive() -> int:
    while True:
        text = read_config()
        models = current(text)
        print("\nAktualne modele:")
        for i, role in enumerate(ROLES, 1):
            print(f"  {i}) {role.ljust(12)} {models.get(role, '<brak>')}")
        print("  q) wyjdź")
        choice = input("\nWybierz rolę (numer) albo 'q': ").strip().lower()
        if choice in ("q", "quit", ""):
            return 0
        if not choice.isdigit() or not (1 <= int(choice) <= len(ROLES)):
            print("Nieprawidłowy wybór.")
            continue
        role = ROLES[int(choice) - 1]

        known = available_models()
        if known:
            print(f"\nDostępne modele ({len(known)}):")
            for i, m in enumerate(known, 1):
                print(f"  {i}) {m}")
            raw = input(f"\nModel dla '{role}' (numer lub pełna nazwa, Enter = bez zmian): ").strip()
            if not raw:
                continue
            if raw.isdigit() and 1 <= int(raw) <= len(known):
                model = known[int(raw) - 1]
            else:
                model = raw
            if model not in known:
                print(f"UWAGA: '{model}' nie ma na liście 'opencode models' — zapisuję mimo to.")
        else:
            model = input(f"Model dla '{role}': ").strip()
            if not model:
                continue

        CONFIG.write_text(set_model(text, role, model), encoding="utf-8")
        print(f"Zapisano: {role} -> {model}")


def main(argv: list[str]) -> int:
    args = argv[1:]
    if not args:
        return interactive()
    if args[0] in ("--show", "show"):
        return cmd_show()
    if args[0] in ("--list", "list"):
        return cmd_list()
    if args[0] == "--pool-show":
        return cmd_pool_show()
    if args[0] == "--pool-add":
        if len(args) not in (2, 3):
            print("Użycie: tools/set-models --pool-add <model> [opis]", file=sys.stderr)
            return 1
        return cmd_pool_add(args[1], args[2] if len(args) == 3 else "")
    if args[0] == "--pool-remove":
        if len(args) != 2:
            print("Użycie: tools/set-models --pool-remove <model>", file=sys.stderr)
            return 1
        return cmd_pool_remove(args[1])
    if args[0] == "--pool-desc":
        if len(args) != 3:
            print("Użycie: tools/set-models --pool-desc <model> <opis>", file=sys.stderr)
            return 1
        return cmd_pool_desc(args[1], args[2])
    if args[0] in ("--set", "set"):
        if len(args) != 3:
            print("Użycie: tools/set-models --set <rola> <model>", file=sys.stderr)
            return 1
        CONFIG.write_text(set_model(read_config(), args[1], args[2]), encoding="utf-8")
        print(f"set-models: {args[1]} -> {args[2]}")
        return 0
    if args[0] in ("--all", "all"):
        if len(args) != 2:
            print("Użycie: tools/set-models --all <model>", file=sys.stderr)
            return 1
        return cmd_set_all(args[1])
    print(
        "Użycie:\n"
        "  tools/set-models                         # interaktywnie\n"
        "  tools/set-models --show                  # pokaż przypisania ról\n"
        "  tools/set-models --list                  # modele z 'opencode models'\n"
        "  tools/set-models --set <rola> <model>\n"
        "  tools/set-models --all <model>\n"
        "  tools/set-models --pool-show             # pula modeli workerów\n"
        "  tools/set-models --pool-add <model> [opis]\n"
        "  tools/set-models --pool-remove <model>\n"
        "  tools/set-models --pool-desc <model> <opis>",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
