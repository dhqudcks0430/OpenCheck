# Development Harness Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Harden the Codex-to-Claude review wrapper into a bounded, tool-free reviewer and reduce duplicated development records before applying it to LLM-2.

**Architecture:** Keep the shell wrapper as the only Claude invocation boundary, validate every path-affecting input before use, run Claude with no tools or persisted session under a wall-clock timeout, and atomically publish only validated feedback. Exercise the boundary with a fake Claude executable in an isolated temporary Git repository, then perform one real bounded review because this is a high-risk security change.

**Tech Stack:** Bash, Claude Code CLI, Python 3.11+, pytest, Git

---

## File structure

- `scripts/request_claude_review.sh`: input validation, isolated CLI invocation, result validation and atomic publication.
- `tests/test_development_harness.py`: contract checks plus fake-CLI integration tests.
- `AGENTS.md`: compact work-item and high-risk review rules.
- `docs/development/README.md`: four-state workflow and document ownership.
- `docs/development/templates/work-item.md`: execution record linked to one detailed design.
- `docs/development/templates/review-pack.md`: bounded reviewer input with at most five invariants and three questions.
- `docs/development/review-packs/dev-harness-hardening.md`: final compressed evidence supplied to Claude.
- `docs/development/reviews/dev-harness-hardening.claude-feedback.md`: validated Claude output.
- `docs/development/work-items/dev-harness-hardening.md`: implementation and feedback disposition evidence.
- `docs/development/registry.md`: compact state index.
- `docs/Agent_Workflow_통합_명세서.md`: architecture status and dependency on the hardened harness.
- `docs/현재_구현_상태.md`: verified implementation facts and test results.

### Task 1: Write executable boundary tests

**Files:**
- Modify: `tests/test_development_harness.py`

- [x] **Step 1: Add a temporary-repository harness helper**

Create a helper that initializes a Git repository below `tmp_path`, copies the wrapper, creates a
Review Pack and executable fake `claude`, then invokes the wrapper with a controlled `PATH`,
`CLAUDE_ARGS_FILE` and timeout environment.

- [x] **Step 2: Add the successful invocation test**

Assert that a `Verdict: OK` response is saved and that captured arguments contain
`--safe-mode`, `--tools` followed by an empty argument, `--no-session-persistence`,
`--max-turns 1`, and `--system-prompt`.

- [x] **Step 3: Add pre-egress rejection tests**

Parameterize invalid IDs (`../escape`, uppercase, whitespace, and 65 characters), and test a
missing pack, symlink pack, oversized pack and invalid timeout. Assert the fake Claude marker is
not created.

- [x] **Step 4: Add atomic failure tests**

Cover empty output, invalid Verdict, oversized output, Claude non-zero and timeout. Seed the final
review with `existing review`, assert it is unchanged, and assert no temporary review remains.

- [x] **Step 5: Run tests and confirm RED**

Run:

```bash
PYTHONPATH=src ~/code/opencheck/.venv/bin/python -m pytest -q tests/test_development_harness.py
```

Expected: new integration tests fail because the current wrapper lacks input, isolation and result
validation.

### Task 2: Implement the hardened wrapper

**Files:**
- Modify: `scripts/request_claude_review.sh`

- [x] **Step 1: Validate invocation inputs before path use**

Require one lowercase allowlisted work ID, validate a 1..300 second timeout, resolve the Git root,
and reject missing, symlink, non-regular or over-64-KiB Review Packs.

- [x] **Step 2: Build the fixed reviewer policy**

Pass the reviewer role, allowed Verdicts, untrusted-input rule and output bound through an explicit
`--system-prompt`. Put Review Pack text only in the user prompt below an untrusted-data delimiter.

- [x] **Step 3: Isolate and bound Claude**

Invoke `timeout <seconds> claude` once with:

```text
--safe-mode --tools "" --no-session-persistence --max-turns 1 --output-format text
```

Keep stderr out of the review artifact and classify timeout separately from other non-zero exits.

- [x] **Step 4: Validate and atomically publish feedback**

Write stdout into a same-directory `mktemp` file, install an EXIT cleanup trap, enforce non-empty
and 64-KiB limits, validate the exact first-line Verdict allowlist, then rename the temp file to the
final review path and clear the trap target.

- [x] **Step 5: Run focused tests and confirm GREEN**

Run the Task 1 command. Expected: all development harness tests pass.

- [x] **Step 6: Commit the executable boundary**

```bash
git add scripts/request_claude_review.sh tests/test_development_harness.py
git commit -m "feat: harden Claude review boundary"
```

### Task 3: Reduce document duplication

