"""Wspólna biblioteka narzędzi: frontmatter, YAML, git, plan_hash, globy."""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:  # pragma: no cover - zależność środowiska
    print("brak PyYAML. Zainstaluj: py -3 -m pip install --user pyyaml", file=sys.stderr)
    raise SystemExit(1)

ROOT = Path(os.environ.get("STOCK_REPO_ROOT") or Path(__file__).resolve().parents[2]).resolve()

TASK_STATUSES = (
    "draft",
    "ready",
    "in_progress",
    "blocked",
    "review",
    "done",
    "incomplete",
    "cancelled",
)
ACTIVE_STATUSES = ("ready", "in_progress", "review", "blocked")
APPROVAL_RE = re.compile(r"^T-\d{8}-\d{3}$")
CLAUSE_RE = re.compile(r"\*\*(I-\d{3})\*\*")
STAGE_RE = re.compile(r"\*\*(E\d+)\*\*")
TRANSCRIPT_RE = re.compile(r"^## (T-\d{8}-\d{3})\b", re.MULTILINE)
BACKTICK_RE = re.compile(r"`[^`]+`")
NONE_VALUES = {"", "brak", "-", "—", "<sha>", "sha256:<hash>"}


def rel(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def line_count(text: str) -> int:
    return len(text.rstrip("\n").splitlines())


def parse_frontmatter(path: Path) -> tuple[dict[str, Any], str]:
    text = read_text(path)
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    data = yaml.safe_load(parts[1]) or {}
    if not isinstance(data, dict):
        raise ValueError("frontmatter nie jest mapą YAML")
    return data, parts[2]


def sections(body: str) -> dict[str, str]:
    """Sekcje `## Nazwa` -> treść (bez nagłówka)."""
    result: dict[str, list[str]] = {}
    current: str | None = None
    for line in body.splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            result[current] = []
        elif current is not None:
            result[current].append(line)
    return {k: "\n".join(v).strip() for k, v in result.items()}


def normalize(text: str) -> str:
    return " ".join(text.split())


def git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )


def git_ok(*args: str) -> bool:
    try:
        return git(*args).returncode == 0
    except OSError:
        return False


def sha_exists(sha: str) -> bool:
    if not sha or str(sha).lower() in NONE_VALUES:
        return False
    return git_ok("cat-file", "-e", f"{sha}^{{commit}}")


def is_ancestor(sha: str, ref: str = "HEAD") -> bool:
    return sha_exists(sha) and git_ok("merge-base", "--is-ancestor", sha, ref)


def load_yaml(path: Path) -> Any:
    return yaml.safe_load(read_text(path)) or {}


def task_files() -> list[Path]:
    return sorted((ROOT / "work" / "tasks").glob("[0-9][0-9][0-9][0-9]-*.md"))


def find_task(task_id: str) -> Path | None:
    task_id = str(task_id).strip()
    if not re.fullmatch(r"\d{4}", task_id):
        return None
    matches = sorted((ROOT / "work" / "tasks").glob(f"{task_id}-*.md"))
    return matches[0] if matches else None


def tasks_by_id() -> dict[str, tuple[Path, dict[str, Any]]]:
    out: dict[str, tuple[Path, dict[str, Any]]] = {}
    for path in task_files():
        try:
            fm, _ = parse_frontmatter(path)
        except Exception:
            continue
        out[path.stem.split("-", 1)[0]] = (path, fm)
    return out


def intent_clauses() -> dict[str, str]:
    path = ROOT / "ops" / "INTENT.md"
    if not path.exists():
        return {}
    text = read_text(path)
    clauses: dict[str, str] = {}
    for line in text.splitlines():
        for match in CLAUSE_RE.finditer(line):
            clauses.setdefault(match.group(1), line.strip())
    return clauses


def plan_stages() -> dict[str, str]:
    path = ROOT / "ops" / "PLAN.md"
    if not path.exists():
        return {}
    stages: dict[str, str] = {}
    for line in read_text(path).splitlines():
        match = STAGE_RE.search(line)
        if match and line.lstrip().startswith("-"):
            stages.setdefault(match.group(1), line.strip())
    return stages


