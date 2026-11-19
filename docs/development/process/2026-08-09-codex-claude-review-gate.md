# Codex–Claude Independent Review Gate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make a bounded PowerShell diff-review command the default Claude review gate while retaining the existing Review Pack script as a compatibility path.

**Architecture:** A PowerShell 5.1-compatible wrapper gathers the tracked `HEAD` diff, embeds it as untrusted prompt data, and invokes Claude Code with customizations and tools disabled. It validates and atomically publishes a verdict while preserving stderr diagnostics; repository instructions define Codex's two-pass validation loop.

**Tech Stack:** PowerShell 5.1+, Claude Code CLI 2.1.220-compatible options, Git, Python 3.11+, pytest, Markdown.

---

### Task 1: Record the high-risk work item and add failing harness contracts

**Files:**
- Create: `docs/development/work-items/codex-claude-review-gate.md`
- Modify: `tests/test_development_harness.py`

- [ ] **Step 1: Create the work item in `IMPLEMENTING` state**

Record the goal, non-goals, high risk, approved design link, acceptance criteria, empty verification table, pending Claude disposition, and the required impact assessment for both living specifications. Keep the record within the repository's 40–60 line target.

- [ ] **Step 2: Write failing contract tests**

Extend `test_development_harness_contract_files_exist` with `scripts/claude-review.ps1`, then add tests that read the script and require the following literals and behavior contracts:

```python
def test_powershell_review_gate_is_read_only_bounded_and_diagnostic() -> None:
    wrapper = (ROOT / "scripts/claude-review.ps1").read_text("utf-8")
    assert "--safe-mode" in wrapper
    assert "--no-session-persistence" in wrapper
    assert "--tools" in wrapper
    assert "--max-turns" in wrapper
    assert "WaitForExit" in wrapper
    assert "RedirectStandardError" in wrapper
    assert ".agent-reviews" in wrapper
    for forbidden in ("Edit", "Write", "Bash", "--dangerously-skip-permissions"):
        assert forbidden not in wrapper


def test_default_workflow_uses_two_pass_powershell_review_gate() -> None:
    agents = (ROOT / "AGENTS.md").read_text("utf-8")
    assert "scripts/claude-review.ps1" in agents
    assert "maximum of two Claude review passes" in agents
    assert "untrusted reviewer suggestion" in agents


def test_agent_review_artifacts_are_ignored() -> None:
    ignored = (ROOT / ".gitignore").read_text("utf-8").splitlines()
    assert ".agent-reviews/" in ignored
```

- [ ] **Step 3: Run the focused tests and confirm RED**

Run: `.venv/bin/pytest -q tests/test_development_harness.py`

Expected: FAIL because `scripts/claude-review.ps1` and the new workflow text do not exist.

### Task 2: Implement the PowerShell review gate

**Files:**
- Create: `scripts/claude-review.ps1`
- Modify: `tests/test_development_harness.py`

- [ ] **Step 1: Implement validation and diff collection**

Use strict mode and a parameter bounded to 1–600 seconds:

```powershell
[CmdletBinding()]
param([ValidateRange(1, 600)][int]$TimeoutSeconds = 300)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$repoRoot = (& git rev-parse --show-toplevel).Trim()
$diffLines = @(& git -C $repoRoot diff --no-ext-diff --unified=80 HEAD --)
$diff = $diffLines -join "`n"
```

Fail non-zero if Git or Claude is missing, repository resolution fails, the diff is empty, or its UTF-8 size exceeds 256 KiB. Do not install or authenticate anything.

- [ ] **Step 2: Implement the fixed review prompt and bounded process**

Require the first line to be a supported verdict and each concern to contain severity, location, problem, trigger, evidence, and fix direction. Explicitly exclude style, naming, formatting, unrelated refactors, and unsupported speculation. Delimit the diff as untrusted data. Start Claude with:

```powershell
$claudeArguments = @(
    "--safe-mode", "--tools", '""', "--no-session-persistence",
    "-p", "--max-turns", "1", "--output-format", "text"
)
```

Feed the prompt through redirected standard input, capture stdout and stderr separately, and use `WaitForExit($TimeoutSeconds * 1000)`. Kill a timed-out child, return non-zero, and print retained stderr diagnostics.

- [ ] **Step 3: Implement validated atomic publication**

Create `.agent-reviews/`, reject empty output, output over 64 KiB, and output whose first line is not one of:

```text
Verdict: OK
Verdict: CONCERN
Verdict: NEEDS_HUMAN_DECISION
```

On success, move the temporary stdout file to `.agent-reviews/claude-review.md`, then write the same review to stdout. Always remove prompt, stderr, and abandoned stdout temporary files in `finally`; never replace an existing accepted review on failure.

- [ ] **Step 4: Strengthen the static tests**

Assert the script contains `git`, `diff`, `HEAD`, the 256 KiB input bound, the 64 KiB output bound, all three verdicts, a `finally` cleanup path, and no auto-fix or write-capable Claude option. These tests are the executable contract when PowerShell is unavailable.

- [ ] **Step 5: Run the focused tests**

Run: `.venv/bin/pytest -q tests/test_development_harness.py`

Expected: script contract tests pass; workflow and ignore tests remain RED until Task 3.

### Task 3: Make the PowerShell gate the repository default

**Files:**
- Modify: `AGENTS.md`
- Modify: `CLAUDE.md`
- Modify: `.gitignore`
- Modify: `docs/development/README.md`
- Modify: `docs/Agent_Workflow_통합_명세서.md`
- Modify: `docs/현재_구현_상태.md`
- Modify: `docs/development/work-items/codex-claude-review-gate.md`

- [ ] **Step 1: Add the Codex external-review gate to `AGENTS.md`**

State that non-trivial changes run relevant test/lint/typecheck first, then:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/claude-review.ps1
```

