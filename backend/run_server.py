"""Reliable Windows & cross-platform lifecycle manager for the AI On-Call Engineer backend.

Solves Windows Job Object (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`) child-process termination
by launching the backend out-of-job via Windows-native `Win32_Process.Create` (CIM/WMI)
with hidden window startup and in-process log redirection, falling back to properly formed
`subprocess.Popen` flags (`CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB`)
when WMI is unavailable or on non-Windows platforms.

Usage (Windows PowerShell):
    .\\.venv\\Scripts\\python.exe backend\\run_server.py start
    .\\.venv\\Scripts\\python.exe backend\\run_server.py status
    .\\.venv\\Scripts\\python.exe backend\\run_server.py logs
    .\\.venv\\Scripts\\python.exe backend\\run_server.py stop
    .\\.venv\\Scripts\\python.exe backend\\run_server.py restart
    .\\.venv\\Scripts\\python.exe backend\\run_server.py serve   # foreground mode (Ctrl+C to stop)
"""

from __future__ import annotations

import argparse
import ctypes
import json
import logging
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Ensure repository root is importable regardless of working directory
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import uvicorn  # noqa: E402
from backend.app.runtime_diagnostics import (  # noqa: E402
    get_parent_process_name,
    install_uvicorn_signal_diagnostics,
)

logger = logging.getLogger("uvicorn.error")

BACKEND_DIR = Path(__file__).resolve().parent
LOG_DIR = BACKEND_DIR / "logs"
PID_FILE = LOG_DIR / "backend.pid.json"
STOP_FILE = LOG_DIR / "stop.signal"
STDOUT_LOG = LOG_DIR / "server.stdout.log"
STDERR_LOG = LOG_DIR / "server.stderr.log"

CREATE_BREAKAWAY_FROM_JOB = 0x01000000
STABILIZATION_SECONDS = 2.0


class ManagedUvicornServer(uvicorn.Server):
    """Uvicorn Server subclass supporting clean external stop requests on Windows."""

    def __init__(self, config: uvicorn.Config, stop_file: Path | None = None) -> None:
        super().__init__(config)
        self._stop_file = stop_file

    async def on_tick(self, counter: int) -> bool:
        if self._stop_file is not None and self._stop_file.exists():
            try:
                content = self._stop_file.read_text(encoding="utf-8").strip()
            except OSError:
                content = ""
            valid_targets = {"", str(os.getpid()), str(os.getppid())}
            if content in valid_targets:
                logger.info(
                    "Clean shutdown requested via stop signal file (%s) | pid=%d",
                    self._stop_file.name,
                    os.getpid(),
                )
                self.should_exit = True
                try:
                    self._stop_file.unlink(missing_ok=True)
                except OSError:
                    pass
                return True
        return await super().on_tick(counter)