def roadmap_milestones() -> dict[str, dict[str, Any]]:
    path = ROOT / "ops" / "ROADMAP.yaml"
    if not path.exists():
        return {}
    data = load_yaml(path)
    items = data.get("milestones") if isinstance(data, dict) else None
    result: dict[str, dict[str, Any]] = {}
    for item in items or []:
        if isinstance(item, dict) and item.get("id"):
            result[str(item["id"])] = item
    return result


def transcript_refs() -> set[str]:
    refs: set[str] = set()
    directory = ROOT / "work" / "transcript"
    if not directory.exists():
        return refs
    for path in sorted(directory.glob("*.md")):
        refs.update(TRANSCRIPT_RE.findall(read_text(path)))
    return refs


def transcript_last() -> str | None:
    """ID ostatniej wypowiedzi usera w porządku plików i dokumentów."""
    directory = ROOT / "work" / "transcript"
    if not directory.exists():
        return None
    last: str | None = None
    for path in sorted(directory.glob("*.md")):
        found = TRANSCRIPT_RE.findall(read_text(path))
        if found:
            last = found[-1]
    return last


def find_handoff(task_id: str) -> Path | None:
    matches = sorted((ROOT / "work" / "handoffs").glob(f"{task_id}-*.md"))
    return matches[0] if matches else None


def set_frontmatter_fields(path: Path, updates: dict[str, str]) -> None:
    """Podmienia wartości pól frontmattera, nie ruszając reszty pliku."""
    text = read_text(path)
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError(f"{rel(path)}: brak frontmattera")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration as exc:
        raise ValueError(f"{rel(path)}: niedomknięty frontmatter") from exc

    for key, value in updates.items():
        pattern = re.compile(rf"^{re.escape(key)}\s*:")
        for i in range(1, end):
            if pattern.match(lines[i]):
                lines[i] = f"{key}: {value}"
                break
        else:
            lines.insert(end, f"{key}: {value}")
            end += 1
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def active_tasks() -> dict[str, tuple[Path, dict[str, Any]]]:
    return {
        task_id: item
        for task_id, item in tasks_by_id().items()
        if str(item[1].get("status")) in ACTIVE_STATUSES
    }


def body_text(fm_body: str, name: str) -> str:
    return sections(fm_body).get(name, "")


def criteria_lines(body: str) -> list[str]:
    text = body_text(body, "Kryteria akceptacji")
    return [line.strip() for line in text.splitlines() if line.strip().startswith(("- [", "* ["))]


def task_plan_hash(path: Path) -> str:
    fm, body = parse_frontmatter(path)
    secs = sections(body)
    goal = normalize(secs.get("Cel", ""))
    criteria = sorted(normalize(re.sub(r"^[*-] \[[ xX]\]\s*", "", line)) for line in criteria_lines(body))
    payload = {
        "goal": goal,
        "criteria": criteria,
        "scope": sorted(str(x) for x in (fm.get("scope") or [])),
        "out_of_scope": sorted(str(x) for x in (fm.get("out_of_scope") or [])),
        "depends_on": sorted(str(x) for x in (fm.get("depends_on") or [])),
        "milestone": str(fm.get("milestone") or ""),
        "intent_refs": sorted(str(x) for x in (fm.get("intent_refs") or [])),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _glob_base(pattern: str) -> str:
    text = pattern.replace("\\", "/")
    for marker in ("/**", "/*"):
        if text.endswith(marker):
            return text[: -len(marker)].rstrip("/")
    return text


def scopes_overlap(a: list[str] | str, b: list[str] | str) -> bool:
    left = [a] if isinstance(a, str) else list(a)
    right = [b] if isinstance(b, str) else list(b)
    for x in left:
        bx = _glob_base(str(x))
        for y in right:
            by = _glob_base(str(y))
            if bx == by or bx.startswith(by + "/") or by.startswith(bx + "/"):
                return True
    return False


def glob_match(path: str, patterns: list[str] | str) -> bool:
    plist = [patterns] if isinstance(patterns, str) else list(patterns)
    text = path.replace("\\", "/")
    for pattern in plist:
        pattern = pattern.replace("\\", "/")
        if fnmatch.fnmatchcase(text, pattern):
            return True
        if pattern.endswith("/**") and (
            text == pattern[:-3] or text.startswith(pattern[:-3].rstrip("/") + "/")
        ):
            return True
    return False


def print_error(tool: str, message: str) -> None:
    print(f"{tool}: {message}", file=sys.stderr)
