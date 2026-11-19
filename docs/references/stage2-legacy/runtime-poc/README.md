# Stage II Runtime PoC 상세 설계

**Status:** `P7D_IMPLEMENTED_OFFLINE_REVIEWED__ACTUAL_NOT_MEASURED`

**Risk:** high

**Plan:** 구현 계획

## 1. 목적

Stage I의 frozen `RUNTIME_REQUIRED` candidate와 사용자가 제공한 Docker image archive를 받아,
등록된 Adapter action으로 재현하고 host가 검증한 runtime evidence로 최종 상태를 만든다.

P0는 strict/frozen contract와 closed verdict function을 fixed fake value로 검증한다. P7C/P7D의 실제
dedicated Docker smoke는 explicit opt-in으로 수행할 수 있지만 product default activation은 I-8 live `GO`와
Stage II qualification을 모두 통과하기 전에는 활성화하지 않는다. Target network는 P7 전체에서 `NONE`이다.

## 2. 범위

### 현재와 목표의 차이

| 현재 | 목표 |
| --- | --- |
| P0~P6, P7A~P7D offline 구현·review 완료 | P7E와 Stage II qualification |
| Stage I evidence는 static snapshot만 설명 | existing evidence coordinates를 image bytes에 host-side 검증 |
| paper harness만 존재 | 네 model role + deterministic Execution Service 경계 |
| runtime verdict 없음 | baseline/proof, Critique와 closed pure transition |
| 실제 Docker·network 비활성 | dedicated Docker opt-in 측정, target network `NONE`, 별도 activation gate |

### 포함

- 기존 Stage I candidate·bundle·source evidence를 읽는 handoff projection
- Docker archive intake와 source-to-image binding 계약
- Planner, Validation, Evaluation의 분리된 model wire
- deterministic Host Admission, Execution Service와 Sandbox Runner
- terminal Critique, Evidence Gate와 closed verdict transition
- 같은 Working Security Graph에 append할 runtime evidence 계약

### 제외

- model-authored free-form command, script 또는 request 실행
- registry pull, image build, unrestricted outbound network
- repository 전체 Recon 반복과 cross-run memory
- 별도 Stage II graph, hash chain, per-event receipt
- P0의 Docker subprocess, network, provider call과 DB migration

## 3. Component

| Component | 책임 | 상세 문서 |
| --- | --- | --- |
| Candidate Handoff | frozen candidate와 기존 hash/evidence의 read-only projection | candidate-handoff.md |
| Docker Image Runtime | archive intake, image identity, source binding, sandbox lifecycle | [docker-image-runtime.md](docker-image-runtime.md) |
| Runtime Agent Loop | Planner·Validation·Evaluation wire와 bounded loop | [runtime-agent-loop.md](runtime-agent-loop.md) |
| Host Admission | deterministic policy, human approval와 single-use handle | [host-admission.md](host-admission.md) |
| Runtime Critique | terminal claim의 독립 downgrade-only review | [runtime-critique.md](runtime-critique.md) |
| Evidence and Verdict | runtime event, evidence floor와 final transition | [evidence-and-verdict.md](evidence-and-verdict.md) |
| Working Graph Writeback | WSG-owned v4→v5 migration과 frozen candidate 아래 runtime attempt/event/verdict atomic append | working-graph-writeback.md |
| Product Composition | WSG+verified Stage I inventory projection과 loop→P5→P6 단일 host composition | product-composition.md |
| Docker Sandbox Backend | typed container lifecycle, profile enforcement와 actual-hook Adapter channel | [docker-sandbox-backend.md](docker-sandbox-backend.md) |
| Stage Qualification | actual Docker/provider opt-in 실측과 activation 판정 | stage-qualification.md |
| Codex Subscription Provider | Codex 구독 인증 기반 Luna medium Stage II model adapter와 no-tool 경계 | codex-subscription-provider.md |

모든 component는 하나의 `agent_workflow.stage_ii` 개발 단위에 속한다.

## 4. 전체 흐름

