"""Testy panelu E3.2 (stdlib http.server, allowlista, token, mutacje)."""
from __future__ import annotations

import json
import io
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib import request, error

from helpers import TOOLS, base_repo, task_text

sys.path.insert(0, str(TOOLS))


def _http_json(method, url, token=None, payload=None, timeout=5):
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["X-Panel-Token"] = token
    req = request.Request(url, data=data, headers=headers, method=method)
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            return resp.status, json.loads(body)
    except error.HTTPError as e:
        body = e.read().decode("utf-8")
        try:
            return e.code, json.loads(body)
        except Exception:
            return e.code, {"raw": body}


class PanelUnit(unittest.TestCase):
    def test_validate_role(self):
        import panel
        self.assertIsNone(panel.validate_role("main"))
        self.assertIsNotNone(panel.validate_role("hacker"))

    def test_validate_model(self):
        import panel
        self.assertIsNone(panel.validate_model("opencode-go/iceman-contributor-free"))
        self.assertIsNotNone(panel.validate_model(""))
        self.assertIsNotNone(panel.validate_model("no-slash"))
        self.assertIsNotNone(panel.validate_model("bad space"))
        self.assertIsNotNone(panel.validate_model("x/" + "a" * 300))

    def test_load_role_models(self):
        import panel
        models = panel.load_role_models()
        self.assertIn("main", models)
        self.assertIn("worker", models)

    def test_add_fallback_validates_and_writes(self):
        import tempfile
        from pathlib import Path
        import panel
        with tempfile.TemporaryDirectory() as d:
            policy = Path(d) / "models-policy.yaml"
            policy.write_text('roles:\n  main: { provider_model: "a/b", fallback: [] }\n', encoding="utf-8")
            with mock.patch.object(panel, "POLICY", policy):
                res = panel.do_add_fallback("main", "c/d")
            self.assertTrue(res["ok"], res)
            self.assertIn("c/d", policy.read_text(encoding="utf-8"))

    def test_add_fallback_rejects_bad_model(self):
        import panel
        res = panel.do_add_fallback("main", "bad model")
        self.assertFalse(res["ok"])


