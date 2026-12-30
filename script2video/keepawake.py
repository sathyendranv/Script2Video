"""Keep the machine from sleeping while a render is running.

Windows: SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED) on the render thread.
Linux:   `systemd-inhibit` child process holding a sleep/idle inhibitor lock (no-op if unavailable).
"""

from __future__ import annotations

import contextlib
import logging
import platform
import shutil
import subprocess
import sys

log = logging.getLogger(__name__)

_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001


@contextlib.contextmanager
def keep_awake(reason: str = "script2video render in progress"):
    system = platform.system()
    if system == "Windows":
        import ctypes

        kernel32 = ctypes.windll.kernel32
        prev = kernel32.SetThreadExecutionState(_ES_CONTINUOUS | _ES_SYSTEM_REQUIRED)
        if prev == 0:
            log.warning("SetThreadExecutionState failed; the system may sleep during the render")
        try:
            yield
        finally:
            kernel32.SetThreadExecutionState(_ES_CONTINUOUS)
        return

    if system == "Linux" and shutil.which("systemd-inhibit"):
        proc = subprocess.Popen(
            ["systemd-inhibit", "--what=sleep:idle", "--who=script2video", f"--why={reason}", "--mode=block", "sleep", "infinity"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            yield
        finally:
            proc.terminate()
            with contextlib.suppress(Exception):
                proc.wait(timeout=5)
        return

    log.debug("No sleep inhibitor available on %s (%s)", system, sys.platform)
    yield
