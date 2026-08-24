"""Isolated virtual central web app: visual dispatch + agent task list. Own port, own central, own DBs."""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

HARNESS_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS_ROOT))
sys.path.insert(0, str(HARNESS_ROOT.parent))

from flask import Flask, jsonify, render_template, request  # noqa: E402

from harness_config import (  # noqa: E402
    AGENT_DB,
    CENTRAL_DB,
    DEFAULT_DEVICE,
    DEFAULT_PORT,
    DEFAULT_SESSION,
    DEFAULT_TENANT,
)
from central_manager import CentralProcess  # noqa: E402
from central_test_kit import activate_account, create_task, import_account, register_device, scheduler_tick  # noqa: E402
from agent.client import CentralClient  # noqa: E402
from agent.protocol import StubExecutor  # noqa: E402
from agent.task_store import TaskStore  # noqa: E402
from agent.worker import AgentWorker  # noqa: E402

app = Flask(__name__)

central = CentralProcess(DEFAULT_PORT, CENTRAL_DB)
store = TaskStore(AGENT_DB)
store.initialize()

_lock = threading.RLock()
_worker: AgentWorker | None = None
_worker_thread: threading.Thread | None = None
_agent_running = False
_agent_executor = "stub"
_log: list[str] = []


def log(message: str) -> None:
    with _lock:
        _log.append(message)
        del _log[:-500]


def _start_central() -> None:
    try:
        central.start()
        log(f"内置中控已启动 {central.base_url} (DB: {CENTRAL_DB})")
    except Exception as exc:
        log(f"中控启动失败: {exc}")


@app.before_request
def ensure_central() -> None:
    if central._process is None or central._process.poll() is not None:
        threading.Thread(target=_start_central, daemon=True).start()


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/status")
def status():
    central_ok = central._process is not None and central._process.poll() is None
    return jsonify({
        "central": {"running": central_ok, "url": central.base_url, "db": str(CENTRAL_DB)},
        "agent": {"running": _agent_running, "executor": _agent_executor, "db": str(AGENT_DB)},
        "log": list(_log),
    })


@app.post("/api/register")
def api_register():
    payload = request.get_json(force=True)
    register_device(
        central.base_url,
        payload.get("tenant", DEFAULT_TENANT),
        payload.get("device", DEFAULT_DEVICE),
        payload.get("session", DEFAULT_SESSION),
    )
    log("设备已注册")
    return jsonify({"ok": True})


@app.post("/api/import-activate")
def api_import_activate():
    payload = request.get_json(force=True)
    tenant = payload.get("tenant", DEFAULT_TENANT)
    account = payload.get("account", "")
    if not account:
        return jsonify({"error": "account_id 必填"}), 400
    import_account(central.base_url, tenant, account, payload.get("identity", ""))
    activate_account(CENTRAL_DB, account, payload.get("profile", ""), tenant=tenant)
    log(f"账号 {account} 已导入并激活")
    return jsonify({"ok": True})


@app.post("/api/dispatch")
def api_dispatch():
    payload = request.get_json(force=True)
    tenant = payload.get("tenant", DEFAULT_TENANT)
    account = payload.get("account", "")
    task_type = payload.get("task_type", "comment")
    if not account:
        return jsonify({"error": "account_id 必填"}), 400
    try:
        snapshot = _build_snapshot(payload, task_type)
    except (json.JSONDecodeError, TypeError) as exc:
        return jsonify({"error": f"JSON 错误: {exc}"}), 400
    created = create_task(
        central.base_url, tenant,
        task_type=task_type,
        account_ids=[account],
        params=snapshot.get("params", {}),
        config_snapshot=snapshot,
    )
    tick = scheduler_tick(central.base_url, tenant)
    log(f"任务已下发 task_id={created.get('task_id')} status={created.get('status')} tick={tick}")
    return jsonify({"task": created, "tick": tick})


def _build_snapshot(payload: dict, task_type: str) -> dict:
    params = {"text": payload.get("text", ""), "probe": False}
    if task_type == "browse":
        strategy = json.loads(payload.get("strategy_json", ""))
        elements = json.loads(payload.get("elements_json", ""))
        return {"strategy": strategy, "elements": elements, "params": params}
    return {"params": params}


def _make_executor(kind: str):
    if kind == "real":
        import asyncio
        import os
        from adspower import AdsPowerController
        from agent.execution_v2_executor import ExecutionV2Executor
        from execution_v2.session import PlaywrightSessionFactory

        controller = AdsPowerController(
            base_url=os.getenv("ADSPOWER_BASE_URL"),
            api_key=os.getenv("ADSPOWER_API_KEY", ""),
        )

        async def start_playwright():
            from playwright.async_api import async_playwright
            return await async_playwright().start()

        return ExecutionV2Executor(controller, PlaywrightSessionFactory(asyncio.run(start_playwright())))
    return StubExecutor()


@app.post("/api/agent/start")
def api_agent_start():
    global _worker, _worker_thread, _agent_running, _agent_executor
    with _lock:
        if _agent_running:
            return jsonify({"ok": True, "running": True})
        payload = request.get_json(force=True)
        kind = payload.get("executor", "stub")
        try:
            executor = _make_executor(kind)
        except Exception as exc:
            log(f"真实执行器不可用，退回 stub: {exc}")
            executor = StubExecutor()
            kind = "stub"
        client = CentralClient(
            base_url=central.base_url,
            tenant_id=payload.get("tenant", DEFAULT_TENANT),
            device_id=payload.get("device", DEFAULT_DEVICE),
            session_id=payload.get("session", DEFAULT_SESSION),
        )
        _worker = AgentWorker(client, executor, store=store)
        _worker.start()
        _worker_thread = threading.Thread(target=_worker.run_forever, daemon=True)
        _worker_thread.start()
        _agent_running = True
        _agent_executor = kind
        log(f"Agent 已启动 (executor={kind})")
    return jsonify({"ok": True, "running": True, "executor": kind})


@app.post("/api/agent/stop")
def api_agent_stop():
    global _worker, _agent_running
    with _lock:
        if _worker is not None:
            _worker.stop()
        _agent_running = False
        log("Agent 已停止")
    return jsonify({"ok": True, "running": False})


@app.get("/api/tasks")
def api_tasks():
    return jsonify({"tasks": store.list_tasks()})


def main() -> None:
    port = int(__import__("os").getenv("HARNESS_WEB_PORT", "8322"))
    _start_central()
    app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
