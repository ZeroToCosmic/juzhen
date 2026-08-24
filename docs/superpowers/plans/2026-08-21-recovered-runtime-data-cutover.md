# Recovered Runtime Data Cutover Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Copy the complete original Agent runtime data into the recovered new-UI workspace without modifying the original data, then run and verify only the recovered services.

**Architecture:** Perform a full service quiescence first. Create independent backups and SQLite-consistent snapshots, archive the recovered workspace's temporary data, copy non-database state, restore databases through SQLite Backup API, then start only the recovered supervisors and validate both data visibility and write isolation.

**Tech Stack:** Windows PowerShell, Python 3.13 `sqlite3` Backup API, Flask, Redis/RQ, SQLite, `robocopy`.

## Global Constraints

- Original workspace data is the only source of truth.
- The original workspace must remain unchanged after cutover and serve as the rollback source.
- Do not copy a SQLite `.db` file without accounting for its WAL; use SQLite Backup API.
- Do not merge the recovered workspace's temporary records.
- `.env`, `config.json`, databases, logs, evidence, and backups must not be added to Git.
- Run only one Flask instance and one effective instance of each Worker after cutover.

---

### Task 1: Capture Baseline and Quiesce Both Runtimes

**Files:**
- Read: `accounts.db`
- Read: `data/**/*.db`
- Read: `work/recovery-autostash-38e10b6/accounts.db`
- Read: `work/recovery-autostash-38e10b6/data/**/*.db`

**Interfaces:**
- Consumes: current process list, TCP listeners, Redis queue state, current database row counts
- Produces: a baseline report and a confirmed no-writer state

- [ ] **Step 1: Capture source row-count and integrity baseline**

Run a read-only Python query over every original SQLite database. Record `PRAGMA integrity_check`, table counts, file size, and modification time. The baseline must include `accounts=7`, `elements=8`, `execution_jobs=14`, `comment_templates=6`, `collection_runs>=1867`, and `tracked_accounts=150`.

- [ ] **Step 2: Verify Campaign queue is safe to stop**

Run:

```powershell
& '.\.venv\Scripts\python.exe' -c 'import redis; from rq import Queue,Worker; c=redis.Redis.from_url("redis://127.0.0.1:6379/0",decode_responses=True); q=Queue("browser_v2_comment_campaign",connection=c); print(q.count); print([(w.name,w.get_state(),w.get_current_job_id()) for w in Worker.all(connection=c,queue=q)])'
```

Expected: queue count `0`; no effective Worker has a current job.

- [ ] **Step 3: Stop the recovered supervisor session gracefully**

Send `Ctrl+C` to the active recovered headless supervisor session and wait for `STOP_REQUESTED`. Confirm its Flask and three Worker child processes exit.

- [ ] **Step 4: Stop remaining original-workspace Python services**

Stop only Python/Pythonw processes previously identified as belonging to this workspace. Re-read process state immediately before stopping; do not terminate Redis itself or unrelated Python processes.

- [ ] **Step 5: Verify quiescence**

Run TCP, Redis, and file timestamp checks. Expected:

```text
127.0.0.1:5000 has no listener
Campaign queue has no running job
Original and recovered DB/JSON sizes and mtimes remain unchanged across two samples
```

### Task 2: Create Independent Pre-Cutover Backups

**Files:**
- Create: `work/data-cutover-backups/<timestamp>/original/**`
- Create: `work/data-cutover-backups/<timestamp>/recovery/**`
- Create: `work/data-cutover-backups/<timestamp>/manifest.json`

**Interfaces:**
- Consumes: quiescent original and recovered state from Task 1
- Produces: independently restorable original and recovery backups plus a hash/count manifest

- [ ] **Step 1: Create a timestamped backup root**

Use an absolute path under `work/data-cutover-backups`. Resolve it and verify it remains inside the workspace before writing.

- [ ] **Step 2: Back up non-database state**

Copy the following from both runtimes while excluding `*.db`, `*.db-wal`, and `*.db-shm` from recursive data copies:

```text
data/**
logs/**
.env
config.json
```

Use `robocopy /E /COPY:DAT /DCOPY:DAT /R:2 /W:1`; accept exit codes `0` through `7` only.

- [ ] **Step 3: Back up every SQLite database consistently**

Use `sqlite3.Connection.backup()` from each source database to the corresponding backup-relative path. Include root `accounts.db` and every `data/**/*.db` database. Do not copy `-wal` or `-shm` files separately.

- [ ] **Step 4: Validate backups**

Run `PRAGMA integrity_check` on every backed-up database and compare table counts with Task 1. Generate SHA-256 hashes for all backup files and save paths, sizes, mtimes, hashes, and table counts in `manifest.json`.

Expected: every integrity result is `ok`; original backup counts match the source baseline.

### Task 3: Replace Recovered Temporary State with Source Snapshots

