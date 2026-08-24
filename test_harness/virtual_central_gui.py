"""Isolated virtual central test GUI: spawns its own central (dedicated port + DB), dispatches tasks, watches agent task list."""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path
from tkinter import BOTH, END, X, StringVar, Text, Tk, ttk, messagebox

HARNESS_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS_ROOT))
sys.path.insert(0, str(HARNESS_ROOT.parent))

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

DEFAULT_STRATEGY = {
    "target_url": "https://www.tiktok.com",
    "ready_element_id": "ready-1",
    "readiness_timeout_seconds": 30,
    "run_mode": "once",
    "loop_duration_minutes": 1,
    "actions": [{"id": "a1", "type": "wait", "duration_seconds": 2}],
}
DEFAULT_ELEMENTS = [{"id": "ready-1", "definition": {"locators": [{"type": "css", "value": "body"}]}}]


class VirtualCentralGUI:
    def __init__(self, root: Tk, port: int = DEFAULT_PORT):
        self.root = root
        self.worker: AgentWorker | None = None
        self.worker_thread: threading.Thread | None = None
        self.agent_running = False
        self.store = TaskStore(AGENT_DB)
        self.store.initialize()
        self.central = CentralProcess(port, CENTRAL_DB)
        self._build()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(200, self._start_central)
        self.root.after(2000, self._poll_tasks)

    def _start_central(self) -> None:
        def target():
            try:
                self.central.start()
                self.root.after(0, lambda: self.status_var.set(
                    f"中控(内置) {self.central.base_url} 运行中, DB: {CENTRAL_DB}"))
                self.root.after(0, lambda: self.log("内置中控已启动"))
            except Exception as exc:
                self.root.after(0, lambda: self.log(f"中控启动失败: {exc}"))

        threading.Thread(target=target, daemon=True).start()

    def _build(self) -> None:
        self.root.title("虚拟中控测试台（隔离）")
        self.root.geometry("980x720")
        self.root.minsize(900, 640)

        self.central_url = StringVar(value=f"http://127.0.0.1:{DEFAULT_PORT}")
        self.tenant = StringVar(value=DEFAULT_TENANT)
        self.device = StringVar(value=DEFAULT_DEVICE)
        self.session = StringVar(value=DEFAULT_SESSION)
        self.account = StringVar(value="acc-1")
        self.profile = StringVar(value="")
        self.identity = StringVar(value="@test")
        self.task_type = StringVar(value="comment")
        self.text = StringVar(value="hello from virtual central")
        self.strategy_json = StringVar(value=json.dumps(DEFAULT_STRATEGY, ensure_ascii=False, indent=2))
        self.elements_json = StringVar(value=json.dumps(DEFAULT_ELEMENTS, ensure_ascii=False, indent=2))
        self.executor_kind = StringVar(value="stub")

        notebook = ttk.Notebook(self.root)
        notebook.pack(fill=BOTH, expand=True, padx=10, pady=(10, 4))

        dispatch_tab = ttk.Frame(notebook)
        agent_tab = ttk.Frame(notebook)
        notebook.add(dispatch_tab, text="任务下发")
        notebook.add(agent_tab, text="本机 Agent 任务")

        self._build_dispatch(dispatch_tab)
        self._build_agent(agent_tab)
        self._build_log(self.root)

    def _row(self, parent, label, variable, *, width=44):
        ttk.Label(parent, text=label).grid(sticky="w", padx=(10, 6), pady=3)
        ttk.Entry(parent, textvariable=variable, width=width).grid(sticky="ew", padx=(10, 10), pady=3)
        parent.columnconfigure(1, weight=1)

    def _build_dispatch(self, tab: ttk.Frame) -> None:
        self.status_var = StringVar(value="中控启动中...")
        ttk.Label(tab, textvariable=self.status_var).pack(anchor="w", padx=10, pady=(6, 0))

        central_frame = ttk.LabelFrame(tab, text="中控（内置进程，独立 DB）")
        central_frame.pack(fill=X, padx=8, pady=4)
        central_frame.columnconfigure(1, weight=1)
        self._row(central_frame, "中控地址", self.central_url)
        self._row(central_frame, "租户", self.tenant)
        self._row(central_frame, "设备 ID", self.device)
        self._row(central_frame, "会话 ID", self.session)

        account_frame = ttk.LabelFrame(tab, text="账号（导入后自动激活，仅写隔离库）")
        account_frame.pack(fill=X, padx=8, pady=4)
        account_frame.columnconfigure(1, weight=1)
        self._row(account_frame, "账号 ID", self.account)
        self._row(account_frame, "AdsPower 窗口(profile_id)", self.profile)
        self._row(account_frame, "TikTok 身份", self.identity)

        task_frame = ttk.LabelFrame(tab, text="任务参数")
        task_frame.pack(fill=X, padx=8, pady=4)
        task_frame.columnconfigure(1, weight=1)
        ttk.Label(task_frame, text="任务类型").grid(row=0, column=0, sticky="w", padx=(10, 6), pady=3)
        ttk.Combobox(task_frame, textvariable=self.task_type, values=["comment", "browse", "like", "follow", "publish", "deploy"], width=20).grid(row=0, column=1, sticky="ew", padx=(10, 10), pady=3)
        self._row(task_frame, "文案(text)", self.text)
        ttk.Label(task_frame, text="strategy 快照 JSON (browse)").grid(row=2, column=0, sticky="nw", padx=(10, 6), pady=3)
        strategy_box = Text(task_frame, height=9, width=60)
        strategy_box.grid(row=2, column=1, sticky="ew", padx=(10, 10), pady=3)
        strategy_box.insert("1.0", self.strategy_json.get())
        self.strategy_text = strategy_box
        ttk.Label(task_frame, text="elements 快照 JSON (browse)").grid(row=3, column=0, sticky="nw", padx=(10, 6), pady=3)
        elements_box = Text(task_frame, height=5, width=60)
        elements_box.grid(row=3, column=1, sticky="ew", padx=(10, 10), pady=3)
        elements_box.insert("1.0", self.elements_json.get())
        self.elements_text = elements_box

        actions = ttk.Frame(tab)
        actions.pack(fill=X, padx=8, pady=6)
        ttk.Button(actions, text="注册设备", command=self._register_device).pack(side="left")
        ttk.Button(actions, text="导入并激活账号", command=self._import_activate).pack(side="left", padx=6)
        ttk.Button(actions, text="下发任务 + 调度", command=self._dispatch).pack(side="left", padx=6)
        ttk.Button(actions, text="一键全流程", command=self._one_shot).pack(side="left", padx=6)

    def _build_agent(self, tab: ttk.Frame) -> None:
        control = ttk.Frame(tab)
        control.pack(fill=X, padx=8, pady=6)
        ttk.Label(control, text="执行器").pack(side="left")
        ttk.Combobox(control, textvariable=self.executor_kind, values=["stub", "real(AdsPower)"], width=16).pack(side="left", padx=6)
        self.start_button = ttk.Button(control, text="启动 Agent", command=self._start_agent)
        self.start_button.pack(side="left", padx=6)
        self.stop_button = ttk.Button(control, text="停止 Agent", command=self._stop_agent, state="disabled")
        self.stop_button.pack(side="left")
        self.agent_status = StringVar(value="Agent 未启动")
        ttk.Label(control, textvariable=self.agent_status).pack(side="right")

        self.tree = ttk.Treeview(tab, columns=("subtask", "account", "profile", "status", "received", "result"), show="headings", height=16)
        for col, title, width in (
            ("subtask", "子任务 ID", 200), ("account", "账号", 90), ("profile", "窗口", 80),
            ("status", "状态", 90), ("received", "接收时间", 170), ("result", "结果", 200),
        ):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width)
        self.tree.pack(fill=BOTH, expand=True, padx=8, pady=6)
        ttk.Label(tab, text=f"Agent 本机任务库: {AGENT_DB}（隔离，不碰真实 data/）").pack(anchor="w", padx=10, pady=(0, 6))

    def _build_log(self, parent) -> None:
        frame = ttk.LabelFrame(parent, text="日志")
        frame.pack(fill=X, padx=10, pady=(0, 10))
        self.log_text = Text(frame, height=8)
        self.log_text.pack(fill=X, padx=6, pady=6)

    def log(self, message: str) -> None:
        self.log_text.insert(END, f"{message}\n")
        self.log_text.see(END)

    def _run(self, fn, success: str):
        def target():
            try:
                fn()
                self.root.after(0, lambda: self.log(success))
            except Exception as exc:
                self.root.after(0, lambda: self.log(f"失败: {exc}"))

        threading.Thread(target=target, daemon=True).start()

    def _config(self):
        return (
            self.central_url.get().strip(), self.tenant.get().strip(),
            self.device.get().strip(), self.session.get().strip(),
        )

    def _snapshot(self) -> dict:
        params = {"text": self.text.get().strip(), "probe": False}
        if self.task_type.get() == "browse":
            strategy = json.loads(self.strategy_text.get("1.0", END))
            elements = json.loads(self.elements_text.get("1.0", END))
            return {"strategy": strategy, "elements": elements, "params": params}
        return {"params": params}

    def _register_device(self):
        base, tenant, device, session = self._config()
        self._run(lambda: register_device(base, tenant, device, session), f"设备 {device} 已注册/心跳")

    def _import_activate(self):
        base, tenant, device, session = self._config()
        account = self.account.get().strip()
        profile = self.profile.get().strip()
        identity = self.identity.get().strip()
        if not account:
            messagebox.showerror("配置不完整", "填写账号 ID")
            return

        def task():
            import_account(base, tenant, account, identity)
            activate_account(CENTRAL_DB, account, profile, tenant=tenant)

        self._run(task, f"账号 {account} 已导入并激活 (profile={profile or '未绑定'})")

    def _dispatch(self):
        base, tenant, device, session = self._config()
        account = self.account.get().strip()
        task_type = self.task_type.get().strip()
        try:
            snapshot = self._snapshot()
        except (json.JSONDecodeError, TypeError) as exc:
            messagebox.showerror("JSON 错误", str(exc))
            return

        def task():
            created = create_task(base, tenant, task_type=task_type, account_ids=[account], params=snapshot.get("params", {}), config_snapshot=snapshot)
            tick = scheduler_tick(base, tenant)
            self.log(f"task_id={created.get('task_id')} status={created.get('status')} tick={tick}")

        self._run(task, f"任务已下发 (type={task_type})")

    def _one_shot(self):
        self._register_device()
        self._import_activate()
        self._dispatch()

    def _make_executor(self):
        if self.executor_kind.get() == "real(AdsPower)":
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

            playwright = asyncio.run(start_playwright())
            return ExecutionV2Executor(controller, PlaywrightSessionFactory(playwright))
        return StubExecutor()

    def _start_agent(self):
        if self.agent_running:
            return
        base, tenant, device, session = self._config()
        try:
            executor = self._make_executor()
        except Exception as exc:
            self.log(f"真实执行器不可用，退回 stub: {exc}")
            executor = StubExecutor()
        client = CentralClient(base_url=base, tenant_id=tenant, device_id=device, session_id=session)
        self.worker = AgentWorker(client, executor, store=self.store)
        self.worker.start()
        self.worker_thread = threading.Thread(target=self.worker.run_forever, daemon=True)
        self.worker_thread.start()
        self.agent_running = True
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.agent_status.set(f"Agent 运行中 ({self.executor_kind.get()})")
        self.log("Agent 已启动：心跳 + 拉取 + 本机任务库执行")

    def _stop_agent(self):
        if self.worker is not None:
            self.worker.stop()
        self.agent_running = False
        self.start_button.configure(state="normal")
        self.stop_button.configure(state="disabled")
        self.agent_status.set("Agent 已停止")

    def _poll_tasks(self):
        if self.agent_running:
            try:
                rows = self.store.list_tasks()
                self.tree.delete(*self.tree.get_children())
                for row in rows:
                    result = row.get("result") or {}
                    summary = ""
                    if isinstance(result, dict):
                        summary = str(result.get("result_data") or result.get("error_code") or "")
                    self.tree.insert("", END, values=(
                        row.get("subtask_id", ""), row.get("account_id", ""),
                        row.get("profile_id", ""), row.get("status", ""),
                        row.get("received_at", ""), summary[:60],
                    ))
            except Exception as exc:
                self.log(f"任务列表刷新失败: {exc}")
        self.root.after(2000, self._poll_tasks)

    def _on_close(self):
        self._stop_agent()
        try:
            self.central.stop()
        except Exception:
            pass
        self.root.destroy()


def main() -> None:
    root = Tk()
    VirtualCentralGUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
