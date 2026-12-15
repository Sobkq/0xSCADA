#!/usr/bin/env python3
"""library: user-owned biblioteka wiedzy - import bez zmiany treści, INDEX, check.

Porządek żyje w INDEX (grupy, tytuły, tagi); pliki nie są przenoszone ani zmieniane.
"""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path
from typing import NoReturn

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402

LIB = c.ROOT / "library"
INDEX = LIB / "INDEX.md"
META = LIB / "meta.yaml"
TEXT_EXT = {".md", ".txt"}
SKIP_NAMES = {"README.md", "INDEX.md"}
USAGE = (
    "Użycie: tools/library <import|index|check|list>\n"
    "  import <plik|katalog> [--group G] [--tag T ...] [--force]\n"
    "  index                    # regeneruje library/INDEX.md\n"
    "  check                    # spójność INDEX/meta/duplikaty\n"
    "  list [--tag T ...]"
)


def fail(msg: str) -> NoReturn:
    print(f"library: {msg}", file=sys.stderr)
    raise SystemExit(1)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def first_heading(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    for line in text.splitlines():
        match = re.match(r"^#{1,6}\s+(.+?)\s*$", line)
        if match:
            return match.group(1)
    return ""


# ------------------------------------------------------------------ meta.yaml
def load_meta() -> dict[str, dict]:
    """Prosty subset YAML: "ścieżka": {tags, status, description}."""
    out: dict[str, dict] = {}
    if not META.exists():
        return out
    current: dict | None = None
    for line in META.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = re.match(r'^"(?P<path>[^"]+)":\s*$', line)
        if match:
            current = out.setdefault(match.group("path"), {})
            continue
        if current is None:
            continue
        match = re.match(r"^\s+(?P<key>tags|status|description):\s*(?P<value>.+?)\s*$", line)
        if not match:
            continue
        key, value = match.group("key"), match.group("value")
        if key == "tags":
            current["tags"] = [
                item.strip().strip("\"'") for item in value.strip("[]").split(",") if item.strip()
            ]
        else:
            current[key] = value.strip('"')
    return out


def write_meta(meta: dict[str, dict]) -> None:
    lines = [
        "# meta.yaml - user-owned: tagi/status/opis per ścieżka. Status verified ustawia user.",
        "",
    ]
    for rel in sorted(meta):
        entry = meta[rel]
        lines.append(f'"{rel}":')
        if entry.get("tags"):
            lines.append(f"  tags: [{', '.join(entry['tags'])}]")
        if entry.get("status"):
            lines.append(f"  status: {entry['status']}")
        if entry.get("description"):
            lines.append(f'  description: "{entry["description"]}"')
    META.parent.mkdir(parents=True, exist_ok=True)
    META.write_text("\n".join(lines) + "\n", encoding="utf-8")


def set_meta(rel: str, tags: list[str]) -> None:
    meta = load_meta()
    entry = meta.setdefault(rel, {})
    if tags:
        entry["tags"] = sorted(set(entry.get("tags", [])) | set(tags))
    write_meta(meta)


# ------------------------------------------------------------------- entries
def entries() -> list[dict]:
    meta = load_meta()
    items: list[dict] = []
    if not LIB.exists():
        return items
    for path in sorted(LIB.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in TEXT_EXT:
            continue
        rel = path.relative_to(LIB).as_posix()
        if path.name in SKIP_NAMES:
            continue
        if rel.startswith("_drafts/"):
            group, status = "_drafts", "draft"
        else:
            parts = rel.split("/")
            group, status = (parts[0] if len(parts) > 1 else "(root)"), "verified"
        info = meta.get(rel, {})
        items.append({
            "path": rel,
            "group": group,
            "title": first_heading(path) or path.stem,
            "tags": info.get("tags", []),
            "status": info.get("status", status),
            "description": info.get("description", ""),
        })
    return items


def render_index(items: list[dict]) -> str:
    groups: dict[str, list[dict]] = {}
    for entry in items:
        groups.setdefault(entry["group"], []).append(entry)
    lines = [
        "# Library index",
        "",
        "Mapa biblioteki dla agentów. Plik GENEROWANY przez `tools/library.py index` - nie edytuj ręcznie.",
        "",
        f"Wpisy: {len(items)}",
        "",
    ]
    for group in sorted(groups):
        lines += [f"## {group}", "", "| Ścieżka | Tytuł | Tagi | Status | Opis |", "|---|---|---|---|---|"]
        for entry in sorted(groups[group], key=lambda item: item["path"]):
            tags = ", ".join(entry["tags"])
            desc = entry["description"].replace("|", "\\|")
            lines.append(
                f"| `{entry['path']}` | {entry['title']} | {tags} | {entry['status']} | {desc} |"
            )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


# ------------------------------------------------------------------ commands
def cmd_index() -> int:
    items = entries()
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    INDEX.write_text(render_index(items), encoding="utf-8")
    print(f"library: INDEX odświeżony ({len(items)} wpisów)")
    return 0


def cmd_import(source: str, group: str, tags: list[str], force: bool) -> int:
    src = Path(source)
    if not src.exists():
        fail(f"nie ma {source}")
    files = [src] if src.is_file() else [p for p in sorted(src.rglob("*")) if p.is_file()]
    known = {
        sha256(path)
        for path in LIB.rglob("*")
        if path.is_file() and path.suffix.lower() in TEXT_EXT and path.name not in SKIP_NAMES
    }
    imported = skipped = 0
    for path in files:
        if path.suffix.lower() not in TEXT_EXT:
            print(f"library: pomijam {path.name} (nie md/txt)")
            continue
        digest = sha256(path)
        if digest in known:
            print(f"library: duplikat pominięty: {path.name}")
            skipped += 1
            continue
        rel = path.name if src.is_file() else path.relative_to(src).as_posix()
        target = LIB / group / rel
        if target.exists() and not force:
            print(f"library: istnieje {target.relative_to(LIB)} - pomijam (użyj --force)")
            skipped += 1
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes())
        known.add(digest)
        imported += 1
        if tags:
            set_meta(target.relative_to(LIB).as_posix(), tags)
    cmd_index()
    print(f"library: zaimportowano {imported}, pominięto {skipped}")
    return 0


def cmd_check() -> int:
    problems: list[str] = []
    items = entries()
    actual = {entry["path"] for entry in items}
    if not INDEX.exists():
        problems.append("brak library/INDEX.md (uruchom index)")
    else:
        text = INDEX.read_text(encoding="utf-8")
        listed = set(re.findall(r"^\| `([^`]+)` \|", text, re.MULTILINE))
        problems += [f"wpis poza INDEX: {p}" for p in sorted(actual - listed)]
        problems += [f"INDEX wskazuje nieistniejący plik: {p}" for p in sorted(listed - actual)]
    problems += [f"meta dla nieistniejącego pliku: {p}" for p in sorted(set(load_meta()) - actual)]
    seen: dict[str, str] = {}
    for entry in items:
        digest = sha256(LIB / entry["path"])
        if digest in seen:
            problems.append(f"duplikat treści: {entry['path']} == {seen[digest]}")
        else:
            seen[digest] = entry["path"]
    if problems:
        for problem in problems:
            print(f"library: {problem}", file=sys.stderr)
        return 1
    print(f"library: OK ({len(items)} wpisów)")
    return 0


def cmd_list(tags: list[str]) -> int:
    items = entries()
    if tags:
        items = [entry for entry in items if set(tags) & set(entry["tags"])]
    for entry in items:
        tag_text = f" [{', '.join(entry['tags'])}]" if entry["tags"] else ""
        print(f"{entry['path']}  ({entry['status']}){tag_text}  {entry['title']}")
    return 0


def main(argv: list[str]) -> int:
    args = argv[1:]
    if not args or args[0] in ("--help", "-h", "help"):
        print(USAGE)
        return 0
    cmd = args[0]
    if cmd == "index":
        return cmd_index()
    if cmd == "check":
        return cmd_check()
    if cmd == "list":
        tags: list[str] = []
        rest = args[1:]
        for i, arg in enumerate(rest):
            if arg == "--tag" and i + 1 < len(rest):
                tags.append(rest[i + 1])
            elif arg.startswith("--tag="):
                tags.append(arg.split("=", 1)[1])
        return cmd_list(tags)
    if cmd == "import":
        rest = args[1:]
        if not rest:
            fail("import wymaga ścieżki")
        source = rest[0]
        group, tags, force = "imported", [], False
        i = 1
        while i < len(rest):
            arg = rest[i]
            if arg == "--group" and i + 1 < len(rest):
                group = rest[i + 1]; i += 2
            elif arg.startswith("--group="):
                group = arg.split("=", 1)[1]; i += 1
            elif arg == "--tag" and i + 1 < len(rest):
                tags.append(rest[i + 1]); i += 2
            elif arg.startswith("--tag="):
                tags.append(arg.split("=", 1)[1]); i += 1
            elif arg == "--force":
                force = True; i += 1
            else:
                fail(f"nieznany argument '{arg}'")
        return cmd_import(source, group, tags, force)
    fail(f"nieznana komenda '{cmd}'")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
