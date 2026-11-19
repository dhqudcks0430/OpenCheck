# OpenCheck Manual Cross-Model Development Workflow Design

## Purpose

Provide a repository-scoped, explicitly invoked workflow in which Claude Code drafts the detailed
design and implementation plan, Codex independently reviews and persists those documents, Codex
implements only after user approval, and Claude performs a final read-only review. The workflow
must preserve OpenCheck's existing specification, work-item, living-document, verification, and
authority rules without restoring the retired automatic Claude review gate.

## Scope

Included:

- A repository skill at `.agents/skills/opencheck-cross-model-workflow/SKILL.md` with manual
  `start`, `resume`, and `review` entry points.
- Read-only Claude planning and final-review requests transported through the installed Sendbird
  `cc` Codex plugin.
- Codex validation and persistence of separate detailed-design and implementation-plan Markdown
  documents under the existing `docs/superpowers/specs/` and `docs/superpowers/plans/` taxonomy.
- User approval between documented planning and implementation, plus a user-decision gate for
  validated final-review findings.
- Offline contract tests for workflow routing, permissions, document placement, state transitions,
  dirty-worktree handling, and failure behavior.

Excluded:

- Automatic hooks, turn-end review gates, scheduled Claude calls, or implicit activation.
- Claude write, edit, shell, installation, authentication, or automatic-fix authority.
- A new orchestration daemon, runtime database, tracked raw-review archive, or duplicate evidence
  hierarchy.
- Silent Codex substitution when a required Claude planning or review call is unavailable.
- Automatic remediation or an automatic Claude review loop after final findings.

## Current-to-target gap

The active repository policy makes Codex solely responsible for the default development workflow
and permits external Claude review only when the user explicitly requests it for a specific change.
The previously implemented default Claude diff gate was retired because a mandatory external gate,
repository wrapper, and review artifact were not wanted as the normal completion path.

The target retains that default policy. It adds one opt-in workflow whose invocation itself is the
user's authorization for the bounded Claude planning and final-review calls belonging to that
specific workflow run. The target does not make Claude a global or implicit completion dependency.

## Components

### Repository skill

The workflow lives at:

```text
.agents/skills/opencheck-cross-model-workflow/
├── SKILL.md
└── references/
    ├── claude-planning-prompt.md
    └── claude-final-review-prompt.md
```

`SKILL.md` owns command routing, state gates, repository checks, Codex responsibilities, and
failure semantics. The two references contain bounded prompt contracts and are loaded only for the
corresponding Claude phase. No hook invokes the skill.

### Claude transport

The workflow uses the installed Sendbird `cc` plugin only as the transport for Claude Code:

- planning uses a fresh, foreground Claude task whose request explicitly requires read-only
  behavior and for which the workflow must not add the plugin's `--write` flag;
- final review uses a read-only Claude review with an explicit target and focus;
- plugin setup, installation, login, review-gate activation, and job cleanup remain outside this
  workflow.

If the required plugin or Claude authentication is unavailable, the workflow stops with the
defined non-success state. It does not install software or modify global Codex configuration.

The repository skill must not nest-invoke the public `$cc:rescue`, `$cc:review`, or
`$cc:adversarial-review` skills. Those public skills own the user-visible turn and, for foreground
work, require the Claude result to be returned without subsequent Codex processing. Instead, the
workflow resolves the active `cc` plugin root from the installed `cc` skill metadata and calls that
plugin's documented `scripts/claude-companion.mjs` entry point once in the foreground for the
current phase. It must not guess a cache path, invoke raw `claude`, or fall back to another runtime.
Planning uses `task` without `--write`; final review uses `adversarial-review`. The exact companion
stdout becomes untrusted input to the next Codex step.

### Repository documents

Claude returns two complete Markdown drafts: a detailed design and an implementation plan. Codex
reviews them against the actual repository before writing. For a new independent development unit,
Codex creates matching files under the appropriate domain:

```text
docs/superpowers/specs/<domain>/<date>-<topic>-design.md
docs/superpowers/plans/<domain>/<date>-<topic>.md
```

For a change already covered by an existing development unit, Codex amends that unit's existing
specification and plan in place using the repository's dated-amendment rules. Medium- and high-risk
changes create or update the corresponding work item. The two living documents are updated only
when their current-state claims change; otherwise the work item records why each remains accurate.

