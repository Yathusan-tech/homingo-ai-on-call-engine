"""Non-intrusive Uvicorn shutdown signal diagnostics for Windows and POSIX."""

from __future__ import annotations

import ctypes
import logging
import os
import signal
import sys
from ctypes import wintypes
from types import FrameType

logger = logging.getLogger("uvicorn.error")

_CACHED_PARENT_NAME: str | None = None


def get_parent_process_name(ppid: int) -> str:
    """Resolves a process executable name using Win32 Toolhelp32 with 64-bit safe ctypes."""
    if sys.platform != "win32" or ppid <= 0:
        return "unknown"

    TH32CS_SNAPPROCESS = 0x00000002
    INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_void_p),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == INVALID_HANDLE_VALUE or not snapshot:
        return "unknown"

    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if not kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            return "unknown"
        while True:
            if entry.th32ProcessID == ppid:
                return entry.szExeFile
            if not kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                break
    except Exception:
        return "unknown"
    finally:
        kernel32.CloseHandle(snapshot)

    return "unknown"


def install_uvicorn_signal_diagnostics() -> None:
    """Wraps Uvicorn's `Server.handle_exit` to log shutdown signal metadata without suppressing signals.

    Logs the signal name, signal number, process ID, parent process ID, and parent process name
    before delegating directly to Uvicorn's original `handle_exit` implementation.
    """
    global _CACHED_PARENT_NAME

    try:
        from uvicorn.server import Server
    except ImportError:
        return

    if getattr(Server.handle_exit, "_ai_oncall_instrumented", False):
        return

    if _CACHED_PARENT_NAME is None:
        _CACHED_PARENT_NAME = get_parent_process_name(os.getppid())

    original_handle_exit = Server.handle_exit

    def _diagnostic_handle_exit(self: Server, sig: int, frame: FrameType | None) -> None:
        try:
            sig_name = signal.Signals(sig).name
        except ValueError:
            sig_name = f"UNKNOWN({sig})"

        logger.warning(
            "Shutdown signal received: %s (%d) | pid=%d ppid=%d parent=%s | started=%s should_exit=%s",
            sig_name,
            sig,
            os.getpid(),
            os.getppid(),
            _CACHED_PARENT_NAME or "unknown",
            self.started,
            self.should_exit,
        )
        original_handle_exit(self, sig, frame)

    _diagnostic_handle_exit._ai_oncall_instrumented = True  # type: ignore[attr-defined]
    Server.handle_exit = _diagnostic_handle_exit  # type: ignore[method-assign]
