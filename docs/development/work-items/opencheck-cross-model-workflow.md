# Manual Cross-Model Workflow

State: DONE
Risk: high

## Design and plan

- Design: `docs/development/process/2026-08-09-opencheck-cross-model-workflow-design.md`
- Implementation plan: `docs/development/process/2026-08-09-opencheck-cross-model-workflow.md`

## Goal

Provide an explicit Claude-design/Codex-implementation/Claude-review workflow without changing the default Codex-only development path.

## Non-goals

- Automatically invoking Claude from hooks or ordinary Codex turns
- Allowing Claude to write repository files
- Installing, authenticating, or configuring Claude Code or the Sendbird `cc` plugin
- Automatically retrying Claude or remediating review findings

## Acceptance criteria

- The repository skill accepts only `start`, `resume`, and `review` commands.
- Claude is invoked read-only once per requested phase through the active `cc` companion script.
- Codex validates Claude output, writes separate design and implementation-plan documents, and waits for user approval before implementation.
- Final Claude findings are independently validated by Codex; material findings stop for user direction.
- Existing development harness tests and the full suite pass without a live Claude call.

## Living-spec impact

- `AGENTS.md`
- `docs/development/README.md`
- `docs/development/registry.md`
- `docs/Agent_Workflow_통합_명세서.md`
- `docs/현재_구현_상태.md`

## Evidence

- TDD RED: the five focused development-harness contract tests failed as expected because the skill and prompt files did not exist (`5 failed`).
- TDD GREEN: the same five focused contract tests passed (`5 passed`).
- Retirement regressions: `test_external_claude_review_workflow_is_retired` and `test_active_i10_gates_do_not_require_claude_review` passed (`2 passed`).
- Skill structure: `quick_validate.py` reported `Skill is valid!`.
- Governance TDD RED: the two opt-in documentation and registry tests failed before the governance edits (`2 failed`).
- Governance GREEN: the complete development harness and document-taxonomy tests passed (`14 passed`).
- Full offline suite: `2046 passed, 2 skipped in 164.79s`; the skips require explicit PocketBase/OpenAI smoke authorization.
- Tool availability: Claude Code `2.1.220`; `codex plugin list --json` reported only `superpowers@openai-curated`, so no active Sendbird `cc` plugin was available.
- Live Claude smoke: `NOT RUN — requires explicit user approval and active cc plugin`; dependency state `CLAUDE_UNAVAILABLE`.
- No Claude companion or network-backed review request was made.

## Review disposition

- Codex compared the task-owned diff with the approved design and plan after fresh verification.
- No implicit trigger, Claude write path, raw-Claude fallback, plugin-cache guessing, nested public `$cc:` call, automatic retry, or automatic remediation was introduced.
- Approval, dirty-worktree isolation, resumable failure states, no-finding completion, and material-finding user disposition are explicit.
- Material concern: none. Residual: the live companion path remains unverified until the user separately approves a smoke after activating `cc`.
