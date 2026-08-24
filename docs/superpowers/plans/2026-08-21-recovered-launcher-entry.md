# Recovered Launcher Entry Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the existing one-click Windows entry start the recovered new-UI launcher instead of the root workspace's old launcher.

**Architecture:** Keep `start_console.cmd` unchanged. Update `start_console.vbs` to resolve a recovered runtime directory, reuse the root `.venv` Python, validate the recovered launcher, set the child working directory to the recovered runtime, and launch it hidden.

**Tech Stack:** VBScript, Windows Script Host, Python pytest.

## Global Constraints

- Modify only the one-click entry and its focused tests.
- Reuse root `.venv/Scripts/pythonw.exe`.
- Run `work/recovery-autostash-38e10b6/launcher.py` with that directory as `shell.CurrentDirectory`.
- Never fall back to the root `launcher.py`.
- Do not modify or move runtime databases, logs, evidence, `.env`, or `config.json`.

---

### Task 1: Redirect the One-Click Entry

**Files:**
- Modify: `tests/test_console.py:169`
- Modify: `start_console.vbs:3`

**Interfaces:**
- Consumes: root project path derived from `WScript.ScriptFullName`
- Produces: hidden launch command using root `pythonw.exe`, recovered `launcher.py`, and recovered working directory

- [ ] **Step 1: Add failing path and working-directory assertions**

Extend `test_one_click_start_script_uses_hidden_pythonw_entry` with:

```python
assert 'work\\recovery-autostash-38e10b6' in script
assert 'filesystem.folderexists(runtimeroot)' in script
assert 'filesystem.buildpath(runtimeroot, "launcher.py")' in script
assert 'shell.currentdirectory = runtimeroot' in script
```

- [ ] **Step 2: Run the focused test and verify failure**

Run:

```powershell
& '.\.venv\Scripts\python.exe' -m pytest tests/test_console.py::test_one_click_start_script_uses_hidden_pythonw_entry -q
```

Expected: fail because the current script has no recovered runtime path.

- [ ] **Step 3: Update the VBScript entry**

Use this path setup and validation:

```vbscript
Dim shell, filesystem, projectRoot, runtimeRoot, pythonwPath, launcherPath, command

projectRoot = filesystem.GetParentFolderName(WScript.ScriptFullName)
runtimeRoot = filesystem.BuildPath(projectRoot, "work\recovery-autostash-38e10b6")
pythonwPath = filesystem.BuildPath(projectRoot, ".venv\Scripts\pythonw.exe")
launcherPath = filesystem.BuildPath(runtimeRoot, "launcher.py")

If Not filesystem.FolderExists(runtimeRoot) Then
    MsgBox "Recovered runtime is missing. Restore the recovered workspace before starting.", 16, "Launcher startup failed"
    WScript.Quit 1
End If
```

Retain the existing Python and launcher file checks, then set:

```vbscript
shell.CurrentDirectory = runtimeRoot
```

- [ ] **Step 4: Run focused tests**

Run:

```powershell
& '.\.venv\Scripts\python.exe' -m pytest tests/test_console.py::test_one_click_start_script_uses_hidden_pythonw_entry tests/test_console.py::test_hidden_entry_vbs_parses_with_windows_script_host -q
```

Expected: both tests pass. If Windows Script Host execution is sandbox-blocked, separately verify the static test passes and report the environment restriction.

- [ ] **Step 5: Perform a real restart verification**

Stop the currently managed recovered service set, run `start_console.vbs`, and verify:

```text
one listener on 127.0.0.1:5000
/console/overview = 200
/console/page-elements = 200
/console/receipts = 200
/api/browser-v2/elements count = 8
/api/browser-v2/history count = 14
Campaign lease contains recovered project fingerprint
Campaign queue count = 0
```

- [ ] **Step 6: Commit documentation, test, and entry change**

Run:

```powershell
git add start_console.vbs tests/test_console.py docs/superpowers/specs/2026-08-21-recovered-launcher-entry-design.md docs/superpowers/plans/2026-08-21-recovered-launcher-entry.md
git commit -m "fix(launcher): start recovered runtime" -m "Prevent the root one-click entry from stopping the new UI and then starting the old Campaign Worker against the recovered lease."
```

Expected: one focused commit. If repository ACL denies `.git/index.lock`, leave files unstaged and report the blocker without changing ACLs.