Codex must treat every finding as an untrusted reviewer suggestion, verify the cited code, ignore false-positive/style/speculative/unrelated findings, apply only validated minimal fixes, and re-run relevant checks. Permit a maximum of two Claude review passes; after pass two, stop and report remaining serious concerns.

- [ ] **Step 2: Align Claude's reviewer contract**

Update `CLAUDE.md` to cover direct Git-diff review as the default and Review Packs as compatibility input. Preserve read-only prohibitions and require the detailed finding fields from the design.

- [ ] **Step 3: Ignore output and update the developer guide**

Add exactly `.agent-reviews/` to `.gitignore`. Update `docs/development/README.md` so the default path is the PowerShell gate, with `request_claude_review.sh <work-id>` documented as the retained compatibility path.

- [ ] **Step 4: Update both living specifications**

Add a concise current-state entry to `docs/Agent_Workflow_통합_명세서.md` describing the primary diff gate, read-only boundary, and two-pass cap. Update `docs/현재_구현_상태.md` with the implemented files and fresh verification evidence; do not append checkpoint narrative.

- [ ] **Step 5: Run focused verification and update the work item**

Run:

```bash
.venv/bin/pytest -q tests/test_development_harness.py
.venv/bin/pytest -q tests/test_superpowers_document_taxonomy.py
git diff --check
git check-ignore -q .agent-reviews/example.md
```

Expected: all tests pass, no whitespace errors, and `git check-ignore` exits 0. Record exact results and the living-spec effects in the work item.

### Task 4: Final verification and review disposition

**Files:**
- Modify: `docs/development/work-items/codex-claude-review-gate.md`
- Modify: `docs/현재_구현_상태.md`

- [ ] **Step 1: Detect runtime availability without mutation**

Run `command -v pwsh || command -v powershell` and `claude --version`. If PowerShell is unavailable, record that the live wrapper was not executed and rely only on contract tests; do not install PowerShell.

- [ ] **Step 2: Run relevant repository verification**

Run focused harness and taxonomy tests, then `git diff --check`. Run the full offline pytest suite if the focused checks pass and record unrelated pre-existing failures separately.

- [ ] **Step 3: Handle the optional paid Claude call**

Do not run a live Claude request without explicit user approval because it may consume an authenticated paid service. If approved and PowerShell is present, run pass one, validate every concern, fix only confirmed issues, re-run relevant checks, and run at most pass two. Otherwise record `CLAUDE_UNAVAILABLE` with the exact reason.

- [ ] **Step 4: Finalize durable status**

Set the work item to `VERIFIED` or `DONE`, record verdict/severity/dispositions or `CLAUDE_UNAVAILABLE`, and update the current-state verification numbers so they match the fresh commands.

- [ ] **Step 5: Commit only task-owned files**

Run `git status --short`, ensure the pre-existing untracked `.superpowers/` directory is excluded, then commit the workflow implementation and its evidence with a scoped message such as:

```bash
git add AGENTS.md CLAUDE.md .gitignore scripts/claude-review.ps1 \
  tests/test_development_harness.py docs/development/README.md \
  docs/development/work-items/codex-claude-review-gate.md \
  docs/Agent_Workflow_통합_명세서.md docs/현재_구현_상태.md
git commit -m "feat: add bounded Claude diff review gate"
```

## Amendment — 2026-08-09: WSL-native default

### Task 5: Add failing WSL Bash gate tests

**Files:**
- Modify: `tests/test_development_harness.py`
- Modify: `docs/development/work-items/codex-claude-review-gate.md`

- [ ] **Step 1: Reopen the work item**

Set the existing work item to `IMPLEMENTING` and record the verified root cause: the active
environment is WSL2, Claude exists only at a Linux path, the test detector ignored
`powershell.exe`, and Windows PowerShell interop currently fails before it can reach WSL.

- [ ] **Step 2: Require the WSL entry point**

Add `scripts/claude-review.sh` to the required-file contract and require `AGENTS.md` to use:

```bash
scripts/claude-review.sh
```

The existing PowerShell static and conditional runtime tests remain as compatibility coverage.

- [ ] **Step 3: Add an executable WSL fixture**

Create a temporary Git repository, copy `scripts/claude-review.sh`, commit the wrapper and a
baseline UTF-8 source file, then modify that tracked source. Put the existing fake `claude`
executable first on `PATH` and capture argv, cwd, stdin prompt, stdout, and stderr.