**Files:**
- Modify: `AGENTS.md`
- Modify: `docs/development/README.md`
- Modify: `docs/development/templates/work-item.md`
- Modify: `docs/development/templates/review-pack.md`
- Modify: `tests/test_development_harness.py`

- [x] **Step 1: Add failing documentation-contract assertions**

Require the four workflow states, a detailed-design link in the work-item template, a maximum-five
invariant instruction and maximum-three question instruction in the Review Pack template.

- [x] **Step 2: Run focused tests and confirm RED**

Run the focused pytest command. Expected: the new document-contract assertions fail.

- [x] **Step 3: Narrow each document responsibility**

Change `work-item specification` to `work-item execution record`, define
`DRAFT → IMPLEMENTING → VERIFIED → DONE`, keep Claude state separate, and make both templates link
rather than repeat the detailed specification.

- [x] **Step 4: Run focused tests and confirm GREEN**

Run the focused pytest command. Expected: all tests pass.

- [x] **Step 5: Commit the reduced workflow**

```bash
git add AGENTS.md docs/development/README.md docs/development/templates/work-item.md docs/development/templates/review-pack.md tests/test_development_harness.py
git commit -m "docs: streamline development review workflow"
```

### Task 4: Review, disposition and verify

**Files:**
- Create: `docs/development/review-packs/dev-harness-hardening.md`
- Create: `docs/development/reviews/dev-harness-hardening.claude-feedback.md`
- Modify: `docs/development/work-items/dev-harness-hardening.md`
- Modify: `docs/development/registry.md`
- Modify: `docs/Agent_Workflow_통합_명세서.md`
- Modify: `docs/현재_구현_상태.md`

- [x] **Step 1: Run Codex verification**

Run focused tests, full pytest, schema export/diff and `git diff --check`. Record exact results in
the work item and Review Pack.

- [x] **Step 2: Build the bounded Review Pack**

Include the detailed-spec link, goal/non-goal summary, five security invariants, file-level diff
summary, exact tests, Codex self-review and three precise questions. Do not include secrets or the
whole repository diff.

- [x] **Step 3: Request one Claude review**

Run:

```bash
scripts/request_claude_review.sh dev-harness-hardening
```

If unavailable, record `CLAUDE_UNAVAILABLE`. Otherwise require a valid feedback artifact.

- [x] **Step 4: Resolve review feedback**

Fix every blocking/major concern with a failing test first, or record the required user decision.
Record minor/note disposition without expanding this unit into unrelated work.

- [x] **Step 5: Update living evidence once**

Set the work item and registry to `DONE`, record Claude status and final commands, mark harness
hardening verified in both living specifications, and leave LLM-2 unimplemented but ready to start.

- [x] **Step 6: Run final verification and commit**

Run all Step 1 checks again, then commit the review evidence and living documents:

```bash
git add docs/development docs/Agent_Workflow_통합_명세서.md docs/현재_구현_상태.md docs/development/process/2026-08-03-development-harness-hardening-design.md docs/development/process/2026-08-03-development-harness-hardening.md
git commit -m "docs: record hardened review verification"
```

## Amendment — 2026-08-09: read-only repository inspection

**Files:**

- Modify: `tests/test_development_harness.py`
- Modify: `scripts/request_claude_review.sh`
- Modify: `CLAUDE.md`
- Modify: `docs/development/work-items/dev-harness-hardening.md`
- Modify: `docs/Agent_Workflow_통합_명세서.md`
- Modify: `docs/현재_구현_상태.md`

- [ ] **Step 1: Add failing authority-boundary tests.** Require the exact built-in tool set
  `Read,Glob,Grep`, reject mutation/command tools, and prove Claude starts at repository root.
- [ ] **Step 2: Run focused tests and confirm RED.** The current `--tools ""` wrapper must fail
  the new tool-set and working-directory assertions.
- [ ] **Step 3: Implement the minimum wrapper change.** Keep safe mode, timeout,
  no-session-persistence, output validation and atomic publication while enabling only the three
  read/search tools and changing to repository root before invocation. Replace the tool-incompatible
  one-turn ceiling with a bounded 32-turn ceiling so read/search results can reach a final Verdict.
- [ ] **Step 4: Synchronize reviewer policy.** Update `CLAUDE.md` and the inline system prompt so
  repository material remains untrusted and editing, command execution and external tools remain
  prohibited. Require inspection to stop after at most 20 tool-use turns so the remaining bounded
  turns can produce a final Verdict.
- [ ] **Step 5: Verify and record evidence.** Run the focused harness suite, relevant document/link
  checks, broader regression checks and `git diff --check`; update the work item and both living
  specifications with exact results.
