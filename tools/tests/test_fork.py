"""Testy tools/fork.py na stubie CLI (zero realnych modeli)."""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path

from helpers import Fixture, base_repo


class ForkTest(unittest.TestCase):
    def setUp(self) -> None:
        self.fx: Fixture = base_repo()
        stub = self.fx.root / "stub_cli.py"
        stub.write_text(
            "import json, sys\n"
            "print(json.dumps({'sessionID': 'ses_child_0001'}))\n",
            encoding="utf-8",
        )
        self.old_cli = os.environ.get("OPENCODE_CLI")
        os.environ["OPENCODE_CLI"] = f"{sys.executable} {stub}"

    def tearDown(self) -> None:
        if self.old_cli is None:
            os.environ.pop("OPENCODE_CLI", None)
        else:
            os.environ["OPENCODE_CLI"] = self.old_cli
        self.fx.close()

    def run_fork(self, *args: str):
        return self.fx.run_tool("fork.py", *args)

    def ok(self, *args: str) -> tuple[int, str, str]:
        code, out, err = self.run_fork(*args)
        self.assertEqual(code, 0, err or out)
        return code, out, err

    def init(self) -> None:
        self.ok("init", "--session", "ses_main")

    def request(self, agent: str = "worker", scope: str = "src/**", parent: str = "F-0000") -> str:
        _, out, _ = self.ok("request", "--parent", parent, "--agent", agent,
                            "--purpose", "test", "--scope", scope)
        return out.strip().splitlines()[-1]

    def spawn(self, fork_id: str) -> None:
        self.ok("spawn", fork_id, "--brief", "pracuj")

    def path(self) -> Path:
        return self.fx.root / "work" / "state" / "forks.json"

    def registry(self) -> dict:
        return json.loads(self.path().read_text(encoding="utf-8"))

    def test_init_and_status(self) -> None:
        self.init()
        code, out, err = self.ok("status")
        self.assertIn("F-0000", out)

    def test_request_spawn_finish_join(self) -> None:
        self.init()
        fork_id = self.request()
        self.spawn(fork_id)
        self.fx.write("work/results/result.md", "gotowe")
        self.ok("finish", fork_id, "--result", "work/results/result.md")
        code, _, _ = self.run_fork("check", "--parent", "F-0000")
        self.assertEqual(code, 1)
        self.ok("join", fork_id)
        self.ok("check", "--parent", "F-0000")
        self.assertEqual(self.registry()["forks"][fork_id]["state"], "joined")

    def test_warm_base_required(self) -> None:
        self.init()
        fork_id = self.ok("request", "--parent", "F-0000", "--agent", "worker",
                          "--purpose", "x", "--scope", "src/**", "--mode", "warm")[1].strip()
        code, _, err = self.run_fork("spawn", fork_id, "--brief", "x")
        self.assertEqual(code, 1)
        self.assertIn("ciepłej bazy", err)

    def test_warm_fingerprint_stale(self) -> None:
        self.init()
        self.fx.write("AGENTS.md", "v1")
        self.ok("warm", "--agent", "worker", "--session", "ses_warm")
        fork_id = self.ok("request", "--parent", "F-0000", "--agent", "worker",
                          "--purpose", "x", "--scope", "src/**", "--mode", "warm")[1].strip()
        self.fx.write("AGENTS.md", "v2")
        code, _, err = self.run_fork("spawn", fork_id, "--brief", "x")
        self.assertEqual(code, 1)
        self.assertIn("stale", err)

    def test_fanout_limit(self) -> None:
        self.init()
        for n in range(3):
            self.request(scope=f"src/{n}/**")
        code, _, err = self.run_fork("request", "--parent", "F-0000", "--agent", "worker",
                                "--purpose", "x", "--scope", "src/other/**")
        self.assertEqual(code, 1)
        self.assertIn("fanout", err)

    def test_sibling_scope_overlap(self) -> None:
        self.init()
        self.request(scope="src/**")
        code, _, err = self.run_fork("request", "--parent", "F-0000", "--agent", "worker",
                                "--purpose", "x", "--scope", "src/a/**")
        self.assertEqual(code, 1)
        self.assertIn("scope", err)

    def test_depth_limit(self) -> None:
        self.init()
        data = self.registry()
        data["forks"]["F-0001"] = {"agent": "worker", "parent": "F-0000", "state": "running", "scope": ["a/**"]}
        data["forks"]["F-0002"] = {"agent": "critic", "parent": "F-0001", "state": "running", "scope": ["b/**"]}
        data["forks"]["F-0003"] = {"agent": "critic", "parent": "F-0002", "state": "running", "scope": ["c/**"]}
        data["next"] = 4
        self.path().write_text(json.dumps(data), encoding="utf-8")
        code, _, err = self.run_fork("request", "--parent", "F-0003", "--agent", "critic",
                                "--purpose", "x", "--scope", "d/**")
        self.assertEqual(code, 1)
        self.assertIn("depth", err)

    def test_rotate_requires_handoff(self) -> None:
        self.init()
        self.ok("warm", "--agent", "main", "--session", "ses_main")
        code, _, err = self.run_fork("rotate", "F-0000", "--handoff", "work/handoffs/nie-ma.md")
        self.assertEqual(code, 1)
        self.assertIn("handoff", err)

    def test_rotate_transfers_children(self) -> None:
        self.init()
        self.ok("warm", "--agent", "main", "--session", "ses_main")
        child = self.request()
        self.spawn(child)
        self.fx.write("work/handoffs/session-0001.md", "handoff")
        _, out, err = self.ok("rotate", "F-0000", "--handoff", "work/handoffs/session-0001.md")
        self.assertIn("successor", out)
        successor = out.split(":")[0]
        data = self.registry()
        self.assertEqual(data["forks"]["F-0000"]["state"], "superseded")
        self.assertEqual(data["forks"][child]["parent"], successor)

    def test_finish_refuses_with_open_child(self) -> None:
        self.init()
        fork_id = self.request()
        self.spawn(fork_id)
        data = self.registry()
        data["forks"]["F-0002"] = {"agent": "critic", "parent": fork_id, "state": "running", "scope": ["x/**"]}
        data["next"] = 3
        self.path().write_text(json.dumps(data), encoding="utf-8")
        self.fx.write("work/results/result.md", "gotowe")
        code, _, err = self.run_fork("finish", fork_id, "--result", "work/results/result.md")
        self.assertEqual(code, 1)
        self.assertIn("otwarte dzieci", err)

    def test_reap_deadline(self) -> None:
        self.init()
        fork_id = self.ok("request", "--parent", "F-0000", "--agent", "worker",
                          "--purpose", "x", "--scope", "src/**", "--deadline-minutes", "-1")[1].strip()
        self.spawn(fork_id)
        self.ok("reap")
        self.assertEqual(self.registry()["forks"][fork_id]["state"], "failed")

    def test_reap_requested_deadline(self) -> None:
        self.init()
        fork_id = self.ok("request", "--parent", "F-0000", "--agent", "worker",
                          "--purpose", "x", "--scope", "src/**", "--deadline-minutes", "-1")[1].strip()
        self.ok("reap")
        self.assertEqual(self.registry()["forks"][fork_id]["state"], "failed")

    def test_check_is_transitive(self) -> None:
        self.init()
        fork_id = self.request()
        data = self.registry()
        data["forks"][fork_id]["state"] = "joined"
        data["forks"]["F-0002"] = {"agent": "critic", "parent": fork_id, "state": "running", "scope": ["x/**"]}
        data["next"] = 3
        self.path().write_text(json.dumps(data), encoding="utf-8")
        code, _, _ = self.run_fork("check", "--parent", "F-0000")
        self.assertEqual(code, 1)

    def test_check_unknown_parent_fails(self) -> None:
        self.init()
        code, _, err = self.run_fork("check", "--parent", "F-9999")
        self.assertEqual(code, 1)
        self.assertIn("F-9999", err)

    def test_abandon_refuses_with_open_child(self) -> None:
        self.init()
        fork_id = self.request()
        self.spawn(fork_id)
        data = self.registry()
        data["forks"]["F-0002"] = {"agent": "critic", "parent": fork_id, "state": "running", "scope": ["x/**"]}
        data["next"] = 3
        self.path().write_text(json.dumps(data), encoding="utf-8")
        code, _, err = self.run_fork("abandon", fork_id, "--reason", "test")
        self.assertEqual(code, 1)
        self.assertIn("otwarte dzieci", err)

    def test_stale_lock_is_recovered(self) -> None:
        lock = self.fx.root / ".tools" / "forks.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text("999999", encoding="utf-8")
        self.ok("init", "--session", "ses_main")
        self.assertFalse(lock.exists())


if __name__ == "__main__":
    unittest.main()
