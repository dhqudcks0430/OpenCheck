# Codex–Claude Independent Review Gate Design

## Purpose

Make Codex the primary developer and final decision-maker while using Claude Code as a
non-interactive, read-only reviewer of the current Git change. The gate must work from
Windows PowerShell in VS Code, leave a durable local review result, and avoid an
unbounded reviewer-to-reviewer loop.

## Scope

Included:

- A `scripts/claude-review.ps1` entry point that collects the current tracked Git diff,
  invokes the locally installed `claude` CLI, mirrors its response to stdout and
  `.agent-reviews/claude-review.md`, and returns a non-zero exit code for invocation,
  timeout, or output-validation failures.
- A fixed reviewer prompt and CLI restrictions that prohibit source modification and
  focus findings on real correctness, security, state, concurrency, validation, API,
  and regression risks.
- `AGENTS.md` instructions that run relevant checks before review, require Codex to
  verify each finding independently, apply only validated minimal fixes, re-run checks,
  and cap Claude at two passes.
- Add `.agent-reviews/` to Git ignore rules.

Excluded:

- Installing Claude Code, configuring authentication, storing credentials, or adding
  project dependencies.
- Enabling Claude write, shell, MCP, plugin, hook, network, or automatic-fix access.
- Replacing the existing Review Pack script; it remains a compatibility path for
  historical or explicitly selected workflows.

## Architecture and data flow

`claude-review.ps1` resolves the repository root with Git, requires `claude` on PATH,
and obtains `git diff --no-ext-diff HEAD` so staged and unstaged tracked changes are
reviewed together. It rejects untracked files with an instruction to stage intended new
files, preventing a successful verdict over an incomplete change. It also rejects an
empty or oversized diff before any Claude request. The fixed prompt wraps the diff as
untrusted data and requires Markdown whose
first line is one of `Verdict: OK`, `Verdict: CONCERN`, or
`Verdict: NEEDS_HUMAN_DECISION`.

Claude runs with `--safe-mode`, `--no-session-persistence`, and an empty tool list.
The diff is therefore the review input; Claude receives no authority to inspect or
modify the working tree. The script captures stdout and stderr separately, prints
review output to stdout on success, atomically publishes the accepted Markdown result
to `.agent-reviews/claude-review.md`, and reports diagnostic stderr on failure without
writing credentials or arbitrary temporary output to the result file.

## Review contract

Each concern must state severity, file and line when available, the concrete problem,
a trigger scenario, why it is real, and the recommended direction of a fix. Style,
naming, formatting, unrelated refactors, and unsupported speculation are excluded.
Claude reports only; Codex examines the cited code and chooses whether a finding is
valid. Valid findings receive the smallest correct fix and relevant verification before
at most one final Claude re-review. After pass two, Codex stops the loop and reports any
remaining serious issue to the user.

## Error behavior and safety invariants

The PowerShell script uses only official options shown by `claude --help`. It fails
clearly when Git, Claude, a current diff, or required output is unavailable; a timeout
also fails non-zero. It never invokes `/code-review --fix`, does not install software,
and does not alter source files. The output directory is Git-ignored. Existing
`scripts/request_claude_review.sh`, Review Packs, and `var/development/` behavior are
not changed by this design.

## Verification

Automated tests will exercise: missing CLI detection, no-diff behavior, failed CLI
diagnostics, valid result publication, invalid verdict rejection, reviewer flags and
prompt constraints, and `.gitignore` coverage. Repository harness tests and relevant
Python checks will run. A live Claude request is optional because it can consume a
paid authenticated service; if not explicitly run, the final report will distinguish
script-level verification from a live review.

## Completion criteria

The repository contains the platform-appropriate review gate, reviewer instructions, Codex workflow
rules, Git ignore protection, and tests proving the local safety and failure behavior.
The documented default flow is implementation → relevant checks → Claude pass one →
Codex validation/fix → relevant checks → Claude pass two → stop.

## Amendment — 2026-08-09: WSL-native default entry point

The repository's active development environment is WSL2 Ubuntu, and its `claude` executable
lives inside the WSL filesystem. The original PowerShell-first design incorrectly treated the
presence of native `pwsh` or `powershell` as the runtime boundary and ignored both
`powershell.exe` interop and the fact that Windows PowerShell cannot directly resolve the WSL
Claude executable and Linux Git workspace. WSL interop itself currently fails with
`UtilBindVsockAnyPort`, so a Windows-to-WSL callback is not a reliable default.

The default entry point becomes `scripts/claude-review.sh`, executed entirely inside WSL. It
uses the WSL `git`, `timeout`, and `claude` commands and preserves the approved contract:
tracked `HEAD` diff only, rejection of remaining untracked files, 256 KiB input and 64 KiB
output bounds, safe mode, empty Claude tool set, no session persistence, one turn, UTF-8
artifacts, stderr diagnostics on every failure, atomic result publication, and preservation of
the previous accepted result on failure. Its result remains
`.agent-reviews/claude-review.md` plus stdout.

`scripts/claude-review.ps1` remains the native Windows compatibility entry point, but it is no
longer the OpenCheck default and its unavailable-runtime skips do not determine WSL readiness.
The WSL Bash wrapper receives full execution-based tests with a fake Claude process for success,
missing CLI, untracked and empty diff, non-zero exit, timeout, empty/oversized/invalid output,
argument isolation, UTF-8 output, atomic replacement, cleanup, and previous-result preservation.
No live paid Claude request is part of offline verification.