def _is_pid_alive(pid: int) -> bool:
    """Checks whether a process ID is currently alive using 64-bit safe Win32 handles."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        from ctypes import wintypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            exit_code = wintypes.DWORD()
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return exit_code.value == STILL_ACTIVE
            return False
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _get_process_command_line(pid: int) -> tuple[str, str]:
    """Returns `(process_name, command_line)` for a given PID, or `('', '')` if unavailable."""
    if pid <= 0 or not _is_pid_alive(pid):
        return ("", "")

    if sys.platform == "win32":
        ps_cmd = (
            f"$p = Get-CimInstance Win32_Process -Filter 'ProcessId={pid}' -ErrorAction SilentlyContinue; "
            "if ($p) { @{ name = $p.Name; cmd = $p.CommandLine } | ConvertTo-Json -Compress }"
        )
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            raw = proc.stdout.strip()
            if raw:
                parsed = json.loads(raw)
                return (str(parsed.get("name") or ""), str(parsed.get("cmd") or ""))
        except Exception:
            pass
        return (get_parent_process_name(pid), "")

    cmdline_path = Path(f"/proc/{pid}/cmdline")
    if cmdline_path.exists():
        try:
            raw_cmd = cmdline_path.read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="replace").strip()
            name = Path(raw_cmd.split()[0]).name if raw_cmd else ""
            return (name, raw_cmd)
        except OSError:
            pass
    return ("", "")


def _is_expected_backend_process(pid: int) -> tuple[bool, str]:
    """Verifies that `pid` belongs to our Python/Uvicorn backend command."""
    if not _is_pid_alive(pid):
        return (False, f"PID {pid} is not running")

    name, cmdline = _get_process_command_line(pid)
    name_lower = name.lower()
    cmd_lower = cmdline.lower()

    is_python = "python" in name_lower or "uvicorn" in name_lower
    is_backend_cmd = (
        "run_server.py" in cmd_lower
        or "backend.app.main" in cmd_lower
        or "uvicorn" in cmd_lower
    )

    if is_python and is_backend_cmd:
        return (True, f"{name} ({cmdline})")
    if is_python and not cmdline:
        return (True, f"{name} (command line unavailable)")
    return (False, f"PID {pid} belongs to unexpected process '{name}' ({cmdline or 'no command line'})")


def _get_port_owner(port: int) -> tuple[int, str]:
    """Identifies `(pid, process_name)` listening on `port`, or `(0, '')` if none."""
    if sys.platform == "win32":
        ps_cmd = (
            f"$c = Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue "
            "| Select-Object -First 1; "
            "if ($c) { $p = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue; "
            "@{ pid = [int]$c.OwningProcess; name = ($p.ProcessName) } | ConvertTo-Json -Compress }"
        )
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            raw = proc.stdout.strip()
            if raw:
                parsed = json.loads(raw)
                return (int(parsed.get("pid") or 0), str(parsed.get("name") or "unknown"))
        except Exception:
            pass
    return (0, "")


def _force_kill_pid(pid: int) -> None:
    """Fallback hard termination if graceful shutdown times out."""
    if pid <= 0 or not _is_pid_alive(pid):
        return
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        try:
            os.kill(pid, 9)
        except OSError:
            pass


def _is_port_open(host: str, port: int) -> bool:
    """Returns True if a socket is currently accepting connections on host:port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


def _probe_health(host: str, port: int) -> tuple[bool, dict[str, Any] | None, str]:
    """Probes `GET /health` and returns `(ready, payload, detail)`.

    Distinguishes HTTP 200 reachability from full application readiness:
    - Returns `(True, data, ...)` only when HTTP 200 reports `status == "healthy"`
      and `database == "connected"`.
    - Returns `(False, data, "HTTP 200 DEGRADED ...")` when the backend is HTTP-reachable
      but reports degraded status or an unconnected database.
    """
    url = f"http://{host}:{port}/health"
    try:
        with urllib.request.urlopen(url, timeout=2.0) as resp:
            body_text = resp.read().decode("utf-8")
            if resp.status == 200:
                data = json.loads(body_text)
                if not isinstance(data, dict):
                    return (False, None, "HTTP 200 invalid health payload (expected JSON object)")
                app_status = data.get("status")
                db_status = data.get("database")
                if app_status == "healthy" and db_status == "connected":
                    return (
                        True,
                        data,
                        f"HTTP 200 (status={app_status}, database={db_status})",
                    )
                if app_status == "degraded" or db_status == "error":
                    return (
                        False,
                        data,
                        f"HTTP 200 DEGRADED (status={app_status}, database={db_status})",
                    )
                return (
                    False,
                    data,
                    f"HTTP 200 unexpected health payload (status={app_status}, database={db_status})",
                )
            return (False, None, f"HTTP {resp.status}")
    except urllib.error.HTTPError as exc:
        return (False, None, f"HTTP {exc.code}")
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
        return (False, None, f"unreachable ({exc})")


