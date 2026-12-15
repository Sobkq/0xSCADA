#!/usr/bin/env python3
"""proposal: jedyna droga agenta do plików user-owned (ownership zostaje u usera).

Agent tworzy propozycję z pełną nową treścią pliku i powodem. User zatwierdza
refem T-... (swoje dosłowne "zatwierdzam" w transkrypcie). `apply` zapisuje target
tylko gdy propozycja jest zatwierdzona i plik nie zmienił się od utworzenia.

Użycie:
  tools/proposal.py create --target ops/ROADMAP.yaml --file nowa-tresc --reason "..."
  tools/proposal.py list
  tools/proposal.py show P-0001 [--diff]
  tools/proposal.py approve P-0001 --ref T-YYYYMMDD-NNN
  tools/proposal.py reject P-0001 --reason "..."
  tools/proposal.py apply P-0001

Granica: zgoda to proces (T- w transkrypcie), nie podpis kryptograficzny.
Hash treści chroni przed dryfem, nie przed świadomym agentem z shellem.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402

TOOL = "proposal"
PROPOSALS = c.ROOT / "ops" / "proposals"

# Pliki user-owned z AGENTS.md "Właściciele". Ownership zostaje u usera:
# agent może tylko zaproponować, a zmiana wymaga refa T-... .
USER_OWNED = (
    "ops/ROADMAP.yaml",
    "ops/DIRECTIVES.md",
    "ops/user-messages.md",
    "ops/models-policy.yaml",
    "ops/models/context-profiles.json",
    "ops/models-watch-whitelist.yaml",
)
USER_OWNED_PREFIXES = ("library/",)


def fail(msg: str) -> int:
    print(f"{TOOL}: {msg}", file=sys.stderr)
    return 1


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_target(raw: str) -> str:
    path = PurePosixPath(raw.replace("\\", "/").strip())
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"target '{raw}' musi być względną ścieżką w repo bez '..'")
    return path.as_posix()


def is_user_owned(target: str) -> bool:
    return target in USER_OWNED or any(target.startswith(p) for p in USER_OWNED_PREFIXES)


def proposal_path(pid: str) -> Path:
    return PROPOSALS / f"{pid}.yaml"


def next_id() -> str:
    numbers = []
    if PROPOSALS.is_dir():
        for path in PROPOSALS.glob("P-*.yaml"):
            try:
                numbers.append(int(path.stem.split("-", 1)[1]))
            except (IndexError, ValueError):
                continue
    return f"P-{max(numbers, default=0) + 1:04d}"


def load(pid: str) -> dict:
    path = proposal_path(pid)
    if not path.exists():
        raise FileNotFoundError(f"nie ma propozycji {pid} w ops/proposals/")
    data = c.load_yaml(path)
    if not isinstance(data, dict):
        raise ValueError(f"{pid}: oczekiwany obiekt YAML")
    return data


def save(pid: str, data: dict) -> None:
    PROPOSALS.mkdir(parents=True, exist_ok=True)
    proposal_path(pid).write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )


def target_text(target: str) -> str:
    path = c.ROOT / target
    return c.read_text(path) if path.exists() else ""


def cmd_create(args: argparse.Namespace) -> int:
    try:
        target = normalize_target(args.target)
    except ValueError as exc:
        return fail(str(exc))
    if not is_user_owned(target):
        allowed = ", ".join(USER_OWNED) + ", library/**"
        return fail(f"target '{target}' nie jest user-owned (dozwolone: {allowed})")
    reason = (args.reason or "").strip()
    if not reason:
        return fail("--reason jest wymagany")
    source = Path(args.file)
    if not source.exists():
        return fail(f"brak pliku z nową treścią: {args.file}")
    content = source.read_text(encoding="utf-8-sig")
    if not content.strip():
        return fail("nowa treść jest pusta; propozycja nie może wyczyścić pliku")
    target_path = c.ROOT / target
    base = sha256_text(c.read_text(target_path)) if target_path.exists() else ""
    pid = next_id()
    save(
        pid,
        {
            "id": pid,
            "target": target,
            "status": "draft",
            "proposed_by": args.by or "main",
            "created": now(),
            "reason": reason,
            "base_sha256": base,
            "approved_by": "",
            "approved_at": "",
            "approved_content_sha256": "",
            "applied_at": "",
            "content": content,
        },
    )
    print(f"{TOOL}: {pid} -> {target} (draft; czeka na zgodę usera)")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    paths = sorted(PROPOSALS.glob("P-*.yaml")) if PROPOSALS.is_dir() else []
    if not paths:
        print(f"{TOOL}: brak propozycji")
        return 0
    for path in paths:
        data = c.load_yaml(path) or {}
        print(
            f"{data.get('id', path.stem)} {data.get('status', '?'):8} "
            f"{data.get('target', '?')} - {data.get('reason', '')}"
        )
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    data = load(args.pid)
    print(f"{data.get('id')} {data.get('status')} {data.get('target')}")
    print(f"powód: {data.get('reason')}")
    if data.get("approved_by"):
        print(f"zgoda: {data.get('approved_by')} ({data.get('approved_at')})")
    if data.get("applied_at"):
        print(f"zapisano: {data.get('applied_at')}")
    if args.diff:
        target = str(data.get("target"))
        current = target_text(target).splitlines(keepends=True)
        proposed = str(data.get("content") or "").splitlines(keepends=True)
        diff = difflib.unified_diff(
            current, proposed, fromfile=target, tofile=f"{target} ({data.get('id')})"
        )
        sys.stdout.writelines(diff)
    return 0


def cmd_approve(args: argparse.Namespace) -> int:
    data = load(args.pid)
    if data.get("status") != "draft":
        return fail(f"{args.pid}: status '{data.get('status')}' - approve tylko dla draft")
    ref = args.ref
    if not c.APPROVAL_RE.match(ref):
        return fail(f"ref '{ref}' nie wygląda na T-YYYYMMDD-NNN")
    if ref not in c.transcript_refs():
        return fail(f"ref {ref} nie istnieje w work/transcript/ (najpierw zgoda usera)")
    data["status"] = "approved"
    data["approved_by"] = ref
    data["approved_at"] = now()
    data["approved_content_sha256"] = sha256_text(str(data.get("content") or ""))
    save(args.pid, data)
    print(f"{TOOL}: {args.pid} zaakceptowana przez {ref}")
    return 0


def cmd_reject(args: argparse.Namespace) -> int:
    data = load(args.pid)
    if data.get("status") != "draft":
        return fail(f"{args.pid}: status '{data.get('status')}' - reject tylko dla draft")
    reason = (args.reason or "").strip()
    if not reason:
        return fail("--reason jest wymagany")
    data["status"] = "rejected"
    data["rejected_reason"] = reason
    save(args.pid, data)
    print(f"{TOOL}: {args.pid} odrzucona")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    data = load(args.pid)
    if data.get("status") != "approved":
        return fail(f"{args.pid}: status '{data.get('status')}' - apply tylko po zgodzie")
    # Plik propozycji jest edytowalny przez maina - target walidujemy ponownie.
    try:
        target = normalize_target(str(data.get("target")))
    except ValueError as exc:
        return fail(str(exc))
    if not is_user_owned(target):
        return fail(f"target '{target}' nie jest user-owned")
    content = str(data.get("content") or "")
    if str(data.get("approved_content_sha256") or "") != sha256_text(content):
        return fail("treść propozycji zmieniła się po zgodzie; wymagana nowa zgoda")
    path = c.ROOT / target
    base = str(data.get("base_sha256") or "")
    if base:
        if not path.exists() or sha256_text(c.read_text(path)) != base:
            return fail(
                f"{target} zmienił się od propozycji; zrób nową propozycję na aktualnej treści"
            )
    elif path.exists():
        return fail(f"{target} powstał po propozycji; zrób nową propozycję")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".proposal-tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)
    data["status"] = "applied"
    data["applied_at"] = now()
    save(args.pid, data)
    print(f"{TOOL}: {args.pid} zapisana -> {target}")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog=TOOL,
        description="Propozycje zmian plików user-owned: create/list/show/approve/reject/apply.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create", help="nowa propozycja z pełną treścią")
    create.add_argument("--target", required=True)
    create.add_argument("--file", required=True, help="plik z nową treścią targetu")
    create.add_argument("--reason", required=True)
    create.add_argument("--by", default="main")
    create.set_defaults(func=cmd_create)

    listing = sub.add_parser("list", help="lista propozycji")
    listing.set_defaults(func=cmd_list)

    show = sub.add_parser("show", help="szczegóły propozycji")
    show.add_argument("pid")
    show.add_argument("--diff", action="store_true", help="pokaż unified diff")
    show.set_defaults(func=cmd_show)

    approve = sub.add_parser("approve", help="zgoda usera refem T-...")
    approve.add_argument("pid")
    approve.add_argument("--ref", required=True)
    approve.set_defaults(func=cmd_approve)

    reject = sub.add_parser("reject", help="odrzucenie propozycji")
    reject.add_argument("pid")
    reject.add_argument("--reason", required=True)
    reject.set_defaults(func=cmd_reject)

    apply = sub.add_parser("apply", help="zapis targetu po zgodzie")
    apply.add_argument("pid")
    apply.set_defaults(func=cmd_apply)

    args = parser.parse_args(argv[1:])
    try:
        return args.func(args)
    except (FileNotFoundError, ValueError) as exc:
        return fail(str(exc))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
