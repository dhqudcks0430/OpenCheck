# OpenCheck Project Instructions

## Core principle — agent-centric, not deterministic

OpenCheck is an **agent-centric** security analysis tool. It is **not a deterministic analyzer**.
Agents (recon, Analysis, Critique, Orchestrator) make every security judgment: where to look,
what the candidate is, its grade and confidence, whether a refutation kills it. Code does host
duties only — snapshot and structural inventory, citation-reference checks, state transitions,
round and budget limits, the clean room, the ledger, and coverage reconciliation. A proposal that
moves a security judgment into deterministic code (a deterministic grader, a deterministic kill
validator, "the graph decides FP") is out of contract. Final TP/FP confirmation belongs to Stage 2
dynamic confirmation, not to deterministic code in Stage 1.

**Every independent reviewer and every dispatched worker receives this principle verbatim at the
top of its prompt or Task spec**, and judges its findings against it.

## Review focus — reliability comes from the harness, not from code

Do not raise the reliability or confidence of security results by adding code: no new validators, graders, filters,
extra checks, defensive layers or speculative mechanisms. Reliability is raised through the **harness** — the agent
prompts and harness files (`src/opencheck/agents/harness/*.md`), playbooks, threat models, role instructions and the
output contract the agents follow. Review feedback concentrates on the harness: whether it lets each agent explore,
reason and refute well, whether its instructions are unclear, contradictory or missing methodology, and whether it
over-constrains the agent. Code findings are limited to correctness bugs against the contract (crashes, lost
candidates, broken host duties, clean-room breaks); a code suggestion whose purpose is to make results more trustworthy
is out of scope and is not reported. **Every independent reviewer receives this section verbatim right after the Core
principle.**

## Decisions belong to the owner — always with a recommendation

When a choice is not settled by the request, the code, the design documents, or a sensible
default, ask the owner. Every such question carries a recommended option and the reason for it.

## Delegation policy: single session vs subagents

Decide per unit of work, not per project. The deciding variable is cold-start cost: a fresh
subagent knows nothing about the current branch, the prior steps in this development unit, or why
the code looks the way it does. That context must be re-derived every time a subagent is spawned,
and its output still has to be reviewed and merged back. Weigh that cost against what delegation
actually buys before choosing it.

**Stay in one session (do not spawn) when:**
- The work is sequential and stateful within one development unit — later steps depend on
  decisions, commits, or values (pins, generated hashes, contract shapes) produced by earlier
  steps in the same unit. Re-deriving that state in a fresh subagent on every step costs more
  tokens and wall time than it saves.
- The task is small enough that direct tool calls (`Read`, `Edit`, `Bash`, `Grep`) finish it in a
  few calls.
- Tight iteration is required against conversation state that only the primary session holds
  (e.g. mid-implementation TDD cycles, responding to a single failing test).

**Delegate to a subagent when:**
- The task is read-only, multi-file exploration whose answer does not depend on this session's
  accumulated state — "where is X defined," "which files reference Y," "how does Z flow across
  these modules." If answering will take more than about three sequential `Grep`/`Read` calls,
  spawn `Agent` with `subagent_type: Explore` instead of continuing inline. The benefit is not
  fewer tokens overall; it is keeping the bulk of the raw exploration output (many file reads)
  out of the primary session's context, which is what a long session eventually exhausts and
  forces into compaction.
- Multiple investigations are genuinely independent of each other and can run in parallel —
  launch them together in one message, not sequentially.
- The goal is an independent judgment rather than more implementation — an adversarial review
  that must not see the implementer's own reasoning to be worth anything (e.g. requesting a
  second opinion from Codex on a design or diff). Here the point of not sharing context is bias
  removal, not token cost, and this category applies regardless of the size of the work being
  reviewed.

When unsure, default to the single session for anything that continues an in-progress
development unit, and default to `Explore` for anything that is purely locating or mapping
existing code before that unit's work begins.

## Risk-tiered procedure

Classify a change before implementing it. Every other rule in this file that mentions a work
item, a detailed specification, or a living-document update applies **only to the tier that
requires it** below — read this section first.

