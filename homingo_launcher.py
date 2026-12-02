"""One-click Windows application orchestrator for Homingo — The AI On-Call Engineer.

Coordinates:
1. Checking/reusing or starting the persistent FastAPI backend (`backend/run_server.py`).
2. Starting the Vite React frontend (`http://127.0.0.1:5173`) in its own persistent out-of-job
   process with exact PID & command-line tracking (never terminating unrelated Node processes).
3. Waiting until the frontend HTTP server actually responds 200 OK before opening the browser.
4. Cleanly shutting down both frontend and backend via `stop`.
"""

from __future__ import annotations

import argparse
import base64
import ctypes
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent
FRONTEND_DIR = REPO_ROOT / "frontend"
VITE_BIN = FRONTEND_DIR / "node_modules" / "vite" / "bin" / "vite.js"
REQUIRED_FRONTEND_DEPS: tuple[tuple[str, Path], ...] = (
    ("vite", VITE_BIN),
    ("@tailwindcss/vite", FRONTEND_DIR / "node_modules" / "@tailwindcss" / "vite" / "package.json"),
    ("tailwindcss", FRONTEND_DIR / "node_modules" / "tailwindcss" / "package.json"),
    ("echarts", FRONTEND_DIR / "node_modules" / "echarts" / "package.json"),
)
BACKEND_RUNNER = REPO_ROOT / "backend" / "run_server.py"
RUNTIME_DIR = REPO_ROOT / ".homingo-runtime"
FRONTEND_PID_FILE = RUNTIME_DIR / "frontend.pid.json"


def _missing_frontend_dependencies() -> list[str]:
    """Returns required frontend packages missing from frontend/node_modules."""
    return [name for name, marker in REQUIRED_FRONTEND_DEPS if not marker.exists()]

FRONTEND_HOST = "127.0.0.1"
FRONTEND_PORT = 5173
FRONTEND_URL = f"http://{FRONTEND_HOST}:{FRONTEND_PORT}"
BACKEND_URL = "http://127.0.0.1:8000"


def _ps_single_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _is_pid_alive(pid: int) -> bool:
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


def _get_process_info(pid: int) -> tuple[str, str]:
    """Returns `(name, command_line)` for `pid` on Windows."""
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
    return ("", "")


def _is_expected_frontend_process(pid: int) -> tuple[bool, str]:
    """Ensures `pid` is specifically our Homingo Vite `node.exe` process (never an unrelated Node app)."""
    if not _is_pid_alive(pid):
        return (False, f"PID {pid} is not running")
    name, cmd = _get_process_info(pid)
    name_lower = name.lower()
    cmd_lower = cmd.lower()
    expected_dir = str(FRONTEND_DIR).lower()

    if "node" in name_lower and "vite" in cmd_lower and expected_dir in cmd_lower:
        return (True, f"{name} ({cmd})")
    return (False, f"PID {pid} is '{name}' ({cmd or 'no matching Homingo Vite command line'})")


def _get_port_owner(port: int) -> tuple[int, str]:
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


def _is_port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


def _probe_http_ok(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2.0) as resp:
            return 200 <= resp.status < 400
    except (urllib.error.URLError, OSError):
        return False


