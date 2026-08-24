"""Own one isolated central process: dedicated port + dedicated DB, killed on exit."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import requests

from harness_config import CENTRAL_ERR_LOG, CENTRAL_LOG, PROJECT_ROOT


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class CentralProcess:
    def __init__(self, port: int, db_path: Path):
        self.port = port
        self.db_path = db_path
        self.base_url = f"http://127.0.0.1:{port}"
        self._process: subprocess.Popen | None = None

    @classmethod
    def start_default(cls, port: int, db_path: Path, *, busy_ok: bool = True) -> "CentralProcess":
        manager = cls(port, db_path)
        manager.start(busy_ok=busy_ok)
        return manager

    def start(self, *, busy_ok: bool = True) -> None:
        if self._process is not None and self._process.poll() is None:
            return
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        CENTRAL_LOG.parent.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ)
        env["CENTRAL_DB_PATH"] = str(self.db_path)
        env.setdefault("CENTRAL_CORS_ORIGINS", "http://127.0.0.1:5000,http://localhost:5000")
        out_handle = CENTRAL_LOG.open("a", encoding="utf-8")
        err_handle = CENTRAL_ERR_LOG.open("a", encoding="utf-8")
        self._process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "central.app:app",
             "--host", "127.0.0.1", "--port", str(self.port), "--log-level", "warning"],
            cwd=str(PROJECT_ROOT),
            env=env,
            stdout=out_handle,
            stderr=err_handle,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self._out_handle = out_handle
        self._err_handle = err_handle
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                raise RuntimeError(f"central exited early (code {self._process.returncode}); log: {CENTRAL_ERR_LOG}")
            try:
                if requests.get(f"{self.base_url}/healthz", timeout=1).json().get("status") == "ok":
                    return
            except (requests.RequestException, ValueError):
                pass
            time.sleep(0.3)
        raise RuntimeError(f"central not healthy in 30s; log: {CENTRAL_ERR_LOG}")

    def stop(self) -> None:
        process = self._process
        self._process = None
        if process is None:
            return
        try:
            process.terminate()
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        for handle in (getattr(self, "_out_handle", None), getattr(self, "_err_handle", None)):
            if handle is not None:
                try:
                    handle.close()
                except Exception:
                    pass

    def __enter__(self) -> "CentralProcess":
        self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop()