- **Low risk** — local, easily reversible, no public contract/schema/security/authority/persistent-data
  impact: no new document of any kind (no work item, no detailed specification). Run the relevant
  verification and `git diff --check`. The living-specification rule still applies if a living
  document's claim actually changes.
- **Medium risk** — user-visible behavior or a runtime path with bounded impact: a compact work
  item (see the size target in "Lightweight development harness") plus the living documents
  actually affected and focused regression tests. A full detailed specification is not required
  unless the change is (or turns out to be) a new independent development unit.
- **High risk** — a public contract, schema, security boundary, authentication/authorization, Agent or
  tool authority, persistent data, an irreversible or destructive action, or a change whose impact cannot
  be bounded confidently: the full procedure below (detailed specification, plan, work item, both living
  documents, independent Codex review, broad verification).

When the tier is ambiguous, use the higher one. If three or more low- or medium-risk changes land on the
same development unit or component in succession, treat the next change to it as high risk and reassess —
a sequence of individually small changes is how a single feature area silently accumulates the scope and
document sprawl that this tier system exists to prevent.

## Living specification rule

Every development change in this repository must review and update both living documents
in the same change (in the work item for medium/high risk; in the commit itself for low risk,
which has no work item):

- `docs/Agent_Workflow_통합_명세서.md`
- `docs/현재_구현_상태.md`

This rule applies to features, bug fixes, refactors, contracts, schemas, tests, security
invariants, runtime behavior, tool or Agent authority, and implementation phases. If an
internal change does not alter a public requirement, update the relevant implementation
and verification evidence so the documents still describe the code that was changed.

Do not mark work complete or create its implementation commit while either document is
missing from the change, contradicts the code, or contains stale verification results.
Module design documents under `docs/design/` supplement these documents but never replace them.

Both living documents describe only the current state: status tables, current architecture,
and what remains to be done. Do not append narrative implementation checkpoints (dated
"what happened and what it verified" write-ups for already-completed work) to either
document, and do not write them anywhere else as a separate document either. The record of
completed work is: the commit message (what changed and how it was verified), the experiment
unit (results), the work item (acceptance and verification evidence), and `PITFALLS.md`
(lessons and corrections of earlier claims). Keep each living document's own summary (a status
line, a table row, or one sentence of why it is still accurate) as the only trace in the living
documents. The former checkpoint logs were removed in the 2026-11-17 repository cleanup (see
"Repository reset exception" below); do not recreate them.

## Module design documents and structure documents

The pipeline is split into numbered modules (`NN-<slug>`). Each module has exactly two documents,
with the same ID, and they have different readers:

- **Design document — `docs/design/NN-<slug>.md`** (contract authority, for agents). The concrete
  design an implementing agent can be handed without further context: purpose and scope,
  current-to-target gap with code paths, input/output contracts (fields, types, codes, limits),
  algorithm and data flow, security invariants, error behavior, interfaces to other modules, test
  scenarios, implementation steps written as Task specs (Target, Change, Constraints, Ownership,
  Observable acceptance), completion criteria, and the decision record. `docs/design/README.md`
  lists every module and fixes the section template. Infrastructure that is not a pipeline module
  (experiment registry, self-evolution memory, EGV harness, provenance enum, Joern substrate) lives
  under `docs/design/infra/`. There is no separate plan directory: implementation steps live in the
  design document.
- **Structure page — `docs/structure/`** (explanation, for people). One HTML page per module plus
  the integrated `docs/structure/index.html`, written so that someone outside the project understands
  the module: what it does, its concrete algorithm, **which experiment or decision led to this
  structure and what it showed**, alternatives that were rejected, and its current status. Every
  module page links its design document (`modules.json` `design_doc`) and links experiment units,
  kill-tests and `PITFALLS.md` entries instead of copying numbers loosely. It does not copy contract
  detail; it links the design document's sections.

Edit only `docs/structure/src/`; regenerate with `python3 scripts/build_structure_docs.py`, and keep
`python3 scripts/build_structure_docs.py --check` and `tests/scripts/test_build_structure_docs.py`
passing. **Every design change updates both documents of the affected module in the same change** —
the design document's contract text, and the structure page's explanation, `modules.json`
`status`/`status_note`, or the overview intro. Do not let either drift behind a design decision.
The two living documents remain the current-status authority, and
`docs/OpenCheck_OSS_분석_파이프라인_결정사항.md` remains the direction authority.