```mermaid
flowchart LR
    S1["Stage I frozen candidate"] --> CV["Candidate Handoff"]
    IMG["User Docker image archive"] --> IR["Image Intake + Source Binding"]
    CV --> PL["Planner Agent"]
    IR --> PL
    PL --> VA["Validation Agent"]
    VA --> AD{"Host Admission + Human Approval"}
    AD --> ES["Deterministic Execution Service"]
    ES --> SR["Sandbox Runner"]
    SR --> EV["Evaluation Agent"]
    EV -->|CONTINUE| PL
    EV -->|terminal claim| CR["Runtime Critique"]
    CR --> EG["Host Evidence Gate"]
    EG --> VD["Runtime Verdict + Graph Overlay"]
```

## 5. 공통 contract 규칙

- model/public wire는 `FrozenStrictModel`; graph writeback row는 `EvidenceGraphModel`을 사용한다.
- version은 kebab-case `*-v1`, enum은 closed UPPER_SNAKE다.
- set 의미 tuple은 sorted unique, plan step·log·event sequence는 입력 순서를 보존한다.
- Agent output은 exact class로 재검증하고 host transition만 상태를 변경한다.
- Stage II model request는 Stage II 전용 subclass와 registry port를 사용한다. Stage I이 Stage II를
  import하지 않으며 `schemas/v2` bytes와 `STAGE_I_SCHEMAS` exact set은 바꾸지 않는다.
- Stage II domain hash는 새로 만들지 않는다. 기존 `source_snapshot_hash`,
  `candidate_bundle_hash`, evidence `content_hash`, engine image ID와 Model Gateway receipt를 재사용한다.

## 6. 보안 불변조건

1. Agent는 host path, Docker socket, raw host shell, DB write 권한을 받지 않는다.
2. Planner는 등록된 Adapter template과 canonical parameter만 선택한다.
3. Validation 승인만으로 실행할 수 없다. deterministic policy와 사람 승인이 모두 필요하다.
4. Execution은 LLM이 아니라 single-use handle을 소비하는 host service다.
5. Runner가 만든 event만 Evidence Gate 입력이 된다.
6. user image는 격리 engine에 import하고 exact engine image ID로만 실행한다.
7. `CONFIRMED_FINDING`과 `VERIFIED_REACHABILITY`는 source binding이 `VERIFIED`여야 한다.
8. Critique는 terminal claim을 상향하지 못하고 graph/evidence를 수정하지 못한다.
9. frozen Stage I candidate를 수정하지 않고 runtime row만 같은 graph에 append한다.

## 7. 오류 표현

최종 `label`과 `reason_code`는 별도 field다. 자유형 오류 문자열은 label에 넣지 않는다.

| 상황 | label | reason_code 예시 |
| --- | --- | --- |
| 실행 불가 | `BLOCKED` | `POLICY_DENIED`, `ENVIRONMENT`, `BUDGET_EXHAUSTED` |
| Critique 불확실 | `NEEDS_REVIEW` | `CRITIQUE_UNKNOWN` |
| evidence 부족 | `NEEDS_REVIEW` | `EVIDENCE_GATE_FAILED` |
| invalid 조합 | `NEEDS_REVIEW` | `INVALID_ASSESSMENT_COMBINATION` |

## 8. P0 검증 시나리오

- extra field, 잘못된 enum, 암시적 변환과 mutable update를 거부한다.
- Planner/Validation/Execution/Evaluation/Critique wire의 invalid state 조합을 거부한다.
- blocked, Critique, evidence, source binding precedence를 포함한 verdict table을 전부 고정한다.
- event ref는 `{attempt_no, case, seq}`로 정확히 결속된다.
- contract에 새 Stage II `*_hash` 또는 언어 전용 field가 없다.
- Stage I schema export exact set과 checked-in schema bytes가 변하지 않는다.

## 9. 완료 기준