**Files:**
- Move: `work/recovery-autostash-38e10b6/data` to `work/recovery-autostash-38e10b6/data.pre-cutover-<timestamp>`
- Move: `work/recovery-autostash-38e10b6/accounts.db` to `work/recovery-autostash-38e10b6/accounts.pre-cutover-<timestamp>.db`
- Move: `work/recovery-autostash-38e10b6/logs` to `work/recovery-autostash-38e10b6/logs.pre-cutover-<timestamp>`
- Create: `work/recovery-autostash-38e10b6/data/**`
- Create: `work/recovery-autostash-38e10b6/accounts.db`
- Create: `work/recovery-autostash-38e10b6/logs/**`

**Interfaces:**
- Consumes: validated original backup and the quiescent recovered runtime
- Produces: recovered runtime containing a complete source-data copy and archived temporary state

- [ ] **Step 1: Validate all move targets**

Resolve each source and destination absolute path. Confirm every path is a direct child of `work/recovery-autostash-38e10b6`; abort if any path escapes that directory or a destination already exists.

- [ ] **Step 2: Archive recovered temporary state**

Use `Move-Item -LiteralPath` for the exact `data`, `accounts.db`, and `logs` paths. These moves are recoverable and must occur only after Task 2 succeeds.

- [ ] **Step 3: Copy original non-database state**

Create a fresh recovered `data` directory. Copy original `data/**` and root `logs/**`, excluding SQLite database, WAL, and SHM files. Copy `.env` and `config.json` with `Copy-Item -LiteralPath`.

- [ ] **Step 4: Restore original SQLite state into recovered paths**

For root `accounts.db` and each original `data/**/*.db`, use SQLite Backup API to create the equivalent recovered destination. Create parent directories before opening the destination database.

- [ ] **Step 5: Validate the cutover data while services remain stopped**

Run integrity and row-count checks against recovered databases. Expected:

```text
accounts = 7
elements = 8
execution_jobs = 14
action_results = 89
comment_templates = 6
collection_runs >= 1867
tracked_accounts = 150
all integrity_check results = ok
```

Also verify original file hashes and mtimes still match the Task 2 manifest.

### Task 4: Start Only the Recovered Runtime and Verify Isolation

**Files:**
- Read/write by services: `work/recovery-autostash-38e10b6/data/**`
- Must remain unchanged: `accounts.db`, `data/**`, `logs/**` in the original workspace
- Read: `work/recovery-autostash-38e10b6/data/logs/*.log`

**Interfaces:**
- Consumes: validated recovered data from Task 3
- Produces: a running new-UI Agent using recovered data with proven source isolation

- [ ] **Step 1: Record original source hashes and mtimes immediately before startup**

Hash the original `accounts.db`, every original `data/**/*.db`, and mutable JSON files. Save this post-copy baseline in the cutover backup directory.

- [ ] **Step 2: Start the four recovered supervisors**

Start `FlaskServiceSupervisor`, `StatisticsWorkerSupervisor`, `SelectorProbeWorkerSupervisor`, and `CommentCampaignWorkerSupervisor` from the recovered project root with:

```text
LOCAL_DIRECT_MODE=1
APP_CONFIG_PATH=<recovered-root>/config.json
PUBLISH_WORKER_ENABLED=1
```

Expected: all four supervisor states report `running=True`.

- [ ] **Step 3: Verify new UI pages and source data visibility**

Request and verify HTTP 200 plus native marker for:

```text
/console/overview
/console/actions
/console/actions/comment-trees
/console/page-elements
/console/receipts
/console/publishing
/console/collection/results
```

Verify through API or direct read-only stores that the original elements, execution records, comment trees, collection results, content data, logs, and evidence are visible.

- [ ] **Step 4: Verify process and queue uniqueness**

Expected:

```text
one listener on 127.0.0.1:5000
one effective Campaign lease with recovered project fingerprint
Campaign queue count = 0
no effective Worker has a current job
```

- [ ] **Step 5: Verify write isolation**

Allow a recovered Worker health write or create one identifiable local debug record. Confirm a recovered data file changes while all original source hashes and mtimes remain unchanged.

- [ ] **Step 6: Run final read-only review**

Review the cutover manifest, service states, HTTP results, database counts, integrity results, and source-isolation check. If any blocking result fails, stop recovered services and follow the design document's rollback procedure.

### Task 5: Commit Documentation Only

**Files:**
- Add: `docs/superpowers/specs/2026-08-21-recovered-runtime-data-cutover-design.md`
- Add: `docs/superpowers/plans/2026-08-21-recovered-runtime-data-cutover.md`

**Interfaces:**
- Consumes: completed cutover evidence
- Produces: auditable design and implementation plan without runtime data in Git

- [ ] **Step 1: Confirm no runtime data is staged**

Run:

```powershell
git diff --cached --name-only
```

Expected: only the two documentation files are listed.

- [ ] **Step 2: Commit the documentation**

Run:

```powershell
git add docs/superpowers/specs/2026-08-21-recovered-runtime-data-cutover-design.md docs/superpowers/plans/2026-08-21-recovered-runtime-data-cutover.md
git commit -m "docs: define runtime data cutover" -m "Preserve the original workspace as an untouched rollback source. Use a full service stop and SQLite-consistent snapshots before the recovered runtime starts on copied production data."
```

Expected: one documentation-only commit. If repository ACL still denies `.git/index.lock`, leave both files untracked and report the exact blocker; do not change ACLs automatically.
