#!/usr/bin/env python3
"""install-hooks: instaluje hooki git jako core.hooksPath."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import common as c  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) > 1 and argv[1] in ("--help", "-h"):
        print("Użycie: tools/install-hooks\nInstaluje core.hooksPath do tools/hooks/", file=sys.stderr)
        return 0

    hooks_dir = c.ROOT / "tools" / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)

    # Upewnij się, że każdy hook ma prawa wykonywalne (hooki nie mają rozszerzenia .sh)
    hooks = sorted(hooks_dir.iterdir()) if hooks_dir.exists() else []
    for hook in hooks:
        if not hook.is_file() or hook.name.endswith(".gitkeep"):
            continue
        try:
            hook.chmod(0o755)
        except OSError:
            pass

    # Zastosuj hooksPath
    result = subprocess.run(
        ["git", "config", "core.hooksPath", str(hooks_dir)],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if result.returncode != 0:
        print(f"błąd: nie można ustawić core.hooksPath: {result.stderr}", file=sys.stderr)
        return 1

    print(f"Zaainstalowano hooki git w: {hooks_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
