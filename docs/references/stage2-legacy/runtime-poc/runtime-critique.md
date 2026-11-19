# Runtime Critique Component

## 책임

Evaluation의 terminal claim을 독립적으로 검토해 과장, invalid event ref와 대체 설명을 찾는다.
Critique는 action마다 호출하지 않고 terminal claim에서 한 번 호출한다.

## 입력

- frozen candidate route와 runtime gap
- closed attempt summary에 보존된 exact admitted action과 expected outcome
- summary가 보존한 execution/case status와 terminal Evaluation이 참조한 host event
- terminal `EvaluationOutputV1`
- terminal Evaluation의 event key로 resolve한 bounded event 목록

Critique는 새 tool, action, graph read 또는 runtime execution 권한이 없다.

## `RuntimeCritiqueOutputV1`

| Field | Type / bound | 규칙 |
| --- | --- | --- |
| `version` | literal `runtime-critique-output-v1` | 필수 |
| `disposition` | `KEEP | DOWNGRADE | UNKNOWN` | closed |
| `issue_codes` | sorted unique tuple 0..16 | closed enum |
| `rationale` | text 1..1024 | event-backed 요약 |

`RuntimeCritiqueIssueCode`:
`OVERCLAIMED_REACHABILITY | OVERCLAIMED_IMPACT | EVENT_REF_INVALID |
ALTERNATIVE_EXPLANATION | OUTPUT_CONTEXT_INSUFFICIENT | SOURCE_BINDING_WEAK`

`KEEP`은 issue가 없어야 한다. `DOWNGRADE` 또는 `UNKNOWN`은 issue가 하나 이상이어야 한다.

## host 적용

- Critique는 assessment, reachability, impact와 event를 직접 바꾸지 않는다.
- `DOWNGRADE`가 `CONFIRMED_CLAIM`에 적용되고 issue가
  `OVERCLAIMED_IMPACT | ALTERNATIVE_EXPLANATION`의 subset일 때만
  `VERIFIED_REACHABILITY` 수준을 검토할 수 있다.
- `OVERCLAIMED_REACHABILITY | EVENT_REF_INVALID | OUTPUT_CONTEXT_INSUFFICIENT |
  SOURCE_BINDING_WEAK`가 포함된 downgrade, 다른 claim의 `DOWNGRADE`와 모든 `UNKNOWN`은
  `NEEDS_REVIEW`로 보낸다.
- Critique output만으로 label을 상향하거나 evidence를 충분하다고 판단할 수 없다.

## 완료 기준

- forged event ref와 overclaim fixture를 낮춘다.
- valid terminal claim은 `KEEP`으로 보존한다.
- 어떤 입력에서도 Critique가 더 강한 final label을 만들지 못한다.

## Amendment — 2026-10-10: P4 invocation boundary

Runtime Critique는 terminal `EvaluationOutputV1`에만 exactly once 호출한다. Host block, Validation/admission
denial, Execution block과 Evaluation `CONTINUE`에는 호출하지 않는다. Critique request는 frozen candidate,
exact admitted action과 expected outcome을 포함한 closed attempt summaries, terminal Evaluation과 그
Evaluation이 참조한 key로 resolve한 host event만 untrusted block으로 받으며 전체 attempt record, raw
stdout/stderr, tool, graph
read, execution과 approval capability가 없다. Boundary failure가 발생하면 terminal Evaluation을 보존한 채
P5가 `NEEDS_REVIEW`로 처리할 수 있는 typed failure를 반환한다. Critique는 supplied host event에 모두
resolve된 terminal Evaluation만 받으며 Evaluation `BLOCKED_CLAIM`에는 호출하지 않는다.

Critique projection의 canonical UTF-8 bytes가 per-request ceiling을 넘으면 model을 호출하지 않고 terminal
Evaluation을 보존한 `BOUNDARY_FAILURE/CRITIQUE/BUDGET_EXCEEDED`를 반환한다.
Projection builder가 operational `Exception`을 내면 terminal Evaluation을 폐기하지 않고
`BOUNDARY_FAILURE/CRITIQUE/CONFIGURATION_ERROR`로 끝낸다. 이 Critique 전용 precedence가 일반 prompt-builder
host environment block보다 우선한다.

## Amendment — 2026-10-20: semantic Runtime Critique with bounded retest

### Purpose, scope, and current gap

