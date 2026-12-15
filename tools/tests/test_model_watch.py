"""Testy watchdogu modelu (E4): trzy tryby, cztery kindy, target_session, uczciwość."""
from __future__ import annotations

import importlib.util
import inspect
import re
import subprocess
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "model-watch.py"
TEST_FILE = Path(__file__).resolve()
HANDOFF = ROOT / "work" / "handoffs" / "0003-e4-model-watchdog.md"

_spec = importlib.util.spec_from_file_location("model_watch", TOOL)
mw = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(mw)

NOW = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc)
RECENT = "2026-12-06T11:59:50Z"
OLD = "2026-12-06T11:55:00Z"
CFG = {
    "stall_timeout_seconds": 120, "on_hang": "ask", "on_exhausted": "ask",
    "on_exhausted_mid_task": "ask", "fallback_order": [], "compaction_model": "<provider>/<model>",
    "enabled": False, "manual_override": True, "watchdog_enabled": False,
    "poll_seconds": 60, "detect_parent_waiting_on_hung_subagent": True,
}

# Wzorce składamy z części, żeby skaner sekretów hooka nie zgłosił fałszywego pozytywu.
FORBIDDEN = (
    "C:" + "\\Users",
    "s" + "k-",
    "ghp" + "_",
    "AKI" + "A",
    "api_key" + " =",
    "password" + " =",
    "token" + " =",
    "Authorization" + ":",
)


def records() -> list[dict]:
    return [
        {"session_id": "P", "role": "main", "state": "waiting_on_child", "last_activity": RECENT, "parent_id": None},
        {"session_id": "C", "role": "worker-deep", "state": "running", "last_activity": OLD, "parent_id": "P"},
        {"session_id": "I", "role": "worker", "state": "running", "last_activity": RECENT, "parent_id": None},
        {"session_id": "H", "role": "worker-fast", "state": "running", "last_activity": OLD, "parent_id": "I"},
        {"session_id": "D", "role": "worker-fast", "state": "running", "last_activity": RECENT, "parent_id": "P"},
        {"session_id": "E", "role": "worker-fast", "state": "exhausted", "last_activity": RECENT, "parent_id": "P"},
        {"session_id": "J", "role": "worker-fast", "state": "exhausted", "last_activity": RECENT, "parent_id": "I"},
        {"session_id": "F", "role": "main", "state": "running", "last_activity": RECENT, "parent_id": None,
         "event": "session.usage.updated", "detail": {"limit": "quota exhausted", "used": 999}},
        {"session_id": "G", "role": "worker-fast", "state": "done", "last_activity": OLD, "parent_id": "P"},
    ]


def read_utf8_no_bom(path: Path) -> str:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise AssertionError(f"{path.name}: plik ma BOM")
    return raw.decode("utf-8")


class ModelWatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tool_text = read_utf8_no_bom(TOOL)
        cls.test_text = read_utf8_no_bom(TEST_FILE)

    def test_files_are_utf8_without_bom(self) -> None:
        for path in (TOOL, TEST_FILE):
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"{path.name}: BOM")
            raw.decode("utf-8")

    def test_no_secrets_in_code_or_tests(self) -> None:
        for text in (self.tool_text, self.test_text):
            for needle in FORBIDDEN:
                self.assertNotIn(needle, text, f"zakazany fragment: {needle}")

    def test_three_usage_modes_described(self) -> None:
        report = mw.build_report([], {}, CFG, False, False, now=NOW)
        self.assertEqual(report["usage_modes"], ["on-demand-cli", "pre-delegation-gate", "periodic-adapter"])
        self.assertEqual(len(report["modes"]), 3)
        for mode in report["modes"]:
            self.assertTrue(mode["id"] and mode["name"] and mode["description"] and mode["entrypoint"])
            self.assertEqual(mode["applied"], [], mode["id"])

    def test_four_kinds_detected(self) -> None:
        res = mw.analyze(records(), CFG, now=NOW)
        kinds = {f["kind"] for f in res["findings"]}
        for kind in ("exhausted", "exhausted_mid_task", "hung_child", "parent_waiting_on_hung_subagent"):
            self.assertIn(kind, kinds, kind)

    def test_target_session_and_applied_for_two_kinds(self) -> None:
        report = mw.build_report(records(), {}, CFG, False, False, now=NOW)
        by_sid = {f["session_id"]: f for f in report["analysis"]["findings"]}
        self.assertEqual(by_sid["C"]["kind"], "parent_waiting_on_hung_subagent")
        self.assertEqual(by_sid["C"]["target_session"], "P")
        self.assertEqual(by_sid["E"]["kind"], "exhausted_mid_task")
        self.assertEqual(by_sid["E"]["target_session"], "P")
        self.assertEqual(by_sid["H"]["target_session"], "main")
        self.assertEqual(by_sid["J"]["target_session"], "main")
        self.assertEqual(report["applied"], [])
        self.assertEqual(report["target_session_rule"], mw.TARGET_SESSION_RULE)

    def test_stall_timeout_is_global_and_legacy_profile_keys_ignored(self) -> None:
        recs = [{"session_id": "S", "role": "worker", "state": "running",
                 "model": "a/b", "last_activity": OLD, "parent_id": None}]
        profiles = {
            "defaults": {"soft_percent": 50, "hard_percent": 70},
            "per_model": {"a/b": {"behavior": "thrives_long", "stall_timeout_seconds": 600}},
        }
        res = mw.analyze(recs, CFG, now=NOW, profiles=profiles)
        self.assertEqual(res["findings"][0]["kind"], "hung_child")
        self.assertEqual(res["findings"][0]["stall_timeout_seconds"], CFG["stall_timeout_seconds"])

    def test_report_only_guardrails_forced(self) -> None:
        report = mw.build_report([], {"guardrails": {"never_push": False}}, CFG, False, False, now=NOW)
        self.assertEqual(report["applied"], [])
        for key in ("report_only", "never_kill_session", "never_restart_session", "never_write_model", "never_push"):
            self.assertTrue(report["guardrails"][key], key)

    def test_pre_delegation_gate_is_read_only_before_delegation(self) -> None:
        gate = mw.pre_delegation_gate(activity=records(), policy={}, cfg=CFG, now=NOW)
        by_sid = {f["session_id"]: f for f in gate["analysis"]["findings"]}
        self.assertEqual(gate["invocation"]["mode"], "pre-delegation")
        self.assertTrue(gate["invocation"]["called_before_delegation"])
        self.assertEqual(gate["applied"], [])
        self.assertEqual(by_sid["C"]["target_session"], "P")
        src = inspect.getsource(mw.pre_delegation_gate)
        self.assertIn("przed zleceniem workera", src)
        self.assertNotIn("work/delegate-work/SKILL.md", src.replace(".opencode/skills/", ""))

    def test_periodic_adapter_disabled_by_default(self) -> None:
        policy = mw.load_policy()
        wd = policy.get("watchdog") if isinstance(policy.get("watchdog"), dict) else {}
        self.assertFalse(bool(wd.get("enabled", False)))
        adapter = mw.periodic_adapter(policy=policy, cfg=CFG)
        self.assertFalse(adapter["enabled"])
        self.assertFalse(adapter["policy_enabled"])
        self.assertFalse(adapter["runs_scheduler"])
        self.assertFalse(adapter["starts_loop"])
        self.assertFalse(adapter["waits_or_sleeps"])
        self.assertEqual(adapter["applied"], [])
        self.assertIn("tools/model-watch.py", adapter["command"])
        # Nawet przy włączonym watchdogu w polityce brak osobnej zgody = wyłączone.
        enabled_policy = {"watchdog": {"enabled": True}}
        self.assertFalse(mw.periodic_adapter(policy=enabled_policy, cfg=CFG)["enabled"])

    def test_periodic_mode_starts_no_scheduler_or_wait(self) -> None:
        src = inspect.getsource(mw.periodic_adapter)
        all_src = self.tool_text
        for bad in ("time.sleep(", "while True", "schedule.every", "asyncio.run", "threading.Timer"):
            self.assertNotIn(bad, src, bad)
            self.assertNotIn(bad, all_src, bad)

    def test_honest_unknown_on_placeholder_and_no_verified_cli(self) -> None:
        placeholder = mw.check_availability("<provider>/<model>", use_cli=False)
        self.assertIsNone(placeholder["available"])
        self.assertIsNone(placeholder["quota"])
        self.assertFalse(placeholder["checked"])
        self.assertIn("unknown", placeholder["note"])
        unverified = mw.check_availability("opencode/hy4-flash-free", cli_status={"cli_ok": False, "cli_path": None})
        self.assertIsNone(unverified["available"])
        self.assertIsNone(unverified["quota"])
        self.assertFalse(unverified["checked"])
        self.assertEqual(unverified["source"], "whitelist-disabled")
        self.assertIn("unknown", unverified["note"])

    def test_check_cli_never_claims_verified_session_surface(self) -> None:
        with mock.patch.object(mw, "find_cli", return_value=None):
            cli = mw.check_cli()
        self.assertFalse(cli["cli_found"])
        self.assertFalse(cli["cli_ok"])
        self.assertIn("unknown", cli["note"])
        self.assertIn("session.*", cli["note"])

    def test_cli_flags_present(self) -> None:
        for flag in ("--activity", "--check-cli", "--check-availability", "--self-test", "--demo",
                     "--pre-delegation", "--gate", "--periodic"):
            self.assertIn('"' + flag + '"', self.tool_text, flag)

    def test_self_test_source_covers_four_kinds(self) -> None:
        src = inspect.getsource(mw.self_test)
        for kind in ("exhausted", "exhausted_mid_task", "hung_child", "parent_waiting_on_hung_subagent"):
            self.assertIn(kind, src, kind)

    def test_handoff_declares_model_and_config_change(self) -> None:
        if not HANDOFF.exists():
            self.skipTest("brak historycznego handoffu 0003 (świeży projekt)")
        text = read_utf8_no_bom(HANDOFF)
        self.assertIn("model_used: opencode/hy4-flash-free", text)
        self.assertIn("Config-Change: user (T-20261206-003)", text)
        sha = re.search(r"^sha:\s*([0-9a-f]+)\s*$", text, flags=re.MULTILINE)
        self.assertIsNotNone(sha, "handoff: brak sha commitu kodu")
        shown = subprocess.run(
            ["git", "show", "--pretty=format:", "--name-only", sha.group(1)],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        self.assertEqual(shown.returncode, 0, shown.stderr)
        paths = [ln.strip() for ln in shown.stdout.splitlines() if ln.strip()]
        self.assertTrue(paths, "commit kodu nie zmienia plików")
        for path in paths:
            self.assertTrue(path == "tools/model-watch.py" or path.startswith("tools/tests/"), path)


if __name__ == "__main__":
    unittest.main()
