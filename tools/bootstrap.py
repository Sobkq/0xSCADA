#!/usr/bin/env python3
"""bootstrap: krotki wywiad srodowiska i bezpieczne uzupelnienie repo.

Tryby: interaktywny (domyslnie), `--answers <yaml|json>`, `--dry-run`, `--force`.

Co robi: wypelnia placeholdery `<provider>/<model>` w `ops/models-policy.yaml`
i `opencode.jsonc`, instaluje hooki oraz (gdy brak) tworzy pierwszy INTENT i M1.
Najpierw waliduje i liczy caly plan; potem zapisuje wszystko albo nic.
Nie sprawdza dostepnosci modeli, nie robi sieci i nie zapisuje sekretow.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402
from lib import modelinfo  # noqa: E402

TOOL = "bootstrap"
PLACEHOLDER = "<provider>/<model>"
MODEL_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.:#-]+$")
HERE = Path(__file__).resolve().parent


@dataclass
class Plan:
    writes: dict[Path, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    hooks: bool = False

    def write(self, path: Path, text: str, note: str) -> None:
        if path.exists() and c.read_text(path) == text:
            self.notes.append(f"bez zmian: {c.rel(path)}")
            return
        self.writes[path] = text
        self.notes.append(note)


def ask(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    raw = input(f"{prompt}{suffix}: ").strip()
    return raw or default


def load_answers(path: Path) -> dict:
    data = c.load_yaml(path)
    if not isinstance(data, dict):
        raise ValueError("answers: oczekiwany obiekt mapy (YAML/JSON)")
    return data


def load_set_models():
    spec = importlib.util.spec_from_file_location("bootstrap_set_models", HERE / "set-models.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def fill_policy(text: str, models: dict[str, str]) -> str:
    """Wypelnia placeholdery w models-policy.yaml z zachowaniem komentarzy."""
    out: list[str] = []
    in_pool = False
    for line in text.splitlines(keepends=True):
        if re.match(r"^worker_pool:\s*$", line):
            in_pool = True
        elif in_pool and re.match(r"^\S", line):
            in_pool = False
        if in_pool or PLACEHOLDER not in line:
            out.append(line)
            continue
        pos = line.find(PLACEHOLDER)
        fallback = line.find("fallback:")
        lead = re.match(r"^\s*([a-z][\w-]*):\s*\{", line)
        role = lead.group(1) if lead and lead.group(1) in models else ""
        if fallback != -1 and fallback < pos:
            out.append(line)
            continue
        if role:
            model = models[role]
        elif "compaction_model" in line and "compaction" in models:
            model = models["compaction"]
        elif "provider_model" in line and "main" in models:
            model = models["main"]
        else:
            out.append(line)
            continue
        line = line[:pos] + model + line[pos + len(PLACEHOLDER):]
        out.append(line)
    return "".join(out)


def intent_text(goal: str, clause: str, ref: str, out_of_scope: list[str], success: list[str]) -> str:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    outside = "\n".join(f"- {item}" for item in out_of_scope) or "- brak"
    wins = "\n".join(f"- {item}" for item in success) or "- tools/lint all zielone"
    return (
        f"---\nstatus: approved\nupdated: {today}\n---\n# INTENT\n\n"
        f"## Cel\n{goal}\n\n"
        f"## Klauzule\n- **I-001** (MUST) {clause} — src: {ref}\n\n"
        f"## Poza zakresem\n{outside}\n\n"
        f"## Kryteria sukcesu\n{wins}\n\n"
        f"## Otwarte pytania\n- brak\n"
    )


def _yaml_str(value: str) -> str:
    """Bezpieczny scalar YAML w cudzysłowach (JSON string jest poprawnym YAML)."""
    return json.dumps(value, ensure_ascii=False)


def roadmap_text(title: str, goal: str, done_when: str, plan_ref: str) -> str:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return (
        f"updated: {today}\n"
        f"milestones:\n"
        f"  - id: M1\n"
        f"    title: {_yaml_str(title)}\n"
        f"    goal: {_yaml_str(goal)}\n"
        f"    done_when: {_yaml_str(done_when)}\n"
        f"    intent_refs: [I-001]\n"
        f"    plan_ref: {_yaml_str(plan_ref)}\n"
    )


def _list(value) -> list[str]:
    if value is None:
        return []
    return [str(x) for x in value] if isinstance(value, list) else [str(value)]


def build_plan(answers: dict, force: bool) -> Plan:
    plan = Plan()

    models_raw = answers.get("models") or {}
    if not isinstance(models_raw, dict):
        plan.errors.append("models musi byc mapa rola -> model")
        models_raw = {}
    models: dict[str, str] = {}
    for role, value in models_raw.items():
        model = str(value or "").strip()
        if role not in modelinfo.ROLES:
            plan.errors.append(f"nieznana rola '{role}' (dozwolone: {', '.join(modelinfo.ROLES)})")
        elif not MODEL_RE.match(model):
            plan.errors.append(f"model '{model}' dla '{role}' nie wyglada na <provider>/<model>")
        else:
            models[role] = model

    if models:
        policy = c.ROOT / "ops" / "models-policy.yaml"
        if not policy.exists():
            plan.errors.append("brak ops/models-policy.yaml")
        else:
            plan.write(policy, fill_policy(c.read_text(policy), models), f"policy: modele {len(models)} rol")

        config = c.ROOT / "opencode.jsonc"
        if not config.exists():
            plan.errors.append("brak opencode.jsonc")
        else:
            sm = load_set_models()
            text = c.read_text(config)
            missing = [role for role in models if role not in sm.current(text)]
            if missing:
                plan.errors.append(f"opencode.jsonc bez bloku agents.<rola>.model: {', '.join(missing)}")
            else:
                for role, model in models.items():
                    text = sm.set_model(text, role, model)
                plan.write(config, text, "opencode.jsonc: modele rol")

    if answers.get("install_hooks"):
        plan.hooks = True

    intent = answers.get("intent") or {}
    intent_path = c.ROOT / "ops" / "INTENT.md"
    if intent and (force or not intent_path.exists()):
        goal = str(intent.get("goal") or "").strip()
        ref = str(intent.get("ref") or "").strip()
        clause = str(intent.get("clause") or "Działa szkielet repo i protokół").strip()
        if not goal:
            plan.errors.append("intent.goal jest wymagany")
        if not ref:
            plan.errors.append("intent.ref (T-...) jest wymagany do utworzenia INTENT")
        elif ref not in c.transcript_refs():
            plan.errors.append(f"intent.ref {ref} nie istnieje w work/transcript/")
        if goal and ref:
            plan.write(
                intent_path,
                intent_text(goal, clause, ref, _list(intent.get("out_of_scope")), _list(intent.get("success"))),
                "INTENT: pierwszy",
            )
    elif intent:
        plan.notes.append("INTENT istnieje - pomijam (uzyj --force)")

    milestone = answers.get("milestone") or {}
    roadmap_path = c.ROOT / "ops" / "ROADMAP.yaml"
    try:
        has_milestones = bool(c.roadmap_milestones())
    except Exception:
        has_milestones = False
    if milestone and (force or not has_milestones):
        title = str(milestone.get("title") or "Fundament").strip()
        done_when = str(milestone.get("done_when") or "tools/lint all przechodzi").strip()
        plan_ref = str(milestone.get("plan_ref") or "E1").strip()
        goal = str(milestone.get("goal") or intent.get("goal") or title).strip()
        if plan_ref not in c.plan_stages():
            plan.errors.append(f"milestone.plan_ref {plan_ref} nie istnieje w ops/PLAN.md")
        else:
            plan.write(roadmap_path, roadmap_text(title, goal, done_when, plan_ref), "ROADMAP: M1")
    elif milestone:
        plan.notes.append("ROADMAP ma juz milestone'y - pomijam (uzyj --force)")
    return plan


def interactive_answers() -> dict:
    answers: dict = {}
    sm = load_set_models()
    config = c.ROOT / "opencode.jsonc"
    current = sm.current(c.read_text(config)) if config.exists() else {}
    print("Bootstrap - Enter zostawia obecna wartosc albo placeholder.")
    models: dict[str, str] = {}
    for role in modelinfo.ROLES:
        value = ask(f"Model dla {role}", current.get(role) or "")
        if value:
            models[role] = value
    if models:
        answers["models"] = models
    answers["install_hooks"] = ask("Zainstalowac hooki git? (t/n)", "t").lower().startswith("t")

    if not (c.ROOT / "ops" / "INTENT.md").exists():
        goal = ask("Cel projektu (1 zdanie)")
        refs = sorted(c.transcript_refs())
        ref = ask("Ref zgody T-... ", refs[-1] if refs else "")
        if goal and ref:
            answers["intent"] = {"goal": goal, "ref": ref}
        elif goal:
            print("Pomijam INTENT: brak refa w work/transcript (uzyj tools/transcript.py).")

    try:
        has_milestones = bool(c.roadmap_milestones())
    except Exception:
        has_milestones = False
    if not has_milestones:
        answers["milestone"] = {
            "title": ask("M1 tytul", "Fundament"),
            "done_when": ask("M1 done_when", "tools/lint all przechodzi"),
        }
    return answers


def apply(plan: Plan) -> None:
    for path, text in plan.writes.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    if plan.hooks:
        subprocess.run([sys.executable, str(HERE / "install-hooks.py")], check=False)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog=TOOL,
        description="Wywiad i uzupelnienie repo: modele rol, hooki, pierwszy INTENT/M1.",
        epilog=(
            "Przyklad --answers (YAML/JSON):\n"
            "models: {main: provider/model, worker: provider/model}\n"
            "install_hooks: true\n"
            "intent: {goal: 'Cel projektu', ref: T-20261210-001}\n"
            "milestone: {title: Fundament, done_when: 'lint all zielone'}\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--answers", help="Plik odpowiedzi YAML/JSON (bez trybu interaktywnego).")
    parser.add_argument("--dry-run", action="store_true", help="Pokaz plan, nic nie zapisuj.")
    parser.add_argument("--force", action="store_true", help="Nadpisz istniejący INTENT/M1.")
    args = parser.parse_args(argv[1:])

    try:
        answers = load_answers(Path(args.answers)) if args.answers else interactive_answers()
    except (OSError, ValueError) as exc:
        print(f"{TOOL}: blad odpowiedzi: {exc}", file=sys.stderr)
        return 1

    plan = build_plan(answers, args.force)
    if plan.errors:
        for message in plan.errors:
            print(f"{TOOL}: BLAD: {message}", file=sys.stderr)
        print(f"{TOOL}: nic nie zapisano", file=sys.stderr)
        return 1

    for note in plan.notes:
        print(f"- {note}")
    if args.dry_run:
        print(f"{TOOL}: dry-run - nic nie zapisano")
        return 0
    if not plan.writes and not plan.hooks:
        print(f"{TOOL}: nic do zrobienia")
        return 0
    apply(plan)
    hooks = ", hooki zainstalowane" if plan.hooks else ""
    print(f"{TOOL}: zapisano {len(plan.writes)} plikow{hooks}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