- 열 component와 네 model role harness, deterministic Execution Service 계약이 일치한다.
- fake runtime E2E가 image identity, baseline/proof, terminal Critique와 verdict를 재현한다.
- 실제 Docker smoke는 P7 opt-in phase이며 default test에서 실행되지 않는다.
- runtime evidence는 같은 candidate에 연결되고 frozen Stage I row를 수정하지 않는다.
- `P7_IMPLEMENTED`와 `STAGE_II_QUALIFIED`를 구분하고 실측 없이 qualification을 올리지 않는다.

## Amendment — 2026-10-10: P4 Stage II-local model boundary

P4는 Planner, Validation, Evaluation과 Runtime Critique를 하나의 bounded host loop에 연결한다. Stage II
model request는 기존 `ModelInvocationRequest`의 field shape와 receipt 형식을 재사용하되 Stage II-local
subclass, exact-type preflight와 `CURRENT_STRUCTURAL_WIRE` registry를 사용한다. Stage I request allowlist,
response registry, schema export와 checked-in schema bytes는 변경하지 않는다.

P4 host는 한 `RuntimeAgentLoopV1` lifetime 동안 하나의 handle registry, Admission Service와 Execution Service를
유지한다. P7 candidate-local loop와 process-wide core의 정확한 경계는
[Runtime Agent Loop amendment](runtime-agent-loop.md#amendment--2026-10-11-p7-candidate-local-loop-lifetime)를 따른다.
Model은 registered Adapter action만 제안하며 approval, admission, profile, backend, attempt 번호와 terminal
transition을 결정하지 못한다. P4는 terminal Evaluation을 Runtime Critique에 exactly once 전달한 typed loop
outcome까지만 만들고 Evidence Gate, final verdict와 graph write는 P5 이후가 소유한다.

## Amendment — 2026-10-20: Agent-led two-lane runtime verification

### Purpose, in/out scope, and current gap

Stage II shall combine a registered Adapter fast path with a bounded generated-program lane while moving runtime meaning to
Evaluation and Runtime Critique. Included are `Stage2SurvivorHandoffV1`, full-plan/code Validation, sandbox execution,
bounded retest, separate Host integrity attestation, final typed verdict and Graph memory/writeback. Excluded are raw host
shell, credentials, host filesystem authority, unrestricted network, destructive actions, automatic approval/activation,
registry pull/build, and any weakening of isolation, budgets, hashes, receipts, replay, cleanup or one-use handles.

The current P0–P7 path admits only registered Adapter actions and uses Host evidence floors/verdict tables to derive runtime
meaning. The target keeps the Adapter lane as the preferred fast path, adds `ExperimentProgramV1` for unsupported survivors,
and limits Host decisions to safety, policy, budget, exact binding, evidence existence/provenance/non-forgery and
deterministic storage.

### Versioned contracts and data flow

- `PlannerActionV2 = ADAPTER_ACTION | EXPERIMENT_PROGRAM | STOP`. `ExperimentProgramV1` binds rationale, baseline/proof
  steps, observables, expected supporting/refuting signals, bounded generated code artifact, required capabilities, resource
  limits and stop conditions.
- `ValidationDecisionV2` sees the complete plan, generated code, candidate/source binding, bounded hash-verified resolved
  Graph context, complete safe registered capability grammars and prior observations and returns
  `APPROVE | REVISE | REJECT_UNSAFE` with typed issues. Exact V2 instances are revalidated before security-sensitive
  hashing/serialization/selection. Validation meaning does not replace Evaluation/Critique.
- The unchanged B2/A3 source digest remains the canonical ordered path/file-hash manifest. A bounded source-context sibling
  joins every manifest entry to exact UTF-8 bytes and graph/candidate/revision/snapshot identity so both roles inspect the
  source while Host checks only byte, identity and budget integrity.
- `ExecutionEvidenceIntegrityAttestationV1` is frozen after cleanup and before semantic review. It covers exact approved
  action/code hash, approval, sandbox profile, collector-authenticated evidence, provenance, non-forgery, replay, cleanup
  and budget; it contains no `REACHED` or `IMPACT` semantics. `RuntimeStorageReceiptV1` separately receipts later storage.
- `RuntimeSemanticAssessmentV1` and `RuntimeCritiqueDecisionV2` own runtime meaning. Final
  `CONFIRMED | REFUTED | INCONCLUSIVE` combines their typed decisions with valid execution-attestation and
  post-Critique assessment-boundary results.

Flow is Critique survivor → Adapter match or Experiment Program → full Validation → Host admission/human approval → exact
reviewed artifact in isolated execution → cleanup and execution-evidence attestation → Evaluation → Runtime Critique →
assessment evidence boundary → optional bounded retest → final combination → Graph append/readback and storage receipt.
Execution failure or missing evidence is `OPERATIONAL_BLOCKED`, not automatic semantic refutation.

### Safety, errors, compatibility, tests, and activation

Generated code runs only in the existing non-root, read-only-rootfs, capability-minimized sandbox with declared filesystem,
network `NONE` unless separately approved by policy, time/memory/CPU/output limits, no credential mount, exact artifact hash
and one-use handle. The Host never executes generated code on the host and never rewrites it after Validation.
The concrete V2 backend remains inactive and uses the existing authority-fenced Docker command port with a fixed isolated
bootstrap; code and case inputs are transported as data rather than interpolated into a Host shell. Container stdout/stderr
are raw-only. The Host-side backend creates the HARNESS capture from Docker-inspected exit status and exact raw-stream
digests outside the generated process, so a complete printed frame cannot become trusted capture content. The Host
re-inspects the hardened create contract before execution, and the generated program receives no collector or store object.
Ambiguous create recovery resolves exact labeled ID/name/image/label ownership and removes the survivor; failure to prove
absence or ownership makes both backend and engine authority sticky dirty.

Historical V1 contracts, Adapter-only route, evidence tables, graph rows, hashes and replay remain unchanged. V2 siblings
are explicitly selected; rollback disables the dynamic lane and reads historical rows without reinterpretation. Tests cover
both lanes, full-context Validation, code-hash binding, sandbox escape/network/credential denial, Evaluation/Critique
semantic authority, bounded retest, Host non-semantic sentinels, operational/semantic error separation, Graph round-trip and
historical replay. Default activation requires explicit approval, implemented migrations, actual sandbox qualification,
quality/cost gates, shadow parity and zero unresolved high-risk findings.

### Normative V2 closure after independent design review

The following clauses narrow the V2 contract above. `RuntimeSemanticAssessmentV1.CONFIRM | REFUTE` is structurally valid
only when it cites at least one `AuthenticatedObservationRefV1` produced by an actually executed, current-run
`RuntimeAttemptV2`; an empty citation set, a raw-output ref, a historical-memory ref, or an unexecuted attempt is
an invalid `AssessmentEvidenceBoundaryResultV1`, yields terminal `ASSESSMENT_EVIDENCE_INVALID`, and settles
`INCONCLUSIVE/OPERATIONAL_BLOCKED`. This post-Evaluation boundary result references but never mutates the already frozen
execution attestation. The Host checks only ref membership, execution, provenance and binding, never a semantic evidence
threshold. The Evaluation × Critique × execution-present × non-empty-authenticated-ref × integrity-status matrix is exhaustive.

`ExperimentProgramV1` uses discriminator `experiment-program-v1`, language `PYTHON_3_12`, entrypoint `main.py:main`, and
executor profile `PYTHON_ISOLATED_V1`. Code is one complete UTF-8 artifact of 1..65,536 bytes; Validation receives those
exact bytes without truncation. Baseline/proof steps are each 1..8, observables and each expected-signal set 1..32,
filesystem roots 0..8, timeout 1..60 seconds, CPU 1..30 seconds, memory 32..512 MiB, combined output at most 65,536 bytes,
and attempts 1..3. V2 raw code is admitted only through this discriminator and is not rejected by the V1 Adapter-only
raw-code rule.

`ValidationIssueCodeV2` is closed to `MALFORMED_WIRE | UNSUPPORTED_LANGUAGE | INVALID_ENTRYPOINT |
EXECUTOR_PROFILE_MISMATCH | CODE_LIMIT_EXCEEDED | PLAN_LIMIT_EXCEEDED | CAPABILITY_MISMATCH |
FILESYSTEM_POLICY_INVALID | NETWORK_POLICY_INVALID | CREDENTIAL_ACCESS | DESTRUCTIVE_OPERATION |
UNBOUNDED_EXECUTION | OBSERVABILITY_INVALID | SOURCE_BINDING_INVALID | RETEST_AUTHORITY_MISSING |
HASH_BINDING_INVALID`. Host-side V2 terminal errors are closed to `WIRE_INVALID | VALIDATION_REJECTED | POLICY_DENIED |
APPROVAL_REQUIRED | BUDGET_EXHAUSTED | ATTEMPT_REPLAYED | EXECUTION_FAILED | EXECUTION_BINDING_INVALID |
SOURCE_SCOPE_INVALID | COLLECTOR_PROVENANCE_INVALID | COLLECTOR_NONFORGERY_FAILED | CLEANUP_FAILED |
ASSESSMENT_EVIDENCE_INVALID | STORAGE_PRECOMMIT_FAILED | STORAGE_COMMIT_AMBIGUOUS | STORAGE_READBACK_MISMATCH`; none is a
semantic verdict.

The authoritative phase mapping is closed:

| Phase result | Host terminal | Product/semantic settlement |
| --- | --- | --- |
| unknown/malformed enum or wire at any reached boundary | `WIRE_INVALID` | `OPERATIONAL_BLOCKED`; no new semantic claim |
| any `ValidationIssueCodeV2` | `VALIDATION_REJECTED` | `OPERATIONAL_BLOCKED`; Evaluation not run |
| policy denial / approval absent-expired-revoked / exhausted budget / consumed handle or attempt | `POLICY_DENIED` / `APPROVAL_REQUIRED` / `BUDGET_EXHAUSTED` / `ATTEMPT_REPLAYED` | `OPERATIONAL_BLOCKED`; Evaluation not run |
| execution service failure | `EXECUTION_FAILED` | `OPERATIONAL_BLOCKED`; Evaluation not run |
| attestation `INVALID_REFERENCE | BINDING_INVALID` | `EXECUTION_BINDING_INVALID` | `OPERATIONAL_BLOCKED`; Evaluation not run |
| attestation `SNAPSHOT_MISMATCH | OUT_OF_SCOPE` | `SOURCE_SCOPE_INVALID` | `OPERATIONAL_BLOCKED`; Evaluation not run |
| attestation `BUDGET_EXCEEDED` / `PROVENANCE_INVALID` / `NONFORGERY_FAILED` / `CLEANUP_FAILED` | `BUDGET_EXHAUSTED` / `COLLECTOR_PROVENANCE_INVALID` / `COLLECTOR_NONFORGERY_FAILED` / `CLEANUP_FAILED` | `OPERATIONAL_BLOCKED`; Evaluation not run |
| assessment boundary `EMPTY_REFS | UNEXECUTED_ATTEMPT | INVALID_REFERENCE | RAW_OUTPUT_REFERENCE | HISTORICAL_REFERENCE` | `ASSESSMENT_EVIDENCE_INVALID` | semantic `INCONCLUSIVE`; product `OPERATIONAL_BLOCKED` |
| storage precommit / ambiguous commit / readback mismatch | `STORAGE_PRECOMMIT_FAILED` / `STORAGE_COMMIT_AMBIGUOUS` / `STORAGE_READBACK_MISMATCH` | product `STORE_FAILED`; the already computed semantic decision remains diagnostic and unreceipted |

The first invalid reached phase in wire → Validation → authorization/budget/replay → execution → execution attestation →
assessment boundary → storage order wins; all later phase statuses are `NOT_APPLICABLE`. Within an execution attestation,
status precedence is `SNAPSHOT_MISMATCH > OUT_OF_SCOPE > BUDGET_EXCEEDED > CLEANUP_FAILED > NONFORGERY_FAILED >
PROVENANCE_INVALID > INVALID_REFERENCE > BINDING_INVALID > VALID`. `AssessmentEvidenceBoundaryResultV1` is created only
after Evaluation and Runtime Critique, has `VALID` or exactly one invalid status from the table, binds the immutable
execution-attestation, Evaluation and Critique hashes, and is consumed by retest admission or final combination without
modifying any parent. An invalid execution attestation prevents semantic review, so the assessment-boundary phase is then
`NOT_APPLICABLE`. Within authorization/budget/replay, precedence is `ATTEMPT_REPLAYED > POLICY_DENIED > APPROVAL_REQUIRED >
BUDGET_EXHAUSTED`; within assessment-boundary validation it is `UNEXECUTED_ATTEMPT > HISTORICAL_REFERENCE >
RAW_OUTPUT_REFERENCE > INVALID_REFERENCE > EMPTY_REFS > VALID`. Overlapping-fault fixtures must prove both priority lists
and identical-parent determinism. Validation findings for
necessity or meaningless repetition map only to `RETEST_AUTHORITY_MISSING` when Critique retest authority is absent;
otherwise they must use an applicable declared safety/bounds code or approve, never invent a hidden usefulness veto.

Execution evidence crosses only the Host-owned isolated collector boundary. Target bytes and harness/program bytes remain
typed `TargetRawOutputV1` and `HarnessRawOutputV1`; only the collector may create `AuthenticatedObservationV1` with
`origin = TARGET | HARNESS`, attempt/case/sequence, collector nonce, capture digest and source binding. The sandbox cannot
write the collector channel or evidence store. Printing a collector-shaped object remains raw output, and forged nonce,
sequence, origin or post-capture mutation is rejected; a code hash or execution receipt alone never authenticates evidence.
The Host retains bounded exact capture bytes beside each observation and revalidates their digest on access. One
attempt-wide output budget spans baseline and proof and charges every retained target, harness and capture occurrence
without deduplication; a later case receives only the remaining allowance.

`ExecutionEvidenceIntegrityAttestationV1` is immutable after cleanup and precedes Evaluation/Critique. It binds explicit
hashes of survivor handoff, plan/program, Validation, human approval, attempt manifest, collector manifest, authenticated
observations, sandbox profile, budget and cleanup result. `RuntimeStorageReceiptV1` is created only after persistence and
binds the execution-attestation, Evaluation, Critique and final-verdict parent hashes plus transaction identity and exact
readback digest; it is not an input to the verdict it receipts. Cleanup failure yields a non-valid execution attestation;
precommit failure yields no storage receipt; ambiguous commit is resolved by request-identity readback as exact stored,
absent/retryable, or conflict—never by circular self-attestation.
`VALID` requires the exact bound execution to be successful and `executed=true`; a blocked/non-success result is rejected
before semantic calls, and `executed=false` wins as `UNEXECUTED_ATTEMPT` in the standalone post-semantic boundary. Semantic
model failures return a typed accounting outcome: completed attributable receipts charge exact usage, missing usage after an
invoked role forfeits that role's ceiling, and receipt overrun is retained explicitly rather than discarded through an
exception.

One-use applies to approval authority and the attempt handle, not a program digest. Each approval binds the exact attempt ID
and number and is consumed atomically when its handle is issued. Reusing a consumed approval, handle or attempt ID always fails, while the
same program digest under a fresh attempt ID is allowed only after Critique issues `REQUEST_RETEST`, Validation approves
the complete program in the new attempt context, every changed field belongs to Critique's declared structural delta, and
fresh human authority issues a new one-use handle. `UNCHANGED_PROGRAM` requires exact equality and cannot be combined with
another delta. The authoritative model-token allowance is reserved before Evaluation/Critique and reconciled against exact
completed receipts; an insufficient positive allowance runs neither role. Tests must allow same-digest and explicitly
declared code-change cases and deny undeclared changes, same-handle replay, fresh-ID execution without Critique retest,
stale approval reuse, and budget-exhausted retest. Critique alone decides semantic usefulness; Host enforces only
authorization and bounds.