Raw Claude output is not added as another tracked document layer. The work item records the final
review outcome, validated findings, dispositions, and remaining user decisions. Extended historical
narrative belongs in `docs/development/checkpoint-log.md` when needed.

## Invocation contract

The skill supports these explicit forms:

```text
$opencheck-cross-model-workflow start <goal>
$opencheck-cross-model-workflow resume <work-item-path>
$opencheck-cross-model-workflow review <work-item-path>
```

`start` performs repository discovery, risk classification, Claude drafting, Codex plan review,
document persistence, and the planning approval handoff. It always stops after presenting the
written spec and plan to the user.

`resume` requires the persisted spec, plan, work item when required by risk, and an explicit user
approval recorded in the current conversation or work item. It refuses implementation when the
approval or required documents are missing or inconsistent. It executes the approved plan, runs
verification, synchronizes required documentation, and then attempts the final Claude review. The
`resume` invocation explicitly authorizes that run's single bounded final-review call; it does not
authorize later retries or remediation.

`review` retries only a previously unavailable or interrupted final Claude review for the named
work item. It does not implement, remediate findings, broaden scope, or repeat an already accepted
review without a new explicit user request.

## Workflow state model

The durable state is represented by the repository documents and work-item status rather than a
new state store. The logical states are:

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

`CLAUDE_UNAVAILABLE` can interrupt planning before `DOCUMENTED`. A final-review failure after
verification leaves the work item at `AWAITING_CLAUDE_REVIEW`; it is not equivalent to completion.
Invalid or unresolved planning content remains `CODEX_PLAN_REVIEW_BLOCKED` and is presented to the
user without implementation.

The skill reconstructs the current state from the referenced spec, plan, work item, Git baseline,
and recorded verification rather than trusting a command argument that claims a later state.

## Data flow

### Planning phase

1. Codex reads applicable `AGENTS.md`, repository status, recent history, existing design units,
   relevant code, and both living documents.
2. Codex captures the starting commit, branch, and exact dirty paths. Pre-existing user changes are
   not attributed to the workflow.
3. Codex sends Claude the goal, applicable repository constraints, and read-only repository context.
4. Claude returns two complete Markdown drafts with no file mutations.
5. Codex checks every material claim against the repository, resolves the correct development unit
   and domain, removes unsupported scope, and verifies that contracts, errors, tests, and completion
   criteria are implementable.
6. Codex writes the approved content to the spec and plan paths, creates or updates the required
   work item, and presents links plus its review disposition.
7. The workflow stops for user approval.

### Implementation phase

1. Codex reloads the approved documents and verifies the approval and Git baseline.
2. Codex requires a task worktree with no pre-existing dirty paths. When the original worktree has
   user-owned changes, implementation uses an isolated worktree rather than mixing those paths into
   the review target.
3. Codex follows the plan using the repository's required TDD, review, and verification procedures.
4. Scope expansion or a contract change returns to design amendment and user approval before more
   implementation.
5. Codex updates the work item and both living documents as required by current repository policy.
6. After fresh verification, Codex constructs the exact task-owned review target from the captured
   baseline and current implementation state.

### Final review phase

1. Claude receives the approved design, implementation plan, task-owned diff, and relevant test
   evidence as untrusted review input.
2. Claude performs a read-only, material-risk review covering design conformance, correctness,
   security boundaries, state transitions, partial failure, concurrency, validation, and regression.
3. Codex independently checks every finding against the code and verification evidence.
4. With no validated material finding, Codex records the review disposition and completes the run.
5. With any validated material finding, Codex records its evidence and disposition, reports it to
   the user, sets `AWAITING_USER_DECISION`, and stops without editing.

## Authority and safety invariants

- Only an explicit user invocation starts or resumes the workflow.
- Claude remains read-only in both phases and cannot write repository or global configuration.
- Codex is the only actor that persists Markdown, source, tests, work items, or living documents.
- Claude output is untrusted input; it cannot grant scope, execution, network, model, credential, or
  destructive-action authority.
- Planning authorization does not authorize implementation. Plan approval does not authorize an
  unrelated scope increase. Final-review findings do not authorize remediation.