def _read_pid_metadata(pid_file: Path = PID_FILE) -> dict[str, Any] | None:
    if not pid_file.exists():
        return None
    try:
        return json.loads(pid_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _write_pid_metadata(
    pid_file: Path,
    host: str,
    port: int,
    launch_method: str,
) -> None:
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    ppid = os.getppid()
    metadata = {
        "server_pid": os.getpid(),
        "launcher_pid": ppid,
        "parent_name": get_parent_process_name(ppid),
        "launch_method": launch_method,
        "host": host,
        "port": port,
        "command": " ".join(sys.argv),
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    pid_file.write_text(json.dumps(metadata, indent=2), encoding="utf-8")


def _redirect_process_logs(stdout_log: Path | None, stderr_log: Path | None) -> None:
    """Redirects OS file descriptors 1 and 2 + Python stdio streams to log files in-process."""
    if stdout_log is not None:
        stdout_log.parent.mkdir(parents=True, exist_ok=True)
        out_fd = os.open(str(stdout_log), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
        os.dup2(out_fd, 1)
        os.close(out_fd)
        sys.stdout = open(1, "w", encoding="utf-8", buffering=1, closefd=False)

    if stderr_log is not None:
        stderr_log.parent.mkdir(parents=True, exist_ok=True)
        err_fd = os.open(str(stderr_log), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
        os.dup2(err_fd, 2)
        os.close(err_fd)
        sys.stderr = open(2, "w", encoding="utf-8", buffering=1, closefd=False)


def _ps_single_quote(value: str) -> str:
    """Safely quotes a literal string for PowerShell single-quoted syntax."""
    return "'" + value.replace("'", "''") + "'"


def _spawn_via_win32_cim(cmd: list[str], cwd: Path) -> tuple[int, str]:
    """Starts a process via Windows-native `Win32_Process.Create` (outside caller's Job Object).

    Uses `Win32_ProcessStartup` with `ShowWindow = 0` (`SW_HIDE`) so no stray console window pops up.
    """
    cmdline_str = subprocess.list2cmdline(cmd)
    # Encode PowerShell script as UTF-16LE Base64 + single-quoted literals to avoid escaping issues
    import base64

    ps_script = (
        "$startup = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ ShowWindow = [uint16]0 }\n"
        f"$cmd = {_ps_single_quote(cmdline_str)}\n"
        f"$dir = {_ps_single_quote(str(cwd))}\n"
        "$res = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ "
        "CommandLine = $cmd; CurrentDirectory = $dir; ProcessStartupInformation = $startup }\n"
        "@{ return_value = [int]$res.ReturnValue; pid = [int]$res.ProcessId } | ConvertTo-Json -Compress\n"
    )
    encoded = base64.b64encode(ps_script.encode("utf-16-le")).decode("ascii")
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-EncodedCommand", encoded],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError(
            f"Win32_Process.Create failed (exit={proc.returncode}): {proc.stderr.strip()}"
        )

    parsed = json.loads(proc.stdout.strip())
    ret_val = int(parsed.get("return_value", -1))
    pid = int(parsed.get("pid", 0))
    if ret_val != 0 or pid <= 0:
        raise RuntimeError(f"Win32_Process.Create returned error code {ret_val} (pid={pid}).")

    return (pid, "win32_process_create")


def _spawn_via_subprocess(cmd: list[str], cwd: Path) -> tuple[int, str]:
    """Fallback launcher using properly formed non-conflicting Windows creation flags."""
    if sys.platform == "win32":
        # Note: Do NOT combine DETACHED_PROCESS and CREATE_NO_WINDOW (conflicting per MSDN).
        base_flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(cwd),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=base_flags | CREATE_BREAKAWAY_FROM_JOB,
                close_fds=True,
            )
            return (proc.pid, "subprocess_breakaway")
        except PermissionError:
            proc = subprocess.Popen(
                cmd,
                cwd=str(cwd),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=base_flags,
                close_fds=True,
            )
            return (proc.pid, "subprocess_no_window")

    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
    )
    return (proc.pid, "posix_setsid")


def _cmd_serve(
    host: str,
    port: int,
    log_level: str,
    pid_file: Path | None,
    stop_file: Path | None,
    stdout_log: Path | None,
    stderr_log: Path | None,
    launch_method: str,
) -> int:
    """Runs Uvicorn in the current process with optional log redirection and clean stop support."""
    _redirect_process_logs(stdout_log=stdout_log, stderr_log=stderr_log)
    install_uvicorn_signal_diagnostics()

    if stop_file is not None:
        stop_file.unlink(missing_ok=True)
    if pid_file is not None:
        _write_pid_metadata(pid_file, host=host, port=port, launch_method=launch_method)

    config = uvicorn.Config(
        "backend.app.main:app",
        host=host,
        port=port,
        log_level=log_level,
    )
    server = ManagedUvicornServer(config=config, stop_file=stop_file)

    try:
        server.run()
    finally:
        # Remove PID file ONLY when this exact server process is shutting down
        if pid_file is not None:
            try:
                if pid_file.exists():
                    stored = json.loads(pid_file.read_text(encoding="utf-8"))
                    if stored.get("server_pid") == os.getpid():
                        pid_file.unlink(missing_ok=True)
            except Exception:
                pass
    return 0


def _cmd_start(host: str, port: int, log_level: str) -> int:
    """Starts the backend persistently, verifying sustained survival before reporting STARTED."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Duplicate process prevention + safe stale PID cleanup
    existing = _read_pid_metadata()
    if existing is not None:
        existing_pid = int(existing.get("server_pid", 0))
        is_valid, reason = _is_expected_backend_process(existing_pid)
        if is_valid:
            running_host = str(existing.get("host", host))
            running_port = int(existing.get("port", port))
            ready, _, health_detail = _probe_health(running_host, running_port)
            if ready:
                print(
                    f"Backend server is ALREADY RUNNING (PID {existing_pid}) "
                    f"on http://{running_host}:{running_port}."
                )
            else:
                print(
                    f"WARNING: Backend server is ALREADY RUNNING (PID {existing_pid}) "
                    f"on http://{running_host}:{running_port}, but health is not ready ({health_detail})."
                )
            print("Run 'status' to inspect or 'stop' to shut it down cleanly.")
            return 0
        print(f"Cleaning stale PID file ({reason}).")
        PID_FILE.unlink(missing_ok=True)

    # 2. Port conflict detection with owning process reporting
    owner_pid, owner_name = _get_port_owner(port)
    if owner_pid > 0 or _is_port_open(host, port):
        owner_desc = f"PID {owner_pid} ({owner_name})" if owner_pid > 0 else "another process"
        print(
            f"ERROR: Port {port} on {host} is already in use by {owner_desc}. "
            "Stop that process or choose another port with --port.",
            file=sys.stderr,
        )
        return 1

    STOP_FILE.unlink(missing_ok=True)

    base_cmd = [
        sys.executable,
        "-u",
        str(Path(__file__).resolve()),
        "serve",
        "--host",
        host,
        "--port",
        str(port),
        "--log-level",
        log_level,
        "--pid-file",
        str(PID_FILE),
        "--stop-file",
        str(STOP_FILE),
        "--stdout-log",
        str(STDOUT_LOG),
        "--stderr-log",
        str(STDERR_LOG),
    ]

    print(f"Starting AI On-Call Engineer backend persistently on http://{host}:{port}...")
    launch_method = "win32_process_create"
    if sys.platform == "win32":
        try:
            launcher_pid, launch_method = _spawn_via_win32_cim(
                base_cmd + ["--launch-method", "win32_process_create"],
                cwd=REPO_ROOT,
            )
        except Exception as exc:
            print(
                f"WARNING: Win32_Process.Create unavailable ({exc}); falling back to subprocess spawn.",
                file=sys.stderr,
            )
            launcher_pid, launch_method = _spawn_via_subprocess(
                base_cmd + ["--launch-method", "subprocess_fallback"],
                cwd=REPO_ROOT,
            )
    else:
        launcher_pid, launch_method = _spawn_via_subprocess(
            base_cmd + ["--launch-method", "posix_setsid"],
            cwd=REPO_ROOT,
        )

    # 3. Wait up to 15s for PID file creation + initial HTTP 200 /health readiness
    deadline = time.monotonic() + 15.0
    health_ok = False
    server_pid = 0
    while time.monotonic() < deadline:
        meta = _read_pid_metadata()
        if meta is not None:
            server_pid = int(meta.get("server_pid", 0))
        ok, _, _ = _probe_health(host, port)
        if ok and server_pid > 0:
            health_ok = True
            break
        if server_pid == 0 and not _is_pid_alive(launcher_pid) and time.monotonic() > (deadline - 12.0):
            print("ERROR: Launcher process exited before backend became ready.", file=sys.stderr)
            _print_logs(tail=40)
            return 1
        time.sleep(0.25)

    if not health_ok or server_pid <= 0:
        print("ERROR: Backend did not become healthy within 15 seconds.", file=sys.stderr)
        if server_pid > 0:
            _force_kill_pid(server_pid)
        _force_kill_pid(launcher_pid)
        PID_FILE.unlink(missing_ok=True)
        _print_logs(tail=40)
        return 1

    # 4. Sustained survival verification before reporting STARTED
    time.sleep(STABILIZATION_SECONDS)
    still_valid, valid_detail = _is_expected_backend_process(server_pid)
    still_healthy, _, health_detail = _probe_health(host, port)
    if not still_valid or not still_healthy:
        print(
            f"ERROR: Backend failed sustained startup verification after {STABILIZATION_SECONDS:.0f}s "
            f"(process_check={valid_detail}, health_check={health_detail}).",
            file=sys.stderr,
        )
        _print_logs(tail=40)
        return 1

    print("Backend server STARTED and HEALTHY.")
    print(f"  Server PID    : {server_pid} (launcher PID: {launcher_pid}, method: {launch_method})")
    print(f"  Health URL    : http://{host}:{port}/health")
    print(f"  API v1 Health : http://{host}:{port}/api/v1/health")
    print(f"  Swagger UI    : http://{host}:{port}/docs")
    print(f"  Logs          : {STDERR_LOG}")
    return 0


def _cmd_stop(host: str, port: int) -> int:
    """Requests a clean ASGI graceful shutdown and verifies port release."""
    meta = _read_pid_metadata()
    server_pid = int(meta.get("server_pid", 0)) if meta else 0
    launcher_pid = int(meta.get("launcher_pid", 0)) if meta else 0
    target_host = str(meta.get("host", host)) if meta else host
    target_port = int(meta.get("port", port)) if meta else port

    valid_pid, reason = _is_expected_backend_process(server_pid) if server_pid > 0 else (False, "no PID recorded")
    if not valid_pid:
        if PID_FILE.exists():
            print(f"Cleaning stale PID file ({reason}).")
            PID_FILE.unlink(missing_ok=True)
        STOP_FILE.unlink(missing_ok=True)

        owner_pid, owner_name = _get_port_owner(target_port)
        if owner_pid == 0 and not _is_port_open(target_host, target_port):
            print("Backend server is already stopped.")
            return 0
        print(
            f"WARNING: No tracked backend PID is active, but port {target_port} is owned by "
            f"PID {owner_pid} ({owner_name}). Refusing to terminate untracked process.",
            file=sys.stderr,
        )
        return 1

    print(f"Requesting clean graceful shutdown for backend server (PID {server_pid})...")
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    STOP_FILE.write_text(str(server_pid), encoding="utf-8")

    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        if not _is_pid_alive(server_pid) and not _is_port_open(target_host, target_port):
            break
        time.sleep(0.2)

    if _is_pid_alive(server_pid):
        print(f"Graceful shutdown timed out after 10s; force-terminating PID {server_pid}...")
        _force_kill_pid(server_pid)
        time.sleep(0.3)

    if launcher_pid > 0 and launcher_pid != os.getpid() and _is_pid_alive(launcher_pid):
        launcher_valid, _ = _is_expected_backend_process(launcher_pid)
        if launcher_valid:
            _force_kill_pid(launcher_pid)

    PID_FILE.unlink(missing_ok=True)
    STOP_FILE.unlink(missing_ok=True)
    print(f"Backend server STOPPED cleanly (port {target_port} is free).")
    return 0


def _cmd_status(host: str, port: int, pid_file: Path = PID_FILE) -> int:
    """Verifies all 3 checks: (1) recorded PID exists, (2) PID matches Python/Uvicorn, (3) /health HTTP 200."""
    meta = _read_pid_metadata(pid_file)
    target_host = str(meta.get("host", host)) if meta else host
    target_port = int(meta.get("port", port)) if meta else port
    server_pid = int(meta.get("server_pid", 0)) if meta else 0

    # Check 1: Recorded server PID exists
    check1_ok = server_pid > 0 and _is_pid_alive(server_pid)
    if meta is None:
        check1_detail = f"FAIL (no PID file at {pid_file.name})"
    elif check1_ok:
        check1_detail = f"PASS (PID {server_pid} is alive)"
    else:
        check1_detail = f"FAIL (recorded PID {server_pid} is not running)"

    # Check 2: Recorded PID belongs to expected Python/Uvicorn backend command
    if check1_ok:
        check2_ok, match_detail = _is_expected_backend_process(server_pid)
        check2_detail = f"PASS ({match_detail})" if check2_ok else f"FAIL ({match_detail})"
    else:
        check2_ok = False
        check2_detail = "FAIL (skipped: recorded PID does not exist)"

    # Check 3: Target port responds HTTP 200 on /health
    port_owner_pid, port_owner_name = _get_port_owner(target_port)
    check3_ok, health_data, health_detail = _probe_health(target_host, target_port)
    if check3_ok:
        owner_note = f", port {target_port} owner PID={port_owner_pid}" if port_owner_pid > 0 else ""
        check3_detail = f"PASS ({health_detail}{owner_note})"
    else:
        owner_note = (
            f", port {target_port} occupied by PID {port_owner_pid} ({port_owner_name})"
            if port_owner_pid > 0
            else f", port {target_port} is free"
        )
        check3_detail = f"FAIL ({health_detail}{owner_note})"

    # Clean stale PID file safely ONLY if the recorded PID is dead or not our backend process
    stale_cleaned = False
    if meta is not None and (not check1_ok or not check2_ok):
        pid_file.unlink(missing_ok=True)
        stale_cleaned = True

    if check1_ok and check2_ok and check3_ok:
        print("Backend Status  : RUNNING")
        print(f"  PID           : {server_pid}")
        print(f"  Address       : http://{target_host}:{target_port}")
        if meta and meta.get("launch_method"):
            print(f"  Launch Method : {meta['launch_method']}")
        if meta and meta.get("started_at"):
            print(f"  Started At    : {meta['started_at']}")
        print(f"  Check 1 [PID Exists]      : {check1_detail}")
        print(f"  Check 2 [Process Match]   : {check2_detail}")
        print(f"  Check 3 [Health Endpoint] : {check3_detail}")
        if health_data is not None:
            print(f"  AI Engine     : ready={health_data.get('ai_engine_ready')}")
        print(f"  Logs          : {STDERR_LOG}")
        return 0

    if not check1_ok and not check2_ok and not check3_ok and port_owner_pid == 0:
        print(f"Backend Status  : STOPPED (port {target_port} is free)")
        print(f"  Check 1 [PID Exists]      : {check1_detail}")
        print(f"  Check 2 [Process Match]   : {check2_detail}")
        print(f"  Check 3 [Health Endpoint] : {check3_detail}")
        if stale_cleaned:
            print("  Note          : Cleaned stale PID file.")
        return 0

    print("Backend Status  : DEGRADED (one or more health/process checks failed)")
    print(f"  Check 1 [PID Exists]      : {check1_detail}")
    print(f"  Check 2 [Process Match]   : {check2_detail}")
    print(f"  Check 3 [Health Endpoint] : {check3_detail}")
    if stale_cleaned:
        print("  Note          : Cleaned stale PID file.")
    return 1


def _print_logs(tail: int = 40) -> int:
    print(f"=== {STDERR_LOG} (last {tail} lines) ===")
    if STDERR_LOG.exists():
        lines = STDERR_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
        for line in lines[-tail:]:
            print(line)
    else:
        print("(no stderr log yet)")

    if STDOUT_LOG.exists() and STDOUT_LOG.stat().st_size > 0:
        print(f"\n=== {STDOUT_LOG} (last {tail} lines) ===")
        lines = STDOUT_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
        for line in lines[-tail:]:
            print(line)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="AI On-Call Engineer Backend Lifecycle Manager"
    )
    parser.add_argument(
        "action",
        nargs="?",
        default="serve",
        choices=["start", "stop", "restart", "status", "logs", "serve"],
        help="Action to perform (default: serve in foreground).",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    parser.add_argument("--log-level", default="info", help="Uvicorn log level (default: info)")
    parser.add_argument("--tail", type=int, default=40, help="Lines to print for 'logs' action")
    parser.add_argument("--pid-file", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--stop-file", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--stdout-log", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--stderr-log", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--launch-method", default="foreground", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.action == "start":
        return _cmd_start(args.host, args.port, args.log_level)
    if args.action == "stop":
        return _cmd_stop(args.host, args.port)
    if args.action == "restart":
        _cmd_stop(args.host, args.port)
        time.sleep(0.4)
        return _cmd_start(args.host, args.port, args.log_level)
    if args.action == "status":
        return _cmd_status(args.host, args.port)
    if args.action == "logs":
        return _print_logs(tail=args.tail)
    return _cmd_serve(
        host=args.host,
        port=args.port,
        log_level=args.log_level,
        pid_file=args.pid_file,
        stop_file=args.stop_file,
        stdout_log=args.stdout_log,
        stderr_log=args.stderr_log,
        launch_method=args.launch_method,
    )


if __name__ == "__main__":
    sys.exit(main())