def _read_frontend_pid_meta() -> dict[str, Any] | None:
    if not FRONTEND_PID_FILE.exists():
        return None
    try:
        return json.loads(FRONTEND_PID_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _ensure_backend_running() -> bool:
    """Checks `backend/run_server.py status`; reuses if healthy, otherwise starts it."""
    print("[1/3] Checking FastAPI backend status...")
    status_proc = subprocess.run(
        [sys.executable, str(BACKEND_RUNNER), "status"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    status_out = status_proc.stdout
    if status_proc.returncode == 0 and "Backend Status  : RUNNING" in status_out:
        print("      Backend is ALREADY RUNNING and healthy on http://127.0.0.1:8000 (reusing instance).")
        return True

    print("      Backend is not running. Starting backend via backend/run_server.py start...")
    start_proc = subprocess.run(
        [sys.executable, str(BACKEND_RUNNER), "start"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    if start_proc.stdout.strip():
        for line in start_proc.stdout.strip().splitlines():
            print(f"      {line}")
    if start_proc.returncode != 0:
        print("ERROR: Failed to start the FastAPI backend:", file=sys.stderr)
        if start_proc.stderr.strip():
            print(start_proc.stderr.strip(), file=sys.stderr)
        return False
    return True


def _spawn_frontend_process(headless: bool) -> int:
    """Starts Vite in a separate Windows process outside any caller Job Object."""
    node_exe = shutil.which("node")
    if not node_exe:
        raise RuntimeError(
            "Node.js ('node') was not found on PATH. Install Node.js 18+ to run the frontend."
        )
    missing_deps = _missing_frontend_dependencies()
    if missing_deps:
        raise RuntimeError(
            "Required frontend dependencies are missing or out of sync "
            f"({', '.join(missing_deps)}).\n"
            "Run: npm.cmd ci --prefix frontend  (or: cd frontend && npm ci)"
        )

    cmd = [
        str(Path(node_exe).resolve()),
        str(VITE_BIN.resolve()),
        "--host",
        FRONTEND_HOST,
        "--port",
        str(FRONTEND_PORT),
        "--strictPort",
    ]
    cmdline_str = subprocess.list2cmdline(cmd)

    # ShowWindow = 7 (SW_SHOWMINNOACTIVE) opens a separate minimized console window for Vite
    # without stealing focus; ShowWindow = 0 (SW_HIDE) is used for automated headless tests.
    show_window = 0 if headless else 7
    ps_script = (
        f"$startup = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{{ "
        f"ShowWindow = [uint16]{show_window}; Title = 'Homingo Frontend (Vite :5173)' }}\n"
        f"$cmd = {_ps_single_quote(cmdline_str)}\n"
        f"$dir = {_ps_single_quote(str(FRONTEND_DIR))}\n"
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
        raise RuntimeError(f"Failed to launch Vite via Win32_Process.Create: {proc.stderr.strip()}")

    parsed = json.loads(proc.stdout.strip())
    ret_val = int(parsed.get("return_value", -1))
    pid = int(parsed.get("pid", 0))
    if ret_val != 0 or pid <= 0:
        raise RuntimeError(f"Win32_Process.Create returned code {ret_val} for Vite.")
    return pid


def _ensure_frontend_running(headless: bool) -> tuple[bool, int]:
    """Reuses running Homingo frontend or launches Vite and waits for HTTP 200 readiness."""
    print(f"[2/3] Checking Homingo React frontend on {FRONTEND_URL}...")
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)

    existing = _read_frontend_pid_meta()
    if existing is not None:
        tracked_pid = int(existing.get("frontend_pid", 0))
        valid, detail = _is_expected_frontend_process(tracked_pid)
        if valid and _probe_http_ok(FRONTEND_URL):
            print(f"      Frontend is ALREADY RUNNING (PID {tracked_pid}) on {FRONTEND_URL} (reusing instance).")
            return (True, tracked_pid)
        print(f"      Cleaning stale frontend PID record ({detail}).")
        FRONTEND_PID_FILE.unlink(missing_ok=True)

    owner_pid, owner_name = _get_port_owner(FRONTEND_PORT)
    if owner_pid > 0 or _is_port_open(FRONTEND_HOST, FRONTEND_PORT):
        # Check if the port owner is already a Homingo Vite process from an earlier run
        valid_owner, _ = _is_expected_frontend_process(owner_pid)
        if valid_owner and _probe_http_ok(FRONTEND_URL):
            FRONTEND_PID_FILE.write_text(
                json.dumps(
                    {
                        "frontend_pid": owner_pid,
                        "host": FRONTEND_HOST,
                        "port": FRONTEND_PORT,
                        "url": FRONTEND_URL,
                        "started_at": datetime.now(timezone.utc).isoformat(),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            print(f"      Adopted existing Homingo frontend (PID {owner_pid}) on {FRONTEND_URL}.")
            return (True, owner_pid)

        print(
            f"ERROR: Frontend port {FRONTEND_PORT} is already occupied by PID {owner_pid} ({owner_name}).\n"
            f"Stop that process before launching Homingo.",
            file=sys.stderr,
        )
        return (False, 0)

    print("      Starting Vite development server...")
    try:
        vite_pid = _spawn_frontend_process(headless=headless)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return (False, 0)

    # Wait up to 20s until Vite actually responds HTTP 200 BEFORE opening browser
    deadline = time.monotonic() + 20.0
    ready = False
    while time.monotonic() < deadline:
        if not _is_pid_alive(vite_pid):
            print(f"ERROR: Frontend Vite process (PID {vite_pid}) exited prematurely.", file=sys.stderr)
            return (False, 0)
        if _probe_http_ok(FRONTEND_URL):
            ready = True
            break
        time.sleep(0.3)

    if not ready:
        print(f"ERROR: Frontend did not respond on {FRONTEND_URL} within 20 seconds.", file=sys.stderr)
        subprocess.run(["taskkill", "/PID", str(vite_pid), "/T", "/F"], capture_output=True, check=False)
        return (False, 0)

    FRONTEND_PID_FILE.write_text(
        json.dumps(
            {
                "frontend_pid": vite_pid,
                "host": FRONTEND_HOST,
                "port": FRONTEND_PORT,
                "url": FRONTEND_URL,
                "started_at": datetime.now(timezone.utc).isoformat(),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"      Frontend STARTED and RESPONDING (PID {vite_pid}) at {FRONTEND_URL}.")
    return (True, vite_pid)


def cmd_start(open_browser: bool, headless: bool) -> int:
    missing_deps = _missing_frontend_dependencies()
    if missing_deps:
        print(
            "====================================================================\n"
            " ERROR: Required frontend dependencies are missing or out of sync!\n"
            f" Missing packages: {', '.join(missing_deps)}\n"
            " Please synchronize frontend packages with the lockfile first:\n\n"
            "   npm.cmd ci --prefix frontend\n"
            "   (or)\n"
            f'   cd "{FRONTEND_DIR}" && npm ci\n'
            "====================================================================",
            file=sys.stderr,
        )
        return 1

    if not _ensure_backend_running():
        return 1

    ok, vite_pid = _ensure_frontend_running(headless=headless)
    if not ok:
        return 1

    print("[3/3] Homingo is READY!")
    print(f"      Dashboard URL : {FRONTEND_URL} (PID {vite_pid})")
    print(f"      Backend API   : {BACKEND_URL}")
    print(f"      Swagger Docs  : {BACKEND_URL}/docs")

    if open_browser:
        print(f"      Opening {FRONTEND_URL} in your default browser...")
        if hasattr(os, "startfile"):
            os.startfile(FRONTEND_URL)  # type: ignore[attr-defined]
        else:
            webbrowser.open(FRONTEND_URL)
    return 0


def cmd_stop() -> int:
    print("[1/2] Stopping Homingo React frontend...")
    meta = _read_frontend_pid_meta()
    target_pid = int(meta.get("frontend_pid", 0)) if meta else 0

    if target_pid == 0:
        # Check if a Homingo Vite process is listening on 5173 even if pid file was removed
        owner_pid, _ = _get_port_owner(FRONTEND_PORT)
        if owner_pid > 0:
            valid_owner, _ = _is_expected_frontend_process(owner_pid)
            if valid_owner:
                target_pid = owner_pid

    if target_pid > 0:
        valid, detail = _is_expected_frontend_process(target_pid)
        if valid:
            subprocess.run(
                ["taskkill", "/PID", str(target_pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline and _is_port_open(FRONTEND_HOST, FRONTEND_PORT):
                time.sleep(0.2)
            print(f"      Frontend server (PID {target_pid}) STOPPED cleanly.")
        else:
            print(f"      Skipping PID {target_pid} ({detail}) — unrelated processes are never touched.")
    else:
        print("      Frontend server is already stopped.")

    FRONTEND_PID_FILE.unlink(missing_ok=True)

    print("[2/2] Stopping FastAPI backend via backend/run_server.py stop...")
    stop_proc = subprocess.run(
        [sys.executable, str(BACKEND_RUNNER), "stop"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    if stop_proc.stdout.strip():
        for line in stop_proc.stdout.strip().splitlines():
            print(f"      {line}")
    if stop_proc.stderr.strip():
        print(stop_proc.stderr.strip(), file=sys.stderr)

    fe_free = not _is_port_open(FRONTEND_HOST, FRONTEND_PORT)
    be_free = not _is_port_open("127.0.0.1", 8000)
    print(
        f"Shutdown Summary: Frontend port {FRONTEND_PORT} {'FREE' if fe_free else 'IN USE'} | "
        f"Backend port 8000 {'FREE' if be_free else 'IN USE'}."
    )
    return 0 if (fe_free and be_free and stop_proc.returncode == 0) else 1


def cmd_status() -> int:
    print("=== Backend Status ===", flush=True)
    subprocess.run([sys.executable, str(BACKEND_RUNNER), "status"], cwd=str(REPO_ROOT), check=False)

    print("\n=== Frontend Status ===", flush=True)
    meta = _read_frontend_pid_meta()
    pid = int(meta.get("frontend_pid", 0)) if meta else 0
    valid, detail = _is_expected_frontend_process(pid) if pid > 0 else (False, "no tracked PID")
    http_ok = _probe_http_ok(FRONTEND_URL)
    if valid and http_ok:
        print(f"Frontend Status : RUNNING (PID {pid}) at {FRONTEND_URL}")
        return 0
    print(f"Frontend Status : STOPPED ({detail}, http_ok={http_ok})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Homingo One-Click Application Launcher")
    parser.add_argument("action", choices=["start", "stop", "status"], help="Lifecycle action")
    parser.add_argument("--no-browser", action="store_true", help="Do not open browser automatically")
    parser.add_argument("--headless", action="store_true", help="Hide Vite console window (for tests)")
    args = parser.parse_args(argv)

    if args.action == "start":
        return cmd_start(open_browser=not args.no_browser, headless=args.headless)
    if args.action == "stop":
        return cmd_stop()
    return cmd_status()


if __name__ == "__main__":
    sys.exit(main())