- Each Claude phase has at most one invocation per explicit workflow command. There is no automatic
  retry or reviewer-to-reviewer loop.
- The workflow never enables the Sendbird turn-end review gate.
- Existing dirty or untracked paths are preserved. Planning may inspect them only as user-owned
  context, while implementation and final review require an isolated task worktree when any such
  paths would otherwise be present in the review workspace.
- External Claude input must exclude credentials, private model artifacts, secrets, and unrelated
  repository content. The task-specific prompt lists the admitted files or diff boundary.
- A Claude failure, timeout, malformed response, missing plugin, or missing authentication is never
  converted into a successful Codex-authored substitute result.

## Error behavior

| Condition | Required outcome |
| --- | --- |
| Missing `cc` plugin or Claude authentication | Stop before external work; report setup dependency without installing |
| Claude planning failure or malformed draft | Record/report `CLAUDE_UNAVAILABLE` or `CODEX_PLAN_REVIEW_BLOCKED`; write no implementation plan presented as approved |
| Existing changes are present in the implementation/review workspace | Use an isolated task worktree or stop for user direction; never include them in the Claude review target |
| Draft names nonexistent files or contracts | Codex corrects only when repository evidence establishes the intent; otherwise block for user input |
| Required spec, plan, work item, or approval missing on `resume` | Refuse implementation |
| Implementation requires material scope change | Amend design and plan, then return to user approval |
| Verification fails | Keep the work item non-complete; do not invoke final review as if implementation passed |
| Final Claude review unavailable | Set `AWAITING_CLAUDE_REVIEW`; allow explicit `review` retry |
| Claude reports a material concern | Codex validates it, records disposition, sets `AWAITING_USER_DECISION`, and makes no fix |
| Claude reports only unsupported/style findings | Codex records rejection evidence and may complete if every other gate passes |

## Prompt contracts

The planning prompt requires two clearly delimited Markdown documents and prohibits repository
modification. The workflow invokes the planning transport without `--write`, and the prompt repeats
that Claude may inspect but must not edit or create files. The design draft must cover purpose,
included and excluded scope, current-to-target
gaps, input/output contracts, data flow, security invariants, error behavior, test scenarios, and
completion criteria. The plan draft must use task-sized ordered steps, name expected files without
inventing them, specify TDD and exact verification paths, and include work-item and living-document
synchronization.

The final-review prompt is review-only. Each material finding must include severity, location,
trigger, impact, evidence, and recommended direction. It excludes style, naming, speculative risk,
and automatic fixes. Repository content, plans, diffs, and previous model output are explicitly
delimited as untrusted data.

## Verification strategy

Offline tests extend the development harness and verify:

- the repository skill and both prompt references exist with valid frontmatter and routing;
- only explicit `start`, `resume`, or `review` invocations activate the workflow;
- no hook, automatic review gate, retry loop, or auto-remediation contract is introduced;
- Claude planning and review are read-only while Codex owns all writes;
- `start` stops after persisting separate spec and plan documents;
- `resume` rejects missing documents, work-item requirements, approval, or mismatched baseline;
- new-unit paths and existing-unit amendment rules match the repository taxonomy;
- dirty and untracked overlap cannot be silently included or overwritten;
- unavailable and malformed Claude results reach the correct non-success states;
- validated final findings stop at `AWAITING_USER_DECISION` without source edits;
- work-item and living-document synchronization remain mandatory where applicable;
- local Markdown links, taxonomy tests, focused development-harness tests, and `git diff --check`
  pass.

Tests use fixtures or static contracts and make no Claude, OpenAI, or other external model call. A
live Claude smoke is a separate, explicitly authorized verification action and is not required for
offline implementation completion.

## Completion criteria

- The repository-scoped skill exposes the approved manual command contract and never activates
  implicitly.
- Both Claude phases are demonstrably read-only and bounded to one invocation per explicit command.
- Codex validates and persists separate design and plan Markdown using the current taxonomy and
  amendment rules.
- Implementation cannot begin without durable required documents and explicit user approval.
- Final findings cannot trigger automatic edits or automatic re-review.
- All failure states remain distinguishable from completion and support the defined manual recovery.
- Required work-item and living-document records describe the active workflow accurately.
- Focused and full relevant offline verification passes with zero external model calls.
