#!/usr/bin/env python3
"""fork: rejestr forkow, cieple bazy, join i rotacja z transferem dzieci.

Rejestr: work/state/forks.json (atomowy zapis + lock).
Cieple bazy: work/state/warm-sessions.json.
Wiadomosci: work/mail/<fork>/<ts>-<kind>-from-<fork>.md.

Nie uruchamia modeli w testach: CLI jest wstrzykiwane przez OPENCODE_CLI.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402
from lib import modelinfo  # noqa: E402

TOOL = "fork"
ROOT = c.ROOT
REGISTRY = Path(os.environ.get("STOCK_FORKS") or ROOT / "work" / "state" / "forks.json")
WARM_FILE = Path(os.environ.get("STOCK_WARM") or ROOT / "work" / "state" / "warm-sessions.json")
MAIL = ROOT / "work" / "mail"
LOCK = ROOT / ".tools" / "forks.lock"
ACTIVITY = ROOT / "work" / "state" / "activity.jsonl"

STATES = ("requested", "running", "joined", "abandoned", "failed", "superseded")
OPEN_STATES = ("requested", "running")
MAX_DEPTH = 2
MAX_FANOUT = 3
MAX_FORKS = 6
HIERARCHY = {
    "main": ("worker", "reviewer", "scribe", "critic"),
    "worker": ("critic",),
    "reviewer": (),
    "scribe": (),
    "critic": (),
}


def eprint(msg: str) -> None:
    print(f"{TOOL}: {msg}", file=sys.stderr)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _read_json(path: Path, default: dict) -> dict:
    if not path.exists():
        return default
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"{c.rel(path)}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{c.rel(path)}: oczekiwano obiektu JSON")
    return data


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


class Lock:
    def __init__(self, path: Path = LOCK, timeout: float = 5.0) -> None:
        self.path = path
        self.timeout = timeout

    def _stale(self) -> bool:
        try:
            raw = self.path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            return False
        if not raw:
            # Twórca locka mógł jeszcze nie zapisać PID: nie uznawaj świeżego pustego pliku za martwy.
            try:
                return (time.time() - self.path.stat().st_mtime) > 10
            except OSError:
                return True
        try:
            pid = int(raw)
        except ValueError:
            return True
        if pid <= 0:
            return True
        if os.name == "nt":
            import ctypes

            handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if not handle:
                return True
            ctypes.windll.kernel32.CloseHandle(handle)
            return False
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except OSError:
            return False
        return False

    def __enter__(self) -> "Lock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, str(os.getpid()).encode())
                os.close(fd)
                return self
            except FileExistsError:
                if self._stale():
                    try:
                        self.path.unlink()
                    except FileNotFoundError:
                        pass
                    except OSError:
                        # Ktoś właśnie trzyma lock (np. okno tworzenia); spróbuj ponownie.
                        time.sleep(0.1)
                    continue
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"nie mogę zdobyć blokady {c.rel(self.path)}")
                time.sleep(0.1)

    def __exit__(self, *exc: object) -> None:
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


def load_registry() -> dict:
    data = _read_json(REGISTRY, {"next": 0, "owner": None, "forks": {}})
    data.setdefault("next", 0)
    data.setdefault("owner", None)
    data.setdefault("forks", {})
    if not isinstance(data["forks"], dict):
        raise ValueError("rejestr: 'forks' musi być mapą")
    return data


def save_registry(data: dict) -> None:
    _write_json(REGISTRY, data)


def load_warm() -> dict:
    data = _read_json(WARM_FILE, {})
    return data


def save_warm(data: dict) -> None:
    _write_json(WARM_FILE, data)


def next_id(data: dict) -> str:
    existing = [
        int(fid[2:]) for fid in (data.get("forks") or {})
        if re.fullmatch(r"F-\d{4}", str(fid))
    ]
    number = max(int(data.get("next") or 0), (max(existing) + 1) if existing else 0)
    data["next"] = number + 1
    return f"F-{number:04d}"


def get_fork(data: dict, fork_id: str) -> dict:
    fork = (data.get("forks") or {}).get(fork_id)
    if not isinstance(fork, dict):
        raise ValueError(f"nie ma forka {fork_id} w rejestrze")
    return fork


def depth(data: dict, fork_id: str) -> int:
    seen: set[str] = set()
    level = 0
    current = fork_id
    while current and current not in seen:
        seen.add(current)
        parent = get_fork(data, current).get("parent")
        if not parent:
            return level
        level += 1
        current = str(parent)
    return level


def open_children(data: dict, fork_id: str) -> list[str]:
    return [
        fid for fid, fork in (data.get("forks") or {}).items()
        if isinstance(fork, dict) and str(fork.get("parent")) == fork_id
        and str(fork.get("state")) in OPEN_STATES
    ]


def open_forks(data: dict, include_root: bool = False) -> list[str]:
    """Otwarte forki; root F-0000 to bieżąca sesja, nie dziecko (domyślnie pomijany)."""
    return [
        fid for fid, fork in (data.get("forks") or {}).items()
        if isinstance(fork, dict) and str(fork.get("state")) in OPEN_STATES
        and (include_root or fid != "F-0000")
    ]


def descendants(data: dict, fork_id: str) -> list[str]:
    found: list[str] = []
    stack = [fork_id]
    seen = {fork_id}
    while stack:
        current = stack.pop()
        for fid, fork in (data.get("forks") or {}).items():
            if fid in seen or not isinstance(fork, dict):
                continue
            if str(fork.get("parent")) == current:
                seen.add(fid)
                found.append(fid)
                stack.append(fid)
    return found


def fingerprint(agent: str | None = None) -> str:
    """Hash zasad dla ciepłej bazy: AGENTS + skills index + config + plik agenta."""
    h = hashlib.sha256()
    files = ["AGENTS.md", "docs/SKILLS.md", "opencode.jsonc"]
    if agent:
        files.append(f".opencode/agents/{agent}.md")
    for rel in files:
        path = ROOT / rel
        h.update(rel.encode())
        if path.exists():
            h.update(path.read_bytes())
        else:
            h.update(b"<missing>")
    return "sha256:" + h.hexdigest()


def warm_entry(agent: str) -> dict | None:
    entry = load_warm().get(agent)
    return entry if isinstance(entry, dict) else None


def require_warm(agent: str) -> dict:
    entry = warm_entry(agent)
    if not entry:
        raise ValueError(f"brak ciepłej bazy dla agenta {agent} (tools/fork.py warm --agent {agent})")
    if str(entry.get("status")) != "warm":
        raise ValueError(f"ciepła baza {agent}: status {entry.get('status')} != warm")
    if str(entry.get("fingerprint")) != fingerprint(agent):
        raise ValueError(f"ciepła baza {agent}: stale (fingerprint); re-warm przed użyciem")
    if not entry.get("session"):
        raise ValueError(f"ciepła baza {agent}: brak session")
    return entry


def append_activity(fork_id: str, fork: dict, event: str, state: str) -> None:
    ACTIVITY.parent.mkdir(parents=True, exist_ok=True)
    rec = {
        "session_id": fork.get("session"),
        "role": fork.get("agent"),
        "parent_id": (fork.get("parent") or None),
        "model": fork.get("model"),
        "state": state,
        "event": event,
        "fork": fork_id,
        "last_activity": now_iso(),
        "ts": now_iso(),
    }
    with ACTIVITY.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def notify(parent_id: str | None, child_id: str, kind: str, text: str,
           agent: str = "", session: str = "") -> None:
    if not parent_id:
        return
    directory = MAIL / str(parent_id)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{_stamp()}-{kind}-from-{child_id}.md"
    body = (
        "---\n"
        f"from: {child_id}\n"
        f"to: {parent_id}\n"
        f"agent: {agent}\n"
        f"session: {session}\n"
        f"kind: {kind}\n"
        f"ts: {now_iso()}\n"
        "---\n"
        f"{text.strip()}\n"
    )
    path.write_text(body, encoding="utf-8")


def cli_parts() -> list[str]:
    raw = os.environ.get("OPENCODE_CLI")
    if raw:
        return [part.strip('"') for part in shlex.split(raw, posix=False) if part.strip('"')]
    found = modelinfo.find_opencode_cli()
    if not found:
        raise ValueError("nie znaleziono opencode CLI (ustaw OPENCODE_CLI)")
    return [found]


def extract_session_id(text: str) -> str | None:
    match = re.search(r'"(?:sessionID|session_id|id)"\s*:\s*"(ses_[^"]+)"', text)
    return match.group(1) if match else None


def list_sessions(cli: list[str]) -> set[str]:
    try:
        proc = subprocess.run(
            [*cli, "session", "list", "--format", "json"],
            cwd=ROOT, capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return set()
    if proc.returncode != 0:
        return set()
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return set()
    ids = set()
    for item in data if isinstance(data, list) else []:
        if isinstance(item, dict):
            value = item.get("id") or item.get("sessionID") or item.get("session_id")
            if value:
                ids.add(str(value))
    return ids


def _run_cli(cli: list[str], args: list[str], timeout: int) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            [*cli, *args], cwd=ROOT, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        eprint(f"CLI timeout po {timeout}s")
    except OSError as exc:
        eprint(f"CLI error: {exc}")
    return None


def cmd_init(args: argparse.Namespace) -> int:
    with Lock():
        data = load_registry()
        if "F-0000" in data["forks"]:
            print("F-0000 już istnieje")
            return 0
        data["forks"]["F-0000"] = {
            "agent": args.agent,
            "session": args.session,
            "parent": None,
            "state": "running",
            "owner": None,
            "purpose": "root",
            "scope": [],
            "model": args.model,
            "deadline": None,
            "created": now_iso(),
            "updated": now_iso(),
        }
        data["owner"] = args.session
        data["next"] = max(1, int(data.get("next") or 0))
        save_registry(data)
    print("F-0000 (root)")
    return 0


def cmd_warm(args: argparse.Namespace) -> int:
    if args.check:
        entry = warm_entry(args.agent)
        if not entry:
            print(f"{args.agent}: brak ciepłej bazy")
            return 1
        fresh = str(entry.get("fingerprint")) == fingerprint(args.agent)
        print(f"{args.agent}: status={entry.get('status')} fresh={fresh} session={entry.get('session')}")
        return 0 if fresh and entry.get("status") == "warm" else 1

    session = args.session
    model = args.model
    if not session:
        try:
            cli = cli_parts()
        except ValueError as exc:
            eprint(str(exc))
            return 1
        command = [*cli, "run", "--agent", args.agent]
        if model:
            command += ["--model", model]
        command += ["--auto", "--format", "json",
                    "To jest baza ciepła: nie wykonuj pracy. Odpowiedz tylko: READY."]
        proc = _run_cli(cli, command[len(cli):], args.timeout)
        if proc is None or proc.returncode != 0:
            eprint("nie udało się utworzyć ciepłej bazy")
            return 1
        session = extract_session_id(proc.stdout + proc.stderr)
        if not session:
            eprint("CLI nie zwróciło session id dla ciepłej bazy")
            return 1
    with Lock():
        data = load_warm()
        data[args.agent] = {
            "session": session,
            "model": model,
            "fingerprint": fingerprint(args.agent),
            "status": "warm",
            "updated": now_iso(),
        }
        save_warm(data)
    print(f"{args.agent}: warm {session}")
    return 0


def cmd_request(args: argparse.Namespace) -> int:
    try:
        with Lock():
            data = load_registry()
            parent = get_fork(data, args.parent)
            if str(parent.get("state")) != "running":
                raise ValueError(f"rodzic {args.parent} nie jest running (state={parent.get('state')})")
            level = depth(data, args.parent) + 1
            if level > MAX_DEPTH:
                raise ValueError(f"depth {level} > {MAX_DEPTH}")
            if len(open_children(data, args.parent)) >= MAX_FANOUT:
                raise ValueError(f"fanout > {MAX_FANOUT} dla {args.parent}")
            if len([f for f in open_forks(data) if f != "F-0000"]) >= MAX_FORKS:
                raise ValueError(f"limit {MAX_FORKS} otwartych forków")
            parent_agent = str(parent.get("agent") or "")
            allowed = HIERARCHY.get(parent_agent, ())
            if args.agent not in allowed:
                raise ValueError(
                    f"agent {args.agent} nie może być dzieckiem {parent_agent} "
                    f"(dozwolone: {', '.join(allowed) or 'brak'})"
                )
            if not args.purpose.strip():
                raise ValueError("--purpose jest wymagane")
            scope = [str(x) for x in args.scope if str(x).strip()]
            if not scope:
                raise ValueError("--scope jest wymagane (min. 1 glob)")
            for sibling_id in open_children(data, args.parent):
                sibling = get_fork(data, sibling_id)
                if c.scopes_overlap(scope, [str(x) for x in sibling.get("scope") or []]):
                    raise ValueError(f"scope nakłada się z rodzeństwem {sibling_id}")
            fork_id = next_id(data)
            deadline = (datetime.now(timezone.utc) + timedelta(minutes=args.deadline_minutes)).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            )
            data["forks"][fork_id] = {
                "agent": args.agent,
                "session": None,
                "parent": args.parent,
                "state": "requested",
                "owner": parent.get("session"),
                "purpose": args.purpose.strip(),
                "scope": scope,
                "mode": args.mode,
                "model": args.model or parent.get("model"),
                "deadline": deadline,
                "created": now_iso(),
                "updated": now_iso(),
            }
            save_registry(data)
    except (ValueError, TimeoutError) as exc:
        eprint(str(exc))
        return 1
    print(fork_id)
    return 0


def cmd_spawn(args: argparse.Namespace) -> int:
    try:
        data = load_registry()
        fork = get_fork(data, args.fork)
        if str(fork.get("state")) != "requested":
            raise ValueError(f"{args.fork}: state {fork.get('state')} != requested")
        parent = get_fork(data, str(fork.get("parent"))) if fork.get("parent") else None
        agent = str(fork.get("agent") or "")
        if fork.get("mode") == "warm":
            base_session = str(require_warm(agent).get("session"))
            model = fork.get("model") or require_warm(agent).get("model")
        else:
            if not parent or not parent.get("session"):
                raise ValueError("fork inherit wymaga sesji rodzica")
            base_session = str(parent.get("session"))
            model = fork.get("model") or parent.get("model")
        brief = ""
        if args.brief_file:
            brief = Path(args.brief_file).read_text(encoding="utf-8-sig")
        elif args.brief:
            brief = args.brief
        if not brief.strip():
            raise ValueError("--brief albo --brief-file jest wymagane")
        cli = cli_parts()
    except (ValueError, OSError) as exc:
        eprint(str(exc))
        return 1

    before = list_sessions(cli) if args.discover == "list" else set()
    command = [*cli, "run", "--session", base_session, "--fork", "--agent", agent]
    if model:
        command += ["--model", str(model)]
    command += ["--auto", "--format", "json", brief]
    log_dir = MAIL / args.fork
    log_dir.mkdir(parents=True, exist_ok=True)
    log = log_dir / f"spawn-{_stamp()}.log"
    log.write_text("$ " + " ".join(command[:6]) + " ...\n", encoding="utf-8")
    proc = _run_cli(cli, command[len(cli):], args.timeout)
    if proc is not None:
        log.write_text(log.read_text(encoding="utf-8") + (proc.stdout or "") + (proc.stderr or ""),
                       encoding="utf-8")
    session = extract_session_id((proc.stdout if proc else "") + (proc.stderr if proc else ""))
    if not session and args.discover == "list":
        after = list_sessions(cli)
        new = sorted(after - before)
        session = new[-1] if len(new) == 1 else None
    with Lock():
        data = load_registry()
        fork = get_fork(data, args.fork)
        if session and proc is not None and proc.returncode == 0:
            fork.update(state="running", session=session, started=now_iso(), updated=now_iso())
            rc = 0
        else:
            fork.update(state="failed", reason="spawn bez session id albo CLI != 0",
                        updated=now_iso())
            notify(str(fork.get("parent")), args.fork, "spawn-failed",
                   f"spawn nie dał sesji (rc={proc.returncode if proc else 'timeout'})",
                   agent=str(fork.get("agent")), session=str(fork.get("session") or ""))
            rc = 1
        save_registry(data)
        if rc == 0:
            append_activity(args.fork, fork, "fork-spawned", "running")
    print(f"{args.fork}: {fork.get('state')} session={fork.get('session')}")
    return rc


def cmd_finish(args: argparse.Namespace) -> int:
    result = Path(args.result)
    if not result.exists():
        eprint(f"brak pliku wyniku {args.result}")
        return 1
    try:
        with Lock():
            data = load_registry()
            fork = get_fork(data, args.fork)
            if str(fork.get("state")) != "running":
                raise ValueError(f"{args.fork}: state {fork.get('state')} != running")
            children = open_children(data, args.fork)
            if children:
                raise ValueError(f"{args.fork}: ma otwarte dzieci {', '.join(children)} - najpierw join/abandon")
            fork.update(result=c.rel(result), summary=args.summary or "",
                        finished_at=now_iso(), updated=now_iso())
            save_registry(data)
            notify(str(fork.get("parent")), args.fork, "finish", args.summary or f"wynik: {c.rel(result)}",
                   agent=str(fork.get("agent")), session=str(fork.get("session") or ""))
    except (ValueError, TimeoutError) as exc:
        eprint(str(exc))
        return 1
    print(f"{args.fork}: finished (czeka na join)")
    return 0


def cmd_join(args: argparse.Namespace) -> int:
    try:
        with Lock():
            data = load_registry()
            fork = get_fork(data, args.fork)
            state = str(fork.get("state"))
            if state == "joined":
                print(f"{args.fork}: już joined")
                return 0
            if state == "running" and not fork.get("result"):
                raise ValueError(f"{args.fork}: brak wyniku; dziecko jeszcze nie skończyło")
            if state not in ("running", "failed", "abandoned"):
                raise ValueError(f"{args.fork}: nie można join ze state {state}")
            children = open_children(data, args.fork)
            if children:
                raise ValueError(f"{args.fork}: ma otwarte dzieci {', '.join(children)} - najpierw join/abandon")
            fork.update(state="joined", joined_at=now_iso(), updated=now_iso())
            save_registry(data)
            append_activity(args.fork, fork, "fork-joined", "done")
    except (ValueError, TimeoutError) as exc:
        eprint(str(exc))
        return 1
    print(f"{args.fork}: joined")
    return 0


def cmd_abandon(args: argparse.Namespace) -> int:
    try:
        with Lock():
            data = load_registry()
            fork = get_fork(data, args.fork)
            if str(fork.get("state")) not in OPEN_STATES:
                raise ValueError(f"{args.fork}: state {fork.get('state')} nie jest otwarty")
            children = open_children(data, args.fork)
            if children:
                raise ValueError(f"{args.fork}: ma otwarte dzieci {', '.join(children)} - najpierw join/abandon")
            fork.update(state="abandoned", reason=args.reason, updated=now_iso())
            save_registry(data)
            notify(str(fork.get("parent")), args.fork, "abandon", args.reason,
                   agent=str(fork.get("agent")), session=str(fork.get("session") or ""))
    except (ValueError, TimeoutError) as exc:
        eprint(str(exc))
        return 1
    print(f"{args.fork}: abandoned")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    try:
        data = load_registry()
    except ValueError as exc:
        eprint(str(exc))
        return 1
    if args.parent:
        if args.parent not in (data.get("forks") or {}):
            eprint(f"nie ma forka {args.parent} w rejestrze")
            return 1
        found = [
            fid for fid in descendants(data, args.parent)
            if str((data["forks"].get(fid) or {}).get("state")) in OPEN_STATES
        ]
    else:
        found = open_forks(data)
    rows = []
    for fork_id in sorted(found):
        fork = get_fork(data, fork_id)
        rows.append({
            "fork": fork_id,
            "agent": fork.get("agent"),
            "state": fork.get("state"),
            "session": fork.get("session"),
            "parent": fork.get("parent"),
            "purpose": fork.get("purpose"),
            "deadline": fork.get("deadline"),
        })
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        for row in rows:
            print(f"{row['fork']} agent={row['agent']} state={row['state']} "
                  f"session={row['session']} purpose={row['purpose']}")
    if rows:
        eprint(f"{len(rows)} otwartych forków - join/abandon przed zakończeniem")
        return 1
    print("fork: check OK (0 otwartych)")
    return 0


def _latest_activity(session: str) -> dict | None:
    if not ACTIVITY.exists():
        return None
    found = None
    for line in ACTIVITY.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if str(rec.get("session_id")) == session:
            found = rec
    return found


def cmd_reap(args: argparse.Namespace) -> int:
    now = now_iso()
    changed = 0
    try:
        with Lock():
            data = load_registry()
            for fork_id, fork in list((data.get("forks") or {}).items()):
                if not isinstance(fork, dict) or str(fork.get("state")) not in OPEN_STATES:
                    continue
                if fork.get("result"):
                    continue
                reason = ""
                deadline = str(fork.get("deadline") or "")
                if deadline and deadline < now:
                    reason = "deadline"
                elif fork.get("session"):
                    rec = _latest_activity(str(fork.get("session")))
                    state = str((rec or {}).get("state") or "")
                    if state in ("done", "hung", "exhausted"):
                        reason = f"session-{state}"
                if reason:
                    fork.update(state="failed", reason=reason, updated=now_iso())
                    notify(str(fork.get("parent")), fork_id, "reap", f"fork martwy: {reason}",
                           agent=str(fork.get("agent")), session=str(fork.get("session") or ""))
                    changed += 1
            if changed:
                save_registry(data)
    except (ValueError, TimeoutError) as exc:
        eprint(str(exc))
        return 1
    print(f"fork: reap {changed}")
    return 0


def cmd_rotate(args: argparse.Namespace) -> int:
    handoff = Path(args.handoff)
    if not handoff.exists():
        eprint(f"brak handoffu {args.handoff}")
        return 1
    if not handoff.read_text(encoding="utf-8-sig", errors="replace").strip():
        eprint(f"handoff {args.handoff} jest pusty")
        return 1
    try:
        with Lock():
            data = load_registry()
            old = get_fork(data, args.fork)
            if str(old.get("state")) != "running":
                raise ValueError(f"{args.fork}: state {old.get('state')} != running")
            agent = str(old.get("agent") or "")
            warm = require_warm(agent)
            successor_id = next_id(data)
            successor = {
                "agent": agent,
                "session": None,
                "warm_base": warm.get("session"),
                "parent": old.get("parent"),
                "state": "requested",
                "owner": old.get("owner"),
                "purpose": f"rotation successor of {args.fork}",
                "scope": list(old.get("scope") or []),
                "mode": "warm",
                "model": old.get("model") or warm.get("model"),
                "deadline": (datetime.now(timezone.utc) + timedelta(minutes=args.deadline_minutes)).strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                ),
                "rotated_from": args.fork,
                "handoff": c.rel(handoff),
                "created": now_iso(),
                "updated": now_iso(),
            }
            data["forks"][successor_id] = successor
            transferred = 0
            for fork_id, fork in (data.get("forks") or {}).items():
                if fork_id == successor_id or not isinstance(fork, dict):
                    continue
                if str(fork.get("parent")) == args.fork and str(fork.get("state")) in OPEN_STATES:
                    fork["parent"] = successor_id
                    fork["updated"] = now_iso()
                    transferred += 1
            old.update(state="superseded", successor=successor_id, updated=now_iso())
            save_registry(data)
            notify(str(old.get("parent")), args.fork, "rotate",
                   f"sukcesor: {successor_id}; przeniesione dzieci: {transferred}",
                   agent=agent, session=str(old.get("session") or ""))
    except (ValueError, TimeoutError) as exc:
        eprint(str(exc))
        return 1
    print(f"{successor_id}: successor of {args.fork} (children={transferred})")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    try:
        data = load_registry()
    except ValueError as exc:
        eprint(str(exc))
        return 1
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    print(f"owner={data.get('owner')} next={data.get('next')}")
    for fork_id, fork in sorted((data.get("forks") or {}).items()):
        print(f"{fork_id} agent={fork.get('agent')} state={fork.get('state')} "
              f"parent={fork.get('parent')} session={fork.get('session')}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog=TOOL, description="Rejestr forków, ciepłe bazy, join, rotacja.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="utwórz root F-0000")
    p.add_argument("--session", required=True)
    p.add_argument("--agent", default="main")
    p.add_argument("--model", default=None)
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("warm", help="ciepła baza agenta")
    p.add_argument("--agent", required=True)
    p.add_argument("--session", default=None)
    p.add_argument("--model", default=None)
    p.add_argument("--timeout", type=int, default=600)
    p.add_argument("--check", action="store_true")
    p.set_defaults(func=cmd_warm)

    p = sub.add_parser("request", help="zgłoś fork (walidacja niezmienników)")
    p.add_argument("--parent", required=True)
    p.add_argument("--agent", required=True)
    p.add_argument("--purpose", required=True)
    p.add_argument("--scope", action="append", default=[])
    p.add_argument("--mode", choices=("inherit", "warm"), default="inherit")
    p.add_argument("--model", default=None)
    p.add_argument("--deadline-minutes", type=int, default=60)
    p.set_defaults(func=cmd_request)

    p = sub.add_parser("spawn", help="uruchom fork przez CLI")
    p.add_argument("fork")
    p.add_argument("--brief", default="")
    p.add_argument("--brief-file", default="")
    p.add_argument("--timeout", type=int, default=900)
    p.add_argument("--discover", choices=("json", "list"), default="json")
    p.set_defaults(func=cmd_spawn)

    p = sub.add_parser("finish", help="dziecko kończy i zapisuje wynik")
    p.add_argument("fork")
    p.add_argument("--result", required=True)
    p.add_argument("--summary", default="")
    p.set_defaults(func=cmd_finish)

    p = sub.add_parser("join", help="rodzic odbiera dziecko")
    p.add_argument("fork")
    p.set_defaults(func=cmd_join)

    p = sub.add_parser("abandon", help="porzuć fork z powodem")
    p.add_argument("fork")
    p.add_argument("--reason", required=True)
    p.set_defaults(func=cmd_abandon)

    p = sub.add_parser("check", help="czy są otwarte forki (exit 1)")
    p.add_argument("--parent", default="")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("reap", help="zbierz martwe/przeterminowane forki")
    p.set_defaults(func=cmd_reap)

    p = sub.add_parser("rotate", help="rotacja forka z transferem dzieci")
    p.add_argument("fork")
    p.add_argument("--handoff", required=True)
    p.add_argument("--deadline-minutes", type=int, default=60)
    p.set_defaults(func=cmd_rotate)

    p = sub.add_parser("status", help="pokaż rejestr")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_status)
    return ap


def main(argv: list[str]) -> int:
    args = build_parser().parse_args(argv[1:])
    try:
        return int(args.func(args))
    except TimeoutError as exc:
        eprint(str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
