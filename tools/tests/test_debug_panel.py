"""Testy panelu debugowego rol (E3/E3.1/E3.2): offline/reczny + opcjonalne lokalne API panel.py."""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PANEL = ROOT / "tools" / "debug-panel.html"
TEST_FILE = Path(__file__).resolve()

ROLES = (
    "compaction",
    "main",
    "worker",
    "scribe",
    "reviewer",
    "critic",
)
# Wzorce skladamy z czesci: skaner sekretow w hooku pre-commit skanuje takze
# tresc testu i nie moze zglosic falszywego pozytywu na same nazwy wzorcow.
FORBIDDEN = (
    "C:" + "\\Users",
    "s" + "k-",
    "ghp" + "_",
    "AKI" + "A",
    "api_key" + " =",
    "token" + " =",
    "Authorization" + ":",
)
NETWORK_AND_STORAGE = (
    "XMLHttpRequest",
    "localStorage",
    "sessionStorage",
    "WebSocket",
    "navigator.sendBeacon",
)


def read_utf8_no_bom(path: Path) -> str:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise AssertionError(f"{path.name}: plik ma BOM")
    return raw.decode("utf-8")


class DebugPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.html = read_utf8_no_bom(PANEL)

    def test_files_are_utf8_without_bom(self) -> None:
        for path in (PANEL, TEST_FILE):
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"{path.name}: BOM")
            raw.decode("utf-8")

    def test_exact_roles_in_order(self) -> None:
        match = re.search(r"var ROLES = \[(.*?)\];", self.html)
        self.assertIsNotNone(match, "brak tablicy ROLES w panelu")
        roles = re.findall(r"'([^']+)'", match.group(1))
        self.assertEqual(roles, list(ROLES))

    def test_command_pattern(self) -> None:
        self.assertIn("tools/set-models --set", self.html)

    def test_no_secrets_or_windows_paths(self) -> None:
        for needle in FORBIDDEN:
            self.assertNotIn(needle, self.html, f"zakazany fragment: {needle}")

    def test_no_network_or_storage(self) -> None:
        for needle in NETWORK_AND_STORAGE:
            self.assertNotIn(needle, self.html, f"zakazany fragment: {needle}")
        # E3.2: fetch dozwolony tylko do lokalnego API /api/* (same-origin, token).
        self.assertIn("fetch(", self.html)
        self.assertIn("/api/status", self.html)
        self.assertIn("/api/models", self.html)
        self.assertIn("/api/watchdog", self.html)
        self.assertIn("/api/set-model", self.html)
        self.assertIn("/api/apply-fallback", self.html)
        self.assertIn("X-Panel-Token", self.html)
        # auto-connect (file:// -> localhost) uzywa http://127.0.0.1
        self.assertNotIn("https://", self.html)

    def test_single_file_offline(self) -> None:
        for needle in ("<script src", "<link ", "@import", "https://"):
            self.assertNotIn(needle, self.html, needle)
        self.assertIn('type="file"', self.html)
        self.assertIn('accept=".jsonc,.json"', self.html)
        self.assertIn("FileReader", self.html)
        self.assertIn("Generuj polecenia", self.html)

    def test_worker_pool_and_readonly_views_present(self) -> None:
        for needle in ("Pula workerów", "/api/worker-pool", "/api/cost", "/api/rotation", "/api/state"):
            self.assertIn(needle, self.html)

    def test_jsonc_parser_logic_present(self) -> None:
        for needle in ("JSON.parse", "lineComment", "blockComment", "inString"):
            self.assertIn(needle, self.html, needle)

    def test_jsonc_equivalent_regex_stripping(self) -> None:
        # Panel nie uruchamia JS w testach - odtwarzamy jego logike regexami.
        def strip_jsonc(text: str) -> str:
            text = re.sub(r"/\*.*?\*/", " ", text, flags=re.DOTALL)
            text = re.sub(r"//[^\r\n]*", " ", text)
            return re.sub(r",\s*([}\]])", r"\1", text)

        sample = (
            "{\n"
            '  "agents": {\n'
            '    "main": { "model": "opencode/hy4-flash-free", }, // wpis\n'
            '    "scribe": { "model": "x/y" } /* blok */,\n'
            "  },\n"
            "}"
        )
        data = json.loads(strip_jsonc(sample))
        self.assertEqual(data["agents"]["main"]["model"], "opencode/hy4-flash-free")
        self.assertEqual(data["agents"]["scribe"]["model"], "x/y")

    def test_watchdog_section_present(self) -> None:
        for needle in (
            "Wczytaj raport watchdoga",
            "model-watch.py",
            "--check-cli",
            "--check-availability",
            "target_session",
            "applied",
            "findings",
            "watchIn",
            "watchOut",
            "Uruchom watchdog (API)",
        ):
            self.assertIn(needle, self.html, needle)

    def test_available_models_section_present(self) -> None:
        for needle in (
            "Wczytaj modele",
            "opencode models",
            "modelsIn",
            "wybierz z listy",
            "brak listy modeli",
            "Pobierz modele (API)",
        ):
            self.assertIn(needle, self.html, needle)

    def test_fallback_section_present(self) -> None:
        for needle in (
            "Fallback",
            "Generuj fragment models-policy",
            "models-policy.yaml",
            "Fragment do recznego wklejenia",
            "fb-",
            "Zastosuj fallback (API, mutacja)",
            "Ustaw model roli (API, mutacja)",
        ):
            self.assertIn(needle, self.html, needle)

    def test_no_auto_action_claims(self) -> None:
        # Panel nie otwiera okien ani nie nawigacji sam z siebie.
        self.assertNotIn("window.open(", self.html)
        # auto-connect uzywa location.href do przekierowania na localhost
        # Mutacje API musza miec potwierdzenie.
        self.assertIn("window.confirm(", self.html)
        self.assertIn("confirm: true", self.html)


if __name__ == "__main__":
    unittest.main()
