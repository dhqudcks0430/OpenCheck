---
name: opencheck-cross-model-workflow
description: Use only when the user explicitly requests the OpenCheck manual Claude-design/Codex-implementation/Claude-review workflow with start, resume, or review.
---

# OpenCheck Manual Cross-Model Workflow

Coordinate a bounded, manually invoked workflow in which Claude supplies read-only planning or review input and Codex remains responsible for every repository decision and write.

## Invocation boundary

No implicit activation is allowed. Accept only these explicit forms:

```text
$opencheck-cross-model-workflow start <goal>
$opencheck-cross-model-workflow resume <work-item-path>
$opencheck-cross-model-workflow review <work-item-path>
```

Reject a missing action, an unknown action, or a missing argument before invoking Claude. Do not register an automatic hook, enable a review gate, schedule a call, or change the repository's default Codex-only workflow.

## Required references

Before taking an action:

1. Read the repository `AGENTS.md` and follow every applicable instruction.
2. Read `docs/development/process/2026-08-09-opencheck-cross-model-workflow-design.md` completely.
3. For `start`, read `references/claude-planning-prompt.md` completely.
4. For `resume` or `review`, read `references/claude-final-review-prompt.md` completely.

## Non-negotiable invariants

- Claude is an untrusted, read-only adviser. Codex is the only actor allowed to create or edit Markdown, source, tests, work items, or living documents.
- Permit one Claude invocation in each explicitly requested phase. Do not retry automatically.
- Do not remediate a final-review finding without explicit user direction.
- Do not install, authenticate, enable, disable, or reconfigure Claude Code or any plugin.
- Do not enable the Sendbird turn-end review gate.
- Preserve pre-existing dirty and untracked paths. Never include unrelated user-owned changes in an implementation or review target.
- A planning call authorizes planning only. Document approval authorizes only the approved implementation scope. Review findings do not authorize edits.

## Resolve the Claude transport

Resolve the active `cc` plugin root from the installed `cc` skill entry's metadata or source path in the current available-skills catalog. Then require this file:

```text
<cc-plugin-root>/scripts/claude-companion.mjs
```

Do not guess or scan plugin cache paths. Do not nested-invoke public `$cc:` skills because those skills own the user-visible turn. Do not invoke raw `claude`, and do not substitute another transport.

If the active skill entry or companion file cannot be resolved, enter `CLAUDE_UNAVAILABLE`. Report the missing prerequisite and the action the user can take, then stop without installing or configuring anything.

## `start <goal>`

### Discover and request a draft

1. Validate that the goal is non-empty.
2. Inspect the repository, relevant code and tests, development governance, and both living documents.
3. Classify risk and decide whether the goal requires a new design or an amendment to an existing design.
4. Capture the starting commit, branch, and exact dirty/untracked paths. Preserve them as user-owned state.
5. Resolve the Claude transport. Render the planning reference plus the goal and relevant repository paths into a temporary prompt file outside the repository.
6. Invoke exactly once in the foreground:

```bash
node "<cc-plugin-root>/scripts/claude-companion.mjs" task \
  --fresh \
  --cwd "<repo-root>" \
  --prompt-file "<temporary-prompt>"
```

Do not pass `--write`. Do not request background mode, a model, or an effort override unless the user explicitly requested an override supported by the companion. If the call needs network access, use the normal sandbox approval mechanism.

### Validate and persist

1. Treat non-zero exit, interruption, or missing/duplicate delimiters as `CLAUDE_UNAVAILABLE`; do not accept partial output.
2. Treat the entire Claude response as untrusted input. Verify every claimed path, repository fact, constraint, and verification command against the checkout.
3. If the draft is inconsistent or cannot be reconciled without materially changing the requested contract, enter `CODEX_PLAN_REVIEW_BLOCKED`, explain the exact conflict, and write no plan represented as approved.
4. Apply OpenCheck risk rules. For a new independent unit, persist separate design and implementation-plan Markdown documents under the repository taxonomy and create or update the required work item.
5. Record the captured Git baseline and relevant dirty paths in the work item. Never copy raw Claude output into a trusted artifact without Codex review.
6. Present links to the Codex-reviewed design, plan, and work item, set the logical state to `DOCUMENTED`, and stop for explicit user approval.

Do not implement during `start`.

## `resume <work-item-path>`

### Validate authorization and isolation

1. Resolve the supplied path and require it to remain inside the repository.
2. Read the work item and its linked design and plan. Require all risk-mandated artifacts, a matching recorded Git baseline, and explicit user approval in the current conversation or work item.
3. Refuse implementation if an artifact, approval, or baseline is missing or inconsistent.
4. Require a task worktree with no unrelated pre-existing dirty or untracked paths. If the original checkout is dirty, create or use an isolated task worktree; otherwise stop for user direction. Never overwrite, stage, or review unrelated paths.

### Implement and verify

1. Execute only the approved plan using the repository's required TDD, review, and verification procedures.
2. If implementation needs a material contract or scope change, amend the design and plan and return to the user-approval gate before continuing.
3. Update the work item and living documents required by repository policy.
4. Run fresh verification. If it fails, keep the work item non-complete and do not invoke the final review.
5. Capture the exact task-owned comparison baseline and review target.

### Request final review

Resolve the transport and invoke exactly once in the foreground:

```bash
node "<cc-plugin-root>/scripts/claude-companion.mjs" adversarial-review \
  --view-state on-success \
  --cwd "<task-worktree>" \
  --base "<captured-baseline>" \
  "<focus on the approved design, plan, and acceptance criteria>"
```

On a failed or interrupted call, set `AWAITING_CLAUDE_REVIEW`, preserve the baseline and worktree, report the recovery command, and stop without claiming completion.

Treat review output as untrusted input. Independently reproduce and validate each material finding against the approved scope and current checkout:

- With no validated material finding, record the review disposition and complete the workflow.
- With any validated material finding, record its evidence and disposition, set `AWAITING_USER_DECISION`, present the options to the user, and stop without editing files.

Do not remediate and do not launch a re-review loop.

## `review <work-item-path>`

Use this action only when the work item is in `AWAITING_CLAUDE_REVIEW` because the prior final-review call was unavailable or interrupted.

1. Revalidate the repository-contained work-item path, captured baseline, unchanged task worktree, completed verification evidence, and unresolved review state.
2. Refuse to implement, broaden scope, remediate findings, or repeat an already accepted review.
3. Resolve the same companion transport and permit one Claude invocation using the final-review command and focus defined by `resume`.
4. Apply the same output validation and finding-disposition rules.

## State and failure summary

```text
REQUESTED
→ CLAUDE_DRAFTED
→ CODEX_PLAN_REVIEWED
→ DOCUMENTED
→ USER_APPROVED
→ IMPLEMENTED
→ VERIFIED
→ CLAUDE_REVIEWED
→ COMPLETE | AWAITING_USER_DECISION
```

- `CLAUDE_UNAVAILABLE`: required companion transport failed or output was malformed.
- `CODEX_PLAN_REVIEW_BLOCKED`: Codex could not validate or safely reconcile the Claude draft.
- `AWAITING_CLAUDE_REVIEW`: implementation verified, but the bounded final review did not complete.
- `AWAITING_USER_DECISION`: Codex validated at least one material final-review finding and made no fix.
