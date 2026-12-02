"""Unit tests for backend/run_server.py 3-check status verification and stale PID cleanup."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend import run_server


class TestServerStatusAndPidSafety:
    """Verifies all 3 status checks, failure reporting, and stale PID handling."""

    def test_status_reports_stopped_and_cleans_stale_pid_file(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        pid_file = tmp_path / "backend.pid.json"
        pid_file.write_text(
            json.dumps({"server_pid": 999999, "host": "127.0.0.1", "port": 18999}),
            encoding="utf-8",
        )
        monkeypatch.setattr(run_server, "_is_pid_alive", lambda pid: False)
        monkeypatch.setattr(run_server, "_get_port_owner", lambda port: (0, ""))
        monkeypatch.setattr(run_server, "_probe_health", lambda host, port: (False, None, "unreachable"))

        rc = run_server._cmd_status("127.0.0.1", 18999, pid_file=pid_file)
        out = capsys.readouterr().out

        assert rc == 0
        assert "Backend Status  : STOPPED" in out
        assert "Check 1 [PID Exists]      : FAIL" in out
        assert "Check 2 [Process Match]   : FAIL" in out
        assert "Check 3 [Health Endpoint] : FAIL" in out
        assert "Cleaned stale PID file" in out
        assert not pid_file.exists()

    def test_status_reports_degraded_when_health_fails_without_deleting_valid_pid(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        pid_file = tmp_path / "backend.pid.json"
        pid_file.write_text(
            json.dumps({"server_pid": 12345, "host": "127.0.0.1", "port": 18999}),
            encoding="utf-8",
        )
        monkeypatch.setattr(run_server, "_is_pid_alive", lambda pid: True)
        monkeypatch.setattr(
            run_server,
            "_is_expected_backend_process",
            lambda pid: (True, "python.exe (backend/run_server.py serve)"),
        )
        monkeypatch.setattr(run_server, "_get_port_owner", lambda port: (12345, "python"))
        monkeypatch.setattr(run_server, "_probe_health", lambda host, port: (False, None, "HTTP 503"))

        rc = run_server._cmd_status("127.0.0.1", 18999, pid_file=pid_file)
        out = capsys.readouterr().out

        assert rc == 1
        assert "Backend Status  : DEGRADED" in out
        assert "Check 1 [PID Exists]      : PASS" in out
        assert "Check 2 [Process Match]   : PASS" in out
        assert "Check 3 [Health Endpoint] : FAIL (HTTP 503" in out
        # Never delete a valid PID file while its server process is still alive
        assert pid_file.exists()

    def test_status_reports_running_only_when_all_three_checks_pass(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        pid_file = tmp_path / "backend.pid.json"
        pid_file.write_text(
            json.dumps(
                {
                    "server_pid": 54321,
                    "host": "127.0.0.1",
                    "port": 18999,
                    "launch_method": "win32_process_create",
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.setattr(run_server, "_is_pid_alive", lambda pid: True)
        monkeypatch.setattr(
            run_server,
            "_is_expected_backend_process",
            lambda pid: (True, "python.exe (backend/run_server.py serve)"),
        )
        monkeypatch.setattr(run_server, "_get_port_owner", lambda port: (54321, "python"))
        monkeypatch.setattr(
            run_server,
            "_probe_health",
            lambda host, port: (True, {"status": "healthy", "ai_engine_ready": True}, "HTTP 200 (status=healthy)"),
        )

        rc = run_server._cmd_status("127.0.0.1", 18999, pid_file=pid_file)
        out = capsys.readouterr().out

        assert rc == 0
        assert "Backend Status  : RUNNING" in out
        assert "Check 1 [PID Exists]      : PASS" in out
        assert "Check 2 [Process Match]   : PASS" in out
        assert "Check 3 [Health Endpoint] : PASS" in out
        assert pid_file.exists()

    def test_status_detects_pid_recycling_to_unrelated_process(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        pid_file = tmp_path / "backend.pid.json"
        pid_file.write_text(
            json.dumps({"server_pid": 7777, "host": "127.0.0.1", "port": 18999}),
            encoding="utf-8",
        )
        monkeypatch.setattr(run_server, "_is_pid_alive", lambda pid: True)
        monkeypatch.setattr(
            run_server,
            "_is_expected_backend_process",
            lambda pid: (False, "PID 7777 belongs to unexpected process 'notepad.exe'"),
        )
        monkeypatch.setattr(run_server, "_get_port_owner", lambda port: (0, ""))
        monkeypatch.setattr(run_server, "_probe_health", lambda host, port: (False, None, "unreachable"))

        rc = run_server._cmd_status("127.0.0.1", 18999, pid_file=pid_file)
        out = capsys.readouterr().out

        assert rc == 1
        assert "Backend Status  : DEGRADED" in out
        assert "Check 1 [PID Exists]      : PASS" in out
        assert "Check 2 [Process Match]   : FAIL" in out
        assert "Cleaned stale PID file" in out
        assert not pid_file.exists()

    def test_probe_health_distinguishes_healthy_degraded_and_unexpected_http_200_payloads(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        class _FakeResponse:
            def __init__(self, status: int, body: str) -> None:
                self.status = status
                self._body = body.encode("utf-8")

            def read(self) -> bytes:
                return self._body

            def __enter__(self) -> _FakeResponse:
                return self

            def __exit__(self, *args: object) -> None:
                return None

        # 1. Healthy + connected -> ready
        monkeypatch.setattr(
            run_server.urllib.request,
            "urlopen",
            lambda url, timeout=2.0: _FakeResponse(
                200,
                json.dumps({"status": "healthy", "database": "connected", "ai_engine_ready": True}),
            ),
        )
        ok, payload, detail = run_server._probe_health("127.0.0.1", 8000)
        assert ok is True
        assert payload is not None and payload["status"] == "healthy"
        assert "HTTP 200 (status=healthy, database=connected)" in detail

        # 2. HTTP 200 but degraded / database error -> reachable, NOT ready
        monkeypatch.setattr(
            run_server.urllib.request,
            "urlopen",
            lambda url, timeout=2.0: _FakeResponse(
                200,
                json.dumps({"status": "degraded", "database": "error", "ai_engine_ready": True}),
            ),
        )
        ok, payload, detail = run_server._probe_health("127.0.0.1", 8000)
        assert ok is False
        assert payload is not None and payload["status"] == "degraded"
        assert "DEGRADED" in detail
        assert "database=error" in detail

        # 3. HTTP 200 with unrelated JSON object -> NOT ready
        monkeypatch.setattr(
            run_server.urllib.request,
            "urlopen",
            lambda url, timeout=2.0: _FakeResponse(200, json.dumps({"ok": True})),
        )
        ok, payload, detail = run_server._probe_health("127.0.0.1", 8000)
        assert ok is False
        assert "unexpected health payload" in detail

    def test_status_reports_degraded_on_http_200_degraded_health_and_preserves_pid(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        class _DegradedResponse:
            status = 200

            def read(self) -> bytes:
                return json.dumps(
                    {"status": "degraded", "database": "error", "ai_engine_ready": True}
                ).encode("utf-8")

            def __enter__(self) -> _DegradedResponse:
                return self

            def __exit__(self, *args: object) -> None:
                return None

        pid_file = tmp_path / "backend.pid.json"
        pid_file.write_text(
            json.dumps({"server_pid": 22222, "host": "127.0.0.1", "port": 18999}),
            encoding="utf-8",
        )
        monkeypatch.setattr(run_server, "_is_pid_alive", lambda pid: True)
        monkeypatch.setattr(
            run_server,
            "_is_expected_backend_process",
            lambda pid: (True, "python.exe (backend/run_server.py serve)"),
        )
        monkeypatch.setattr(run_server, "_get_port_owner", lambda port: (22222, "python"))
        monkeypatch.setattr(
            run_server.urllib.request,
            "urlopen",
            lambda url, timeout=2.0: _DegradedResponse(),
        )

        rc = run_server._cmd_status("127.0.0.1", 18999, pid_file=pid_file)
        out = capsys.readouterr().out

        assert rc == 1
        assert "Backend Status  : DEGRADED" in out
        assert "Check 1 [PID Exists]      : PASS" in out
        assert "Check 2 [Process Match]   : PASS" in out
        assert "Check 3 [Health Endpoint] : FAIL (HTTP 200 DEGRADED" in out
        assert pid_file.exists()