class PanelServer(unittest.TestCase):
    def setUp(self):
        import panel
        self.panel = panel
        self.server = panel.PanelServer(("127.0.0.1", 0), panel.PanelHandler)
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.token = self.server.panel_token
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        time.sleep(0.05)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def test_index_contains_token_and_api_flag(self):
        req = request.Request(self.base + "/")
        with request.urlopen(req, timeout=5) as resp:
            html = resp.read().decode("utf-8")
        self.assertIn("window.__PANEL_API__=true", html)
        self.assertIn("window.__PANEL_TOKEN__", html)
        self.assertNotIn("X-Panel-Token: ", html)  # nie wyciekamy w naglowkach odpowiedzi
        self.assertIn(self.token, html)

    def test_status_requires_token(self):
        status, data = _http_json("GET", self.base + "/api/status")
        self.assertEqual(status, 401)
        self.assertFalse(data["ok"])

    def test_status_ok_with_token(self):
        status, data = _http_json("GET", self.base + "/api/status", self.token)
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertIn("roles", data)
        self.assertIn("main", data["roles"])

    def test_worker_pool_get_and_confirm_required(self):
        status, data = _http_json("GET", self.base + "/api/worker-pool", self.token)
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertIn("models", data["pool"])
        self.assertIn("provider_allowlist", data["pool"])
        status, data = _http_json("POST", self.base + "/api/worker-pool", self.token,
                                  payload={"action": "add", "model": "opencode-go/x"})
        self.assertEqual(status, 400)
        self.assertFalse(data["ok"])

    def test_worker_pool_add_uses_allowlisted_command(self):
        fake = {"ok": True, "returncode": 0, "stdout": "ok", "stderr": "", "cmd": ["py", "set-models.py"]}
        with mock.patch.object(self.panel, "run_cmd", return_value=fake) as m:
            status, data = _http_json("POST", self.base + "/api/worker-pool", self.token,
                                      payload={"action": "add", "model": "opencode-go/x",
                                               "description": "opis", "confirm": True})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        args = m.call_args[0][0]
        self.assertEqual(args[2:5], ["--pool-add", "opencode-go/x", "opis"])

    def test_worker_pool_rejects_provider_outside_allowlist(self):
        status, data = _http_json("POST", self.base + "/api/worker-pool", self.token,
                                  payload={"action": "remove", "model": "other/x", "confirm": True})
        self.assertEqual(status, 400)
        self.assertFalse(data["ok"])
        self.assertIn("allowlist", data["error"])

    def test_cost_rotation_state_endpoints(self):
        status, data = _http_json("GET", self.base + "/api/cost", self.token)
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertIn("summary", data)
        status, data = _http_json(
            "GET", self.base + "/api/rotation?model=opencode-go/subq-savant-1.4-free&steps=10&context=55",
            self.token,
        )
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertIn("advice", data)
        status, data = _http_json("GET", self.base + "/api/state", self.token)
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertIn("focus", data)

    def test_ping_is_token_free(self):
        status, data = _http_json("GET", self.base + "/api/ping")
        self.assertEqual(status, 200)
        self.assertTrue(data.get("panel"))

    def test_unknown_path_404(self):
        status, data = _http_json("GET", self.base + "/api/nope", self.token)
        self.assertEqual(status, 404)
        self.assertFalse(data["ok"])

    def test_set_model_requires_confirm(self):
        status, data = _http_json("POST", self.base + "/api/set-model", self.token,
                                  payload={"role": "main", "model": "p/m"})
        self.assertEqual(status, 400)
        self.assertIn("confirm", data["error"])

    def test_set_model_rejects_bad_role(self):
        status, data = _http_json("POST", self.base + "/api/set-model", self.token,
                                  payload={"role": "evil", "model": "p/m", "confirm": True})
        self.assertEqual(status, 400)
        self.assertIn("nieznana rola", data["error"])

    def test_set_model_uses_allowlisted_command(self):
        fake = {"ok": True, "returncode": 0, "stdout": "ok", "stderr": "", "cmd": ["py", "set-models.py"]}
        with mock.patch.object(self.panel, "run_cmd", return_value=fake) as m:
            with mock.patch.object(self.panel, "load_role_models", return_value={r: "p/m" for r in self.panel.ROLES}):
                status, data = _http_json("POST", self.base + "/api/set-model", self.token,
                                          payload={"role": "main", "model": "provider/model-x", "confirm": True})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["action"], "set_model")
        args = m.call_args[0][0]
        self.assertIn("set-models.py", args[1])
        self.assertEqual(args[2:5], ["--set", "main", "provider/model-x"])

    def test_apply_fallback_uses_allowlisted_command(self):
        fake = {"ok": True, "returncode": 0, "stdout": "ok", "stderr": "", "cmd": ["py", "set-models.py"]}
        with mock.patch.object(self.panel, "run_cmd", return_value=fake) as m:
            with mock.patch.object(self.panel, "load_role_models", return_value={r: "p/m" for r in self.panel.ROLES}):
                status, data = _http_json("POST", self.base + "/api/apply-fallback", self.token,
                                          payload={"role": "worker", "model": "prov/fallback-1", "confirm": True})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["action"], "apply_fallback")
        args = m.call_args[0][0]
        self.assertEqual(args[2:5], ["--set", "worker", "prov/fallback-1"])

    def test_add_fallback_http_writes_policy(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            policy = Path(d) / "models-policy.yaml"
            policy.write_text('roles:\n  main: { provider_model: "a/b", fallback: [] }\n', encoding="utf-8")
            with mock.patch.object(self.panel, "POLICY", policy):
                status, data = _http_json("POST", self.base + "/api/add-fallback", self.token,
                                          payload={"role": "main", "model": "c/d", "confirm": True})
                self.assertEqual(status, 200, data)
                self.assertTrue(data["ok"])
                self.assertIn("c/d", policy.read_text(encoding="utf-8"))

    def test_watch_whitelist_requires_confirm(self):
        status, data = _http_json("POST", self.base + "/api/watch-whitelist", self.token,
                                  payload={"enabled": False, "models": []})
        self.assertEqual(status, 400)
        self.assertIn("confirm", data["error"])

    def test_watch_whitelist_rejects_bad_model(self):
        status, data = _http_json("POST", self.base + "/api/watch-whitelist", self.token,
                                  payload={"enabled": True, "models": ["bad model"], "confirm": True})
        self.assertEqual(status, 400)
        self.assertIn("niedozwolone", data["error"])

    def test_watch_whitelist_saves_validated(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "wl.yaml"
            with mock.patch.object(self.panel, "WHITELIST", target):
                status, data = _http_json("POST", self.base + "/api/watch-whitelist", self.token,
                                          payload={"enabled": True, "allow_unlisted": False,
                                                   "models": ["a/b"], "confirm": True})
                self.assertEqual(status, 200, data)
                text = target.read_text(encoding="utf-8")
                self.assertIn("enabled: true", text)
                self.assertIn("- a/b", text)

    def test_watchdog_uses_fixed_command(self):
        report = {"tool": "model-watch", "mode": "report-only", "applied": [], "analysis": {"findings": []}}
        fake = {"ok": True, "returncode": 0, "stdout": json.dumps(report), "stderr": "", "cmd": ["py", "model-watch.py"]}
        with mock.patch.object(self.panel, "run_cmd", return_value=fake) as m:
            status, data = _http_json("POST", self.base + "/api/watchdog", self.token, payload={})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["action"], "watchdog")
        args = m.call_args[0][0]
        self.assertIn("model-watch.py", args[1])
        self.assertIn("--check-cli", args)
        self.assertIn("--check-availability", args)
        # no user-controlled args
        self.assertNotIn("rm", args)

    def test_models_endpoint(self):
        with mock.patch.object(self.panel, "list_models", return_value={"ok": True, "models": ["a/b"], "count": 1, "source": "opencode", "note": "x"}):
            status, data = _http_json("GET", self.base + "/api/models", self.token)
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["models"], ["a/b"])

    def test_vision_endpoint(self):
        with mock.patch.object(self.panel, "build_vision", return_value={"ok": True, "confidence": {"level": "high"}}):
            status, data = _http_json("GET", self.base + "/api/vision", self.token)
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])

    def test_probe_rejects_empty_selection(self):
        status, data = _http_json("POST", self.base + "/api/probe-models", self.token,
                                  payload={"models": [], "confirm": True})
        self.assertEqual(status, 400)
        self.assertIn("Brak jawnie", data["error"])

    def test_probe_requires_enabled_whitelist(self):
        wl = {"enabled": False, "allow_unlisted": False, "models": []}
        with mock.patch.object(self.panel, "load_watch_whitelist", return_value=wl):
            status, data = _http_json("POST", self.base + "/api/probe-models", self.token,
                                      payload={"models": ["a/b"], "confirm": True})
        self.assertEqual(status, 400)
        self.assertIn("Whitelist", data["error"])

    def test_probe_rejects_unlisted_models(self):
        wl = {"enabled": True, "allow_unlisted": False, "models": ["c/d"]}
        with mock.patch.object(self.panel, "load_watch_whitelist", return_value=wl):
            status, data = _http_json("POST", self.base + "/api/probe-models", self.token,
                                      payload={"models": ["a/b"], "confirm": True})
        self.assertEqual(status, 400)
        self.assertIn("whitelist", data["error"].lower())

    def test_context_profiles_get(self):
        with mock.patch.object(self.panel, "load_profiles", return_value={"defaults": {}, "per_model": {}}):
            status, data = _http_json("GET", self.base + "/api/context-profiles", self.token)
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertIn("profiles", data)

    def test_context_profile_requires_confirm(self):
        status, data = _http_json("POST", self.base + "/api/context-profiles", self.token,
                                  payload={"model": "a/b", "soft_percent": 50})
        self.assertEqual(status, 400)
        self.assertIn("confirm", data["error"])

    def test_context_profile_rejects_bad_model(self):
        status, data = _http_json("POST", self.base + "/api/context-profiles", self.token,
                                  payload={"model": "bad model", "confirm": True})
        self.assertEqual(status, 400)

    def test_context_profile_saves_validated(self):
        base = {
            "defaults": {"behavior": "unknown", "soft_percent": 50, "hard_percent": 70,
                         "max_steps": 40, "min_steps_before_soft": 10},
            "behaviors": {"stable": {"soft_percent": 60, "hard_percent": 80, "max_steps": 60}},
            "per_model": {}, "per_tier": {},
        }
        with mock.patch.object(self.panel, "load_profiles", return_value=base), \
                mock.patch.object(self.panel, "save_profiles") as save:
            status, data = _http_json("POST", self.base + "/api/context-profiles", self.token,
                                      payload={"model": "a/b", "behavior": "stable",
                                               "soft_percent": 55, "confirm": True})
        self.assertEqual(status, 200, data)
        self.assertTrue(data["ok"])
        self.assertEqual(data["profile"]["soft_percent"], 55)
        save.assert_called_once()

    def test_context_profile_rejects_inverted_thresholds(self):
        base = {
            "defaults": {"behavior": "unknown", "soft_percent": 50, "hard_percent": 70,
                         "max_steps": 40, "min_steps_before_soft": 10},
            "behaviors": {"stable": {"soft_percent": 60, "hard_percent": 80, "max_steps": 60}},
            "per_model": {}, "per_tier": {},
        }
        with mock.patch.object(self.panel, "load_profiles", return_value=base), \
                mock.patch.object(self.panel, "save_profiles") as save:
            status, data = _http_json("POST", self.base + "/api/context-profiles", self.token,
                                      payload={"model": "a/b", "soft_percent": 90,
                                               "hard_percent": 80, "confirm": True})
        self.assertEqual(status, 400)
        save.assert_not_called()

    def test_context_profile_reset(self):
        base = {
            "defaults": {"behavior": "unknown", "soft_percent": 50, "hard_percent": 70,
                         "max_steps": 40, "min_steps_before_soft": 10},
            "behaviors": {}, "per_model": {"a/b": {"soft_percent": 55}}, "per_tier": {},
        }
        with mock.patch.object(self.panel, "load_profiles", return_value=base), \
                mock.patch.object(self.panel, "save_profiles") as save:
            status, data = _http_json("POST", self.base + "/api/context-profiles", self.token,
                                      payload={"model": "a/b", "reset": True, "confirm": True})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertNotIn("a/b", base["per_model"])
        save.assert_called_once()

    def test_probe_skips_unlisted_and_reports(self):
        wl = {"enabled": True, "allow_unlisted": False, "models": ["a/b"]}
        with mock.patch.object(self.panel, "load_watch_whitelist", return_value=wl), \
                mock.patch.object(self.panel, "find_opencode_cli", return_value=None):
            status, data = _http_json("POST", self.base + "/api/probe-models", self.token,
                                      payload={"models": ["a/b", "x/y"], "confirm": True})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertEqual(data["probed"], 1)
        self.assertEqual(data["skipped_not_in_whitelist"], ["x/y"])
        self.assertEqual(data["results"][0]["status"], "brak CLI")


if __name__ == "__main__":
    unittest.main(verbosity=2)