Runtime Critique shall independently decide whether the execution evidence supports the candidate meaning and may request
one bounded retest path. Included are full plan/code/context review inputs, alternative explanations, causal critique and
typed retest requests. Excluded are execution/admission authority, graph writes, evidence creation, approval, budget
changes, raw host shell, credentials, unrestricted network, and direct final-label issuance.

The historical terminal-only `KEEP | DOWNGRADE | UNKNOWN` contract remains replayable. The target sibling is
`RuntimeCritiqueDecisionV2` with `KEEP | REJECT | REQUEST_RETEST | INCONCLUSIVE`, cited event/observation refs, issue codes,
alternative-explanation codes, and optional bounded `RetestRequestV1`. It may review terminal or retestable Evaluation
output; it cannot mutate that output.

### Inputs, flow, and safety invariants

Critique receives the complete approved plan, Adapter action or `ExperimentProgramV1`, exact reviewed code digest and the
complete cap-bounded code artifact, candidate/Graph provenance and counterevidence, Validation decision, admission profile,
baseline/proof results, bounded raw observations, Evaluation decision and execution-evidence integrity attestation. Trusted instructions remain separate
from all target/code/runtime material.

Evaluation → Runtime Critique → `KEEP`/`REJECT`/`INCONCLUSIVE`, or `REQUEST_RETEST` → Planner. A retest must name the
semantic question, expected supporting/refuting signals, allowed plan delta and cited observations. Host enforces remaining
attempt/time/token/tool/output/resource budget, exact attempt-handle non-replay, fresh approval and sandbox. Evaluation and
Critique model work uses a pre-call conservative token reservation bound to that authoritative budget and reconciles exact
completed receipt usage; no semantic role runs when the reservation is insufficient. The Host
does not judge whether the retest is semantically useful. Validation reviews the revised full plan/code before admission.

### Errors, compatibility, tests, and activation

Malformed/foreign refs, oversized input, exhausted budget, invalid binding or unavailable model is a typed boundary or
operational failure and yields `INCONCLUSIVE`, never semantic `REJECT`. Historical V1 calls remain exactly-once terminal and
unchanged; V2 is explicitly selected, and rollback ignores it. No V1 `DOWNGRADE` is auto-mapped to V2 `REJECT`.
If Evaluation or Critique fails after model egress, `MODEL_FAILED` preserves every attributable receipt and charges exact
known usage. Missing receipt/usage after an invoked provider or timeout forfeits that role's reserved ceiling; an over-limit
receipt records the exact overrun and zero-clamps the remaining allowance. No such failure creates an assessment boundary.

Tests cover causal alternative rejection, valid keep, bounded retest, duplicate/unbounded retest denial, full-context/code
visibility, ref tamper, operational-vs-semantic separation, cross-version rejection and zero Critique execution authority.
Activation requires implemented V2 loop wiring, budget/sandbox regressions, shadow measurement and explicit approval.

### Normative retest and integrity inputs

Runtime Critique receives the immutable pre-semantic `ExecutionEvidenceIntegrityAttestationV1`, never a receipt that
depends on the later verdict or storage transaction. Its observation citations distinguish current-run
`AuthenticatedObservationRefV1` from read-only `HistoricalMemoryRefV1`; historical material may inform interpretation but
cannot satisfy current attempt membership or the non-empty evidence requirement for `CONFIRM`/`REFUTE`.

`REQUEST_RETEST` is Critique's semantic-usefulness decision and binds the semantic question, permitted plan delta,
expected supporting/refuting signals and cited current observations. Program or Adapter digest equality with a prior
attempt is allowed: a same-digest retest uses a fresh attempt ID only after complete Validation in the new context and fresh
human approval issues a new one-use handle. `UNCHANGED_PROGRAM` is exclusive and requires exact equality; otherwise the Host
compares only structural field groups for `CASE_INPUTS`, `OBSERVABLES`, `EXPECTED_SIGNALS`, `PROGRAM_CODE` and
`RESOURCE_BOUNDS`, rejecting fields outside Critique's declared set without judging their meaning. Reusing an attempt
ID/handle, reusing approval, omitting the Critique request, declaring contradictory deltas, changing an undeclared field or
exceeding budget is denied. Tests include same-digest/new-handle allowance, an explicitly allowed code delta and each denial
independently; Host performs no usefulness or evidence-strength judgment.
