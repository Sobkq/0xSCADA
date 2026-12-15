#!/usr/bin/env python3
"""approve: ustawia pola zatwierdzenia zadania i liczy plan_hash.

Jedyny pisarz pól approved_by, approved_at, plan_hash i status zadania.
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402
from lint import Report, _task_errors  # noqa: E402
from event import append_event  # noqa: E402

TOOL = "approve"


def fail(msg: str) -> int:
    print(f"{TOOL}: {msg}", file=sys.stderr)
    return 1


def usage() -> int:
    print(
        "Użycie: tools/approve (--task NNNN | --stream NNNN) --ref T-YYYYMMDD-NNN",
        file=sys.stderr,
    )
    return 1


def parse(argv: list[str]) -> tuple[str, str, str] | None:
    task = stream = ref = ""
    args = list(argv)
    while args:
        arg = args.pop(0)
        if arg in ("--task", "--stream", "--ref"):
            if not args:
                return None
            value = args.pop(0)
            if arg == "--task":
                task = value
            elif arg == "--stream":
                stream = value
            else:
                ref = value
        elif arg.startswith("--task="):
            task = arg.split("=", 1)[1]
        elif arg.startswith("--stream="):
            stream = arg.split("=", 1)[1]
        elif arg.startswith("--ref="):
            ref = arg.split("=", 1)[1]
        else:
            return None
    if bool(task) == bool(stream):
        return None
    if not ref:
        return None
    return task, stream, ref


def stream_tasks(stream: str) -> list[Path]:
    found: list[Path] = []
    for path in c.task_files():
        try:
            fm, _ = c.parse_frontmatter(path)
        except Exception:
            continue
        if str(fm.get("stream")).zfill(4) == stream.zfill(4):
            found.append(path)
    return found


def validate(paths: list[Path]) -> list[str]:
    """Statyczna walidacja zadań przed zapisem pól zatwierdzenia."""
    report = Report("task")
    for path in paths:
        _task_errors(path, report, ready=False)
    return report.errors


def approve(paths: list[Path], ref: str) -> int:
    if ref not in c.transcript_refs():
        return fail(f"ref {ref} nie istnieje w work/transcript/ (najpierw zgoda usera)")

    problems = validate(paths)
    if problems:
        for msg in problems:
            c.print_error(TOOL, msg)
        return fail("zadanie nie przechodzi lint task — popraw plan przed approve")

    originals = {path: c.read_text(path) for path in paths}
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for path in paths:
        hash_value = c.task_plan_hash(path)
        c.set_frontmatter_fields(
            path,
            {
                "approved_by": ref,
                "approved_at": stamp,
                "plan_hash": hash_value,
                "status": "ready",
            },
        )

    failed = False
    for path in paths:
        report = Report("task")
        _task_errors(path, report, ready=True)
        if report.errors:
            failed = True
            for msg in report.errors:
                c.print_error(TOOL, msg)
    if failed:
        for path, text in originals.items():
            path.write_text(text, encoding="utf-8")
        return fail("po zapisie pola nie przechodzą lint task --ready — cofnięto zmiany")

    # Event approval jest częścią transakcji: przy błędzie cofamy zapis pól zadania.
    try:
        hashes = {
            path.stem.split("-", 1)[0]: str(c.parse_frontmatter(path)[0].get("plan_hash") or "")
            for path in paths
        }
        append_event(
            "approval",
            "user",
            refs={"tasks": ",".join(hashes), "transcript": ref},
            data={"plan_hashes": hashes, "status": "ready"},
            evidence=[c.rel(path) for path in paths],
        )
    except Exception as exc:
        for path, text in originals.items():
            path.write_text(text, encoding="utf-8")
        return fail(f"nie zapisano eventu approval, cofnieto zgode: {exc}")

    for path in paths:
        print(f"{TOOL}: {path.stem} -> ready ({c.task_plan_hash(path)})")
    return 0


def main(argv: list[str]) -> int:
    parsed = parse(argv[1:])
    if parsed is None:
        return usage()
    task, stream, ref = parsed
    if not c.APPROVAL_RE.match(ref):
        return fail(f"ref '{ref}' nie wygląda na T-YYYYMMDD-NNN")

    if task:
        path = c.find_task(task)
        if path is None:
            return fail(f"nie ma zadania {task} w work/tasks/")
        paths = [path]
    else:
        if not stream.isdigit() or len(stream) != 4:
            return fail(f"stream '{stream}' musi być 4-cyfrowy")
        paths = stream_tasks(stream)
        if not paths:
            return fail(f"brak zadań w strumieniu {stream}")

    return approve(paths, ref)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
