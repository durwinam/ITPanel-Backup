import importlib.util
import json
from pathlib import Path
from unittest.mock import patch

MODULE = Path(__file__).parents[1] / "upstream_ui" / "web_panel.py"
spec = importlib.util.spec_from_file_location("itpb_web_panel_health_test", MODULE)
web = importlib.util.module_from_spec(spec)
spec.loader.exec_module(web)


def test_domain_does_not_force_remote_https_probe():
    env = "UVICORN_PORT=8123\nSUBSCRIPTION_URL_PREFIX=https://sub.example.com/"
    with patch.object(web, "_panel_read_env", return_value=env), \
         patch.object(web, "_panel_docker_health", return_value=None), \
         patch.object(web, "_panel_http_health", return_value=(True, "mock local /health ok")) as probe:
        info = web.get_panel_info()
    assert info["status"] == "Online"
    assert info["url"].startswith("https://sub.example.com")
    probe.assert_called_once_with(env)


def test_uses_official_container_healthcheck_when_running():
    env = "UVICORN_PORT=8000\nSUBSCRIPTION_URL_PREFIX=https://example.com"
    completed = type("Completed", (), {"returncode": 0, "stdout": "", "stderr": ""})()
    with patch.object(web, "_panel_read_env", return_value=env), \
         patch.object(web, "_panel_docker_health", return_value={"running": True, "status": "healthy"}), \
         patch.object(web.subprocess, "run", return_value=completed) as run, \
         patch.object(web, "_panel_http_health", side_effect=AssertionError("fallback must not run")):
        info = web.get_panel_info()
    assert info["status"] == "Online"
    assert info["source"] == "docker-healthcheck"
    assert run.call_args.args[0] == ["docker", "exec", "idontpanel", "/code/healthcheck.sh"]


def test_stopped_container_is_offline_without_false_fallback():
    with patch.object(web, "_panel_read_env", return_value="UVICORN_PORT=8000"), \
         patch.object(web, "_panel_docker_health", return_value={"running": False, "status": ""}), \
         patch.object(web, "_panel_http_health", side_effect=AssertionError("stopped container must not probe")):
        info = web.get_panel_info()
    assert info["status"] == "Offline"
    assert "not running" in info["detail"]


def test_local_probe_uses_health_path_not_dashboard_and_ignores_domain():
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import threading

    seen = []
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            if self.path == "/health":
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"status":"ok"}')
            else:
                self.send_response(404)
                self.end_headers()
        def log_message(self, *_args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    env = f"UVICORN_PORT={server.server_port}\nSUBSCRIPTION_URL_PREFIX=https://subscriptions.example.net/"
    try:
        with patch.object(web, "_panel_read_env", return_value=env), \
             patch.object(web, "_panel_docker_health", return_value=None):
            info = web.get_panel_info()
        assert info["status"] == "Online"
        assert "/health" in seen
        assert "/dashboard/" not in seen
    finally:
        server.shutdown()
        server.server_close()


def test_starting_container_is_not_reported_as_offline_during_grace_period():
    env = "UVICORN_PORT=8000"
    completed = type("Completed", (), {"returncode": 1, "stdout": "", "stderr": "healthcheck not ready"})()
    with patch.object(web, "_panel_read_env", return_value=env), \
         patch.object(web, "_panel_docker_health", return_value={"running": True, "status": "starting"}), \
         patch.object(web.subprocess, "run", return_value=completed):
        info = web.get_panel_info()
    assert info["status"] == "Starting"
