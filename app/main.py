"""Entrypoint: ``python -m app.main --port 8001 --data-dir <dir>``."""

from __future__ import annotations

import argparse
import logging
import os
import socket
import sys
from pathlib import Path

logger = logging.getLogger("voice-engine")


def resolve_data_dir(value: str | None) -> Path:
    if value:
        return Path(value).expanduser().resolve()
    env = os.environ.get("RIU_DATA_DIR")
    if env:
        return Path(env).expanduser().resolve()
    return Path(__file__).resolve().parent.parent / "data"


def find_free_port(preferred: int, host: str = "127.0.0.1") -> int:
    for candidate in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((host, candidate))
                return candidate
            except OSError:
                continue
    raise RuntimeError(f"Không tìm được cổng trống quanh {preferred}")


def port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex((host, port)) == 0


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        process = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
        if not process:
            return False
        ctypes.windll.kernel32.CloseHandle(process)
        return True
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Riu Voice Engine")
    parser.add_argument("--port", type=int, default=int(os.environ.get("RIU_PORT", "8001")))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--data-dir", default=None)
    parser.add_argument("--no-pid-guard", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    data_dir = resolve_data_dir(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    pid_file = data_dir / "engine.pid"

    if not args.no_pid_guard and pid_file.exists():
        try:
            existing = int(pid_file.read_text(encoding="utf-8").strip() or "0")
        except (OSError, ValueError):
            existing = 0
        if existing and existing != os.getpid() and pid_alive(existing):
            logger.warning("Engine đã chạy (pid %s) — thoát để tránh trùng.", existing)
            return 0

    if port_in_use(args.port, args.host):
        chosen = find_free_port(args.port, args.host)
        logger.warning("Cổng %s bận, dùng cổng %s", args.port, chosen)
        args.port = chosen

    pid_file.write_text(str(os.getpid()), encoding="utf-8")
    (data_dir / "engine.port").write_text(str(args.port), encoding="utf-8")

    from .api import create_app

    app = create_app(data_dir=data_dir)

    try:
        import uvicorn
    except ImportError:  # pragma: no cover
        logger.error("Thiếu uvicorn. Chạy: pip install uvicorn[standard]")
        return 1

    try:
        uvicorn.run(app, host=args.host, port=args.port, log_level="info", access_log=False)
    finally:
        try:
            if pid_file.exists() and pid_file.read_text(encoding="utf-8").strip() == str(os.getpid()):
                pid_file.unlink()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