## Lightweight development harness

This section applies to **medium- and high-risk** changes only — see Risk-tiered procedure
above. For those, Codex must create or update one work-item execution record under
`docs/development/work-items/` before implementation. It links the affected module design
document(s) and records only the goal, non-goals, risk level,
state, acceptance criteria, verification evidence, review disposition, and effect on both
living specifications. It must not duplicate the design document's contract or implementation steps.

Small documentation-only corrections and isolated test-only corrections may omit a
work item when their commit message states why. Every work item must record either:

- the exact update made to `docs/Agent_Workflow_통합_명세서.md` and
  `docs/현재_구현_상태.md`; or
- why each document remains accurate without a content change.

Read-only external Claude review has standing user authorization in this repository. Codex may
invoke it whenever it materially improves a plan, design, diff, or verification result without
asking again or requiring a separate request for each change. This authorization includes retrying
the same read-only review after corrections. It does not grant Claude repository-write authority,
broaden data access, or authorize external/production side effects. Verify the effective model and
effort when the task names them, and do not create a Claude Review Pack unless the task actually
needs a persisted review artifact.

Claude review is advisory unless the current task makes it a completion gate. Codex remains
responsible for understanding the implementation, disposing every finding, running the relevant
tests/lint/typecheck/build checks, and reporting unresolved serious concerns to the user.

The repository also provides `$opencheck-cross-model-workflow start|resume|review` as an opt-in
exception only when the user explicitly invokes it. It is not an automatic hook or a default or
required completion gate. Claude is read-only; Codex owns all repository writes, factual
validation, implementation, verification, and finding disposition. Claude implementation or other
write-capable remediation still requires authority from the active user task; standing review
authorization alone does not provide it.

## Orca worker model contract

Granted by the user on 2026-11-03 and durable until the user revokes it: when work is coordinated
through Orca orchestration (`orca-ide orchestration worker-start`), a Claude implementation worker
holds repository-write authority for its assigned Task. This supersedes the read-only and
Codex-only-write sentences above for Orca-dispatched workers only; those sentences still govern the
coordinator session, standing review, and `$opencheck-cross-model-workflow`.

| Role | Agent | `--model` | `--effort` | Authority |
| --- | --- | --- | --- | --- |
| Implementation worker (core code) | `claude` | `claude-opus-5-5` | `high` | Write only the files its Task spec names under Ownership |
| Test and documentation worker | `claude` | `claude-sonnet-5-5` | `medium` | Write only the tests, living documents and work items its Task spec names |
| Exploration worker | `claude` | `claude-haiku-5-5` | `low` | Read-only; returns locations and structure, never edits |
| Independent reviewer | `codex` | `gpt-6.2-sol` | `high` | Read-only; returns findings, never edits (changed to `gpt-6.2-sol` by the user on 2026-11-18, from `gpt-6.1-sol` set on 2026-11-15; earlier review records keep the model they actually used). Its prompt starts with the Core principle above |

- Always pass `--model` and `--effort` explicitly. Do not inherit agent defaults, which differ
  between `~/.codex/config.toml`, `~/.claude/settings.json` and the generated table in `~/AGENTS.md`.
  After each start, compare the receipt's `launch.requested` with `launch.effective` and report any
  difference; never claim a model from requested arguments alone.
- Every Task spec states Target, Change, Constraints, Ownership and Observable acceptance. A worker
  edits no file outside Ownership, and the coordinator dispatches fixes for review findings.
- The risk-tier, living-specification, work-item, detailed-specification and experiment-record rules
  above apply unchanged to worker output. The coordinator verifies tests, lint and `git diff --check`
  before any commit. Workers do not commit unless the Task spec says so.
- Authority excludes external or production side effects, credentials, destructive actions on data
  outside the Task, provider calls to the analysis models, and changes to this section.
- This contract concerns coordination workers only. OpenCheck's own analysis models are fixed by
  their product contracts (currently `gpt-5.6-luna` at `medium`) and are unaffected.

Target roughly 40-60 lines (about 3 KB) per work item. If the record is growing past that,
the excess is almost always narrative — cut it and reference the relevant commit SHA from the
work item (the commit message carries the detail); do not create a separate evidence file as a
new document layer. Work items created before this rule are not
retroactively shortened.