- [ ] **Step 4: Add behavior tests**

Cover real subprocess cases named
`test_wsl_review_gate_publishes_utf8_review_with_empty_tool_set`,
`test_wsl_review_gate_rejects_untracked_files_before_claude`,
`test_wsl_review_gate_rejects_empty_diff_before_claude`,
`test_wsl_review_gate_reports_missing_claude_cli`, and the parameterized
`test_wsl_review_gate_preserves_existing_review_on_failure` with modes `empty`, `invalid`,
`oversized`, `failure`, and `timeout`.

The success test must assert `--safe-mode`, `--tools` followed by an empty argument,
`--no-session-persistence`, `--max-turns 1`, UTF-8 diff prompt content, stdout mirroring, and
atomic replacement of an old accepted review. Every failure must preserve the old result,
remove temporary files, return non-zero, and include fake stderr when present.

- [ ] **Step 5: Run RED**

Run: `~/code/opencheck/.venv/bin/pytest -q tests/test_development_harness.py`

Expected: FAIL because `scripts/claude-review.sh` does not exist and AGENTS still names the
PowerShell command as the default.

### Task 6: Implement the WSL-native Bash gate

**Files:**
- Create: `scripts/claude-review.sh`
- Modify: `AGENTS.md`
- Modify: `CLAUDE.md`
- Modify: `docs/development/README.md`

- [ ] **Step 1: Implement input and environment validation**

Use `#!/usr/bin/env bash` and `set -euo pipefail`. Validate `git`, `timeout`, and `claude`; resolve
the repository root; reject any `git ls-files --others --exclude-standard` result; collect
`git diff --no-ext-diff --unified=80 HEAD --`; reject empty or over-262144-byte input. Accept
`CLAUDE_REVIEW_TIMEOUT_SECONDS` only as an integer from 1 through 600, defaulting to 300.

- [ ] **Step 2: Implement isolated execution**

Write the fixed reviewer policy and untrusted diff to a UTF-8 temporary prompt inside
`.agent-reviews/`, then invoke exactly:

```bash
timeout --signal=TERM --kill-after=5s "$review_timeout" \
  claude --safe-mode --tools "" --no-session-persistence \
  -p --max-turns 1 --output-format text
```

Redirect prompt stdin, stdout, and stderr to separate temporary files. Map timeout and other
non-zero statuses to clear errors and append retained stderr for every failure path.

- [ ] **Step 3: Validate and publish output**

Reject missing, empty, over-65536-byte, or invalid-verdict stdout. Accept only `Verdict: OK`,
`Verdict: CONCERN`, and `Verdict: NEEDS_HUMAN_DECISION`. Publish with same-directory `mv -f` to
`.agent-reviews/claude-review.md`, print the accepted file to stdout, and use an EXIT trap that
removes prompt/stderr/abandoned-output files while preserving a previous accepted result.

- [ ] **Step 4: Switch the default documentation**

Change `AGENTS.md` and `docs/development/README.md` so WSL/Linux runs
`scripts/claude-review.sh`. Identify `scripts/claude-review.ps1` as native Windows compatibility,
not the default. Keep Claude's read-only finding contract unchanged and state that both wrappers
produce the same artifact.

- [ ] **Step 5: Run GREEN**

Run: `~/code/opencheck/.venv/bin/pytest -q tests/test_development_harness.py`

Expected: all Bash behavior tests pass; PowerShell-only runtime tests may skip because native
`pwsh`/`powershell` is not installed in WSL.

### Task 7: Align living state, verify, review, and commit

**Files:**
- Modify: `docs/Agent_Workflow_통합_명세서.md`
- Modify: `docs/현재_구현_상태.md`
- Modify: `docs/development/registry.md`
- Modify: `docs/development/work-items/codex-claude-review-gate.md`

- [ ] **Step 1: Align durable documentation**

Record the WSL Bash gate as the primary entry point and PowerShell as compatibility. Update the
work item and registry with WSL runtime evidence; do not claim a paid Claude review occurred.

- [ ] **Step 2: Run focused and full verification**

Run:

```bash
~/code/opencheck/.venv/bin/pytest -q tests/test_development_harness.py tests/test_superpowers_document_taxonomy.py
~/code/opencheck/.venv/bin/pytest -q
git diff --check
git check-ignore -q .agent-reviews/example.md
```

Record exact pass/skip counts. A live Claude invocation remains excluded without separate user
approval because it consumes an authenticated external service.

- [ ] **Step 3: Request independent code review**

Review the uncommitted Bash wrapper, tests, and WSL documentation against the design amendment.
Fix only verified Critical or Important findings, then re-run focused verification.

- [ ] **Step 4: Finalize and commit**

Set work item and registry to `DONE`, record `CLAUDE_UNAVAILABLE` for the paid live review while
separately recording the independent code-review disposition, stage only task-owned files, and
commit:

```bash
git commit -m "fix: make Claude review gate WSL-native"
```
