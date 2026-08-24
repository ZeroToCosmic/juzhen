"""Isolated test harness config. All state lives under test_harness/state, never touches real data/."""

from __future__ import annotations

import os
from pathlib import Path

HARNESS_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = HARNESS_ROOT.parent
STATE_DIR = Path(os.getenv("HARNESS_STATE_DIR", HARNESS_ROOT / "state"))
LOG_DIR = Path(os.getenv("HARNESS_LOG_DIR", HARNESS_ROOT / "logs"))

DEFAULT_PORT = int(os.getenv("HARNESS_PORT", "8321"))
CENTRAL_DB = STATE_DIR / "central.db"
AGENT_DB = STATE_DIR / "agent_tasks.db"
CENTRAL_LOG = LOG_DIR / "central.out.log"
CENTRAL_ERR_LOG = LOG_DIR / "central.err.log"

DEFAULT_TENANT = "tenant-default"
DEFAULT_DEVICE = "win-01"
DEFAULT_SESSION = "sess-1"