Past tracked Review Packs, Claude feedback, and work-item dispositions are historical evidence.
Do not rewrite or delete them merely because the active external-review workflow was retired.

### Repository reset exception — 2026-11-17

The owner approved one repository cleanup for publication (`chore/repo-restructure`): records that
describe only the product removed by the pipeline reset — its work items, Review Packs, Claude
feedback, the checkpoint logs, and its specifications and plans — were deleted, and raw `results/`
were untracked. They remain on the backup branch `feat/working-security-graph-phase0` and in git
history. Experiment units, `PITFALLS.md`, the experiment registry and the work items of the current
pipeline were kept. Stage II material worth reusing is kept read-only under
`docs/references/stage2-legacy/`. This exception covers that cleanup only; the rules above apply to
everything recorded after it.

## E2E experiment comparison record

Every E2E or performance experiment must update `docs/development/experiments/README.md`. Before execution, add a
`PLANNED` row that fixes the run ID, implementation revision, baseline, changed variables, unchanged conditions and model
roles. Replace planning placeholders with the exact committed revision before execution. After the terminal result, update
that row once with Analysis admission, pre/post-Critique metrics, exact candidate/discard/unresolved counts and outcome
verdict. Use `NOT_MEASURED` or `INCONCLUSIVE` when a metric was not produced; never encode those states as zero. Terminal
rows are historical comparison records and are not rewritten by later runs.

Raw prompts, responses, SQLite files, traces and evaluator output remain under `results/<target>/<run-id>/` and are not
staged automatically. `results/` is gitignored: publish only a run's small summary with `git add -f`, and list a terminal
unit's unpublished raw path in `results/INDEX.json`. The experiment table records the repository-relative raw path without copying raw content. Living
specifications keep only the current conclusion; chronological implementation and validation detail lives in the
experiment unit and the commit messages, and lessons go to `PITFALLS.md`.

### Experiment registry (unit + generated index)

실험 기록의 원천은 `docs/development/experiments/units/EXP-<id>-<slug>.md` 이며,
`experiments/README.md` 표와 `registry.json`은 `scripts/build_experiment_registry.py` 생성물이다.
PLANNED/terminal 규칙·NOT_MEASURED 금지·터미널 불변·raw 경로 규칙은 그대로 유닛에 적용된다.
새 E2E/성능 실험은 계획 전 `registry.json`을 조회하고(선례·PITFALLS), 같은 변수 선례가 있으면
새 유닛을 forking하지 않고 계보에 잇는다. 생성물은 수기 편집하지 않는다. README의 생성 블록 아래 기존 표는
registry 이전의 역사 기록이다(터미널 행 불변). 상세 계약:
`docs/design/infra/experiment-registry.md`.

## Module design document rule

A high-risk change, or any new independent capability, must have its module design document
written or updated — and reviewed by the independent reviewer — before implementation code is
written. Medium-risk changes update the affected design document sections together with their
compact work item. An implementing agent works from the design document alone; if it would need
conversation context to do the work, the design document is incomplete.

### Edit in place — no Amendment sections

Design documents describe the current contract, not its history. When a change touches something
a design document already says, **rewrite that text in place**; when the document has nothing on
it yet, **add the text in the section where it belongs**. Do not append `## Amendment — <date>`
sections, superseded-but-kept paragraphs, or dated change narrative. The history is the git log,
the commit message, the work item, the experiment unit, and `PITFALLS.md`. A new module (and a new
design document) is created only for a capability outside every existing module's scope; when
unsure, extend the closest existing module. Development-process designs (review gates, harness
rules) live under `docs/development/process/`.

The integrated specification remains the architecture authority, but it is intentionally less
detailed. For every module it must contain the module name and concise responsibility, its
implementation and design status, a link to its design document, and its position and
dependencies in the overall development order.

When implementation evidence changes a module's contract or scope, update its design document,
its structure page, the integrated specification, and the current implementation status in the
same change. Do not begin the next implementation unit until the current unit's design has been
reviewed. Pure prose corrections and verification-only status refreshes still obey the living
specification rule above when they affect either living document.
