"""Keep the engine alive (stand-in for a Rust supervisor).

Started hidden by ``scripts/start-engine.vbs`` (Windows) or launchd (macOS).
Restarts the server on a crash, but stops for good on SIGTERM/Ctrl+C or when
the process exits cleanly, and refuses to run if another engine already holds
the port.
"""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = ROOT / "data" / "logs"
MAX_RESTARTS = 5
RESTART_WINDOW = 600.0
BACKOFF_SECONDS = 5.0

_stopping = False


def _log(message: str) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    with (LOG_DIR / "supervisor.log").open("a", encoding="utf-8") as handle:
        handle.write(f"{stamp} {message}\n")


def _port_open(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex((host, port)) == 0


def _stop(signum: int, _frame: object) -> None:
    global _stopping
    _stopping = True
    _log(f"nhận tín hiệu {signum}, đang dừng")


def _configured_port() -> int:
    """Port from data/settings.json, falling back to 8001."""
    override = os.environ.get("RIU_PORT")
    if override:
        return int(override)
    try:
        raw = (ROOT / "data" / "settings.json").read_text(encoding="utf-8")
        return int(json.loads(raw).get("port") or 8001)
    except (OSError, ValueError, TypeError):
        return 8001


def main() -> int:
    port = _configured_port()
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    if hasattr(signal, "SIGBREAK"):  # Windows console break
        signal.signal(signal.SIGBREAK, _stop)

    if _port_open(port):
        _log(f"cổng {port} đã có dịch vụ chạy — không khởi động trùng")
        return 0

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOG_DIR / "engine.log"
    restarts: list[float] = []
    _log(f"supervisor bắt đầu, cổng {port}")
    child: subprocess.Popen | None = None

    while not _stopping:
        started = time.time()
        with log_path.open("a", encoding="utf-8") as log:
            command = [sys.executable, "-m", "app.main", "--port", str(port), "--data-dir", str(ROOT / "data")]
            env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONUNBUFFERED": "1"}
            creation = 0
            if os.name == "nt":
                creation = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            child = subprocess.Popen(
                command, cwd=str(ROOT), env=env, stdout=log, stderr=log, creationflags=creation
            )
            code = child.wait()
        child = None

        if _stopping:
            _log(f"dừng chủ động (exit {code})")
            return 0
        if code == 0:
            _log("engine thoát bình thường")
            return 0

        now = time.time()
        restarts = [t for t in restarts if now - t < RESTART_WINDOW] + [now]
        if len(restarts) > MAX_RESTARTS:
            _log(f"engine lỗi {len(restarts)} lần trong {RESTART_WINDOW:.0f}s — dừng thử lại")
            return 1
        if now - started < 3:
            _log(f"engine thoát ngay (exit {code}) — cần xem engine.log")
            return 1
        _log(f"engine thoát (exit {code}), thử lại sau {BACKOFF_SECONDS:.0f}s")
        time.sleep(BACKOFF_SECONDS)

    if child is not None:
        child.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
