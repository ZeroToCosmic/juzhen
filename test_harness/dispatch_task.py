"""Isolated one-click dispatch CLI. Spawns its own harness central (dedicated port + DB) by default."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HARNESS_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(HARNESS_ROOT))
sys.path.insert(0, str(HARNESS_ROOT.parent))

from harness_config import CENTRAL_DB, DEFAULT_DEVICE, DEFAULT_PORT, DEFAULT_SESSION, DEFAULT_TENANT  # noqa: E402
from central_manager import CentralProcess  # noqa: E402
from central_test_kit import dispatch, list_subtasks, pretty  # noqa: E402


def _load_json(path: str) -> dict | list:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="One-click isolated task dispatch")
    parser.add_argument("--central", default="", help="attach external central url (default: spawn isolated harness central)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--tenant", default=DEFAULT_TENANT)
    parser.add_argument("--device", default=DEFAULT_DEVICE)
    parser.add_argument("--session", default=DEFAULT_SESSION)
    parser.add_argument("--account", required=True)
    parser.add_argument("--profile", default="", help="AdsPower profile id bound to account")
    parser.add_argument("--identity", default="")
    parser.add_argument("--task-type", default="comment", choices=["publish", "browse", "comment", "like", "follow", "deploy"])
    parser.add_argument("--text", default="hello", help="comment text (task_type=comment)")
    parser.add_argument("--url", default="", help="target url (task_type=browse)")
    parser.add_argument("--strategy-json", default="")
    parser.add_argument("--elements-json", default="")
    args = parser.parse_args()

    if args.central:
        base_url = args.central
        central = None
    else:
        central = CentralProcess(args.port, CENTRAL_DB)
        central.start()
        base_url = central.base_url

    try:
        params: dict = {}
        snapshot: dict = {}
        if args.task_type == "comment":
            params = {"text": args.text, "probe": False}
            snapshot = {"params": params}
        elif args.task_type == "browse":
            strategy = _load_json(args.strategy_json) if args.strategy_json else {
                "target_url": args.url or "https://www.tiktok.com",
                "ready_element_id": "ready-1",
                "readiness_timeout_seconds": 30,
                "run_mode": "once",
                "loop_duration_minutes": 1,
                "actions": [{"id": "a1", "type": "wait", "duration_seconds": 2}],
            }
            elements = _load_json(args.elements_json) if args.elements_json else [
                {"id": "ready-1", "definition": {"locators": [{"type": "css", "value": "body"}]}}
            ]
            snapshot = {"strategy": strategy, "elements": elements, "params": {"probe": False}}

        result = dispatch(
            base_url, args.tenant, args.device, args.session,
            args.account, args.profile,
            task_type=args.task_type, params=params, config_snapshot=snapshot,
            central_db=CENTRAL_DB, tiktok_identity=args.identity,
        )
        print(pretty(result))
        print(pretty(list_subtasks(base_url, args.tenant)))
        return 0
    finally:
        if central is not None:
            central.stop()


if __name__ == "__main__":
    raise SystemExit(main())
