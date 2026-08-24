"""Isolated harness helpers: register/import/activate/dispatch against harness central DB only."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import requests

from harness_config import CENTRAL_DB, DEFAULT_DEVICE, DEFAULT_SESSION, DEFAULT_TENANT


class HarnessError(RuntimeError):
    pass


def _request(method: str, base_url: str, path: str, *, tenant: str, payload: dict | None = None, params: dict | None = None) -> dict:
    url = f"{base_url.rstrip('/')}{path}"
    headers = {"X-Tenant-ID": tenant, "Content-Type": "application/json"}
    try:
        if method == "GET":
            response = requests.get(url, params=params, headers=headers, timeout=15)
        else:
            response = requests.request(method, url, json=payload or {}, headers=headers, timeout=15)
    except requests.RequestException as exc:
        raise HarnessError(f"central unreachable: {exc}") from exc
    if response.status_code >= 400:
        raise HarnessError(f"{method} {path} -> {response.status_code}: {response.text[:400]}")
    return response.json()


def register_device(base_url: str, tenant: str, device_id: str, session_id: str) -> dict:
    return _request(
        "POST", base_url, "/api/central/devices/heartbeat", tenant=tenant,
        payload={
            "tenant_id": tenant,
            "device_id": device_id,
            "session_id": session_id,
            "agent_version": "0.1.0",
            "capabilities": {"actions": ["open", "scroll", "click", "input", "submit"], "strategy_versions": ["1.0.0"]},
            "channel": "stable",
            "max_accounts": 300,
            "used_accounts": 0,
        },
    )


def import_account(base_url: str, tenant: str, account_id: str, tiktok_identity: str = "") -> dict:
    return _request(
        "POST", base_url, "/api/central/accounts/import", tenant=tenant,
        payload={"accounts": [{"account_id": account_id, "tiktok_identity": tiktok_identity}]},
    )


def activate_account(central_db: Path | str, account_id: str, profile_id: str = "", *, tenant: str = DEFAULT_TENANT) -> None:
    db_path = Path(central_db)
    if not db_path.exists():
        raise HarnessError(f"harness central db not found: {db_path}")
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "UPDATE accounts SET deploy_status='ACTIVE', business_status='ACTIVE', profile_id=? WHERE account_id=? AND tenant_id=?",
            (profile_id, account_id, tenant),
        )
        updated = connection.total_changes
    if not updated:
        raise HarnessError(f"account not activated: {account_id} (import first, check tenant_id)")


def create_task(
    base_url: str,
    tenant: str,
    *,
    task_type: str,
    account_ids: list[str],
    params: dict | None = None,
    config_snapshot: dict | None = None,
) -> dict:
    return _request(
        "POST", base_url, "/api/central/tasks", tenant=tenant,
        payload={
            "task_type": task_type,
            "params": params or {},
            "account_ids": account_ids,
            "strategy_version": "1.0.0",
            "priority": "medium",
            "config_snapshot": config_snapshot or {},
        },
    )


def scheduler_tick(base_url: str, tenant: str) -> dict:
    return _request("POST", base_url, "/api/central/scheduler/tick", tenant=tenant)


def list_subtasks(base_url: str, tenant: str) -> dict:
    return _request("GET", base_url, "/api/central/subtasks", tenant=tenant)


def dispatch(
    base_url: str,
    tenant: str,
    device_id: str,
    session_id: str,
    account_id: str,
    profile_id: str,
    *,
    task_type: str = "comment",
    params: dict | None = None,
    config_snapshot: dict | None = None,
    central_db: Path | str = CENTRAL_DB,
    tiktok_identity: str = "",
) -> dict:
    register_device(base_url, tenant, device_id, session_id)
    import_account(base_url, tenant, account_id, tiktok_identity)
    activate_account(central_db, account_id, profile_id, tenant=tenant)
    task = create_task(base_url, tenant, task_type=task_type, account_ids=[account_id], params=params, config_snapshot=config_snapshot)
    tick = scheduler_tick(base_url, tenant)
    return {"task": task, "tick": tick}


def pretty(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2)
