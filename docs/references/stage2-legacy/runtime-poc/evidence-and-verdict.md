# Evidence and Verdict Component

## 책임

Sandbox Runner event를 candidate와 attempt에 결속하고, Evaluation과 Critique가 최소 증거 조건을
충족할 때만 final label로 변환한다.

## `RuntimeEventV1`

| Field | Type / bound | 의미 |
| --- | --- | --- |
| `version` | literal `runtime-event-v1` | 필수 |
| `candidate_id` | identifier ≤128 | frozen candidate |
| `attempt_no` | integer 1..64 | attempt key |
| `case` | `BASELINE | PROOF` | Runner가 둘 다 소유 |
| `seq` | integer 1..256 | case 안 strictly increasing |
| `kind` | `ENTRY | PROBE_HIT | DISPATCH | SINK_CALL | GUARD_EFFECT | ORACLE` | closed |
| `node_id` | identifier ≤128 | existing 또는 runtime overlay node |
| `entry_rooted` | bool | host trace property |
| `canary_state` | `ABSENT | PRESENT | NOT_APPLICABLE` | case와 일치 |
| `dispatch_target_node_id` | identifier or null | DISPATCH에서만 사용 |
| `output_ref` | identifier ≤128 or null | bounded host output row ref |

Event sequence는 발생 순서를 보존한다. `RuntimeEventRefV1`은
`{attempt_no, case, seq}`이며 attempt scope 없는 string ref를 금지한다.

P7D actual-hook Adapter는 seed kind별 실제 관찰값으로 canary state를 정한다. `ENTRY`는 callable material
argument, source `PROBE_HIT`은 registered source local, `SINK_CALL`은 registered sink local, `ORACLE`은 registered
oracle local을 읽는다. Exact canary가 있으면 `PRESENT`, 없으면 BASELINE에서 `ABSENT`, PROOF에서
`NOT_APPLICABLE`이다. BASELINE에서 canary가 관찰되거나 case label만으로 state를 만든 frame은
`BACKEND_ERROR`다. 이 규칙은 기존 `RuntimeEventV1`의 case/state validator를 바꾸지 않는다.

P3 v1은 route 밖 node/dispatch target을 임의 수용하지 않는다. Registered first-party Adapter materializer가
미리 선언한 bounded runtime-overlay allowlist에 속할 때만 off-route `DISPATCH`/`GUARD_EFFECT` evidence를
정규화하며, 그 밖의 node는 event collection failure로 닫는다.

## Evidence floor

- outcome은 candidate, bundle, source snapshot과 image ID에 exact 결속되고, 모든 ref는 같은 candidate와
  enclosing recorded attempt/case의 event에 resolve되어야 한다.
- `REACHED`는 한 successful floor attempt의 entry-rooted
  `ENTRY → source PROBE_HIT → SINK_CALL`과 canary continuity가 필요하다. Current v1은 gap ID→route hop
  mapping을 보존하지 않으므로 dispatch/guard gap event를 필수로 만들지 않는다.
- `OBSERVED`는 같은 successful attempt의 full `BASELINE` event set에 `ORACLE`이 없고, cited `PROOF`
  event에 admitted action의 non-null `impact_oracle_id`와 일치하는 positive `ORACLE`이 있어야 한다.
- `CONTRADICTED`는 candidate route node에서 expected next hop과 다른 target으로 간 positive `DISPATCH`가
  필요하며 target은 off-route 또는 source와 같거나 이전 route node여야 한다. Forward skip은 contradiction으로
  쓰지 않는다.
  Direction을 표현하지 않는 `GUARD_EFFECT`는 v1 contradiction evidence가 아니다.
- `NOT_REACHED`는 정상 준비된 Adapter의 completed baseline/proof가 필요하지만 false positive를 뜻하지
  않는다. Floor action은 candidate sink를 probe해야 한다. `NOT_REACHED`와 `CONTRADICTED`는 status와 무관한
  모든 retained PROOF event를 스캔하며,
  entry-rooted/canary-present candidate-sink call이 하나라도 있으면 insufficient다. `CONTRADICTED`는 같은
  source의 expected-hop dispatch도 어떤 retained PROOF event에 없어야 한다. `TARGET_FAILED` case의 positive
  event도 counter-evidence다.

## Closed reason enum

`RuntimeBlockedReason`:

```text
POLICY_DENIED | APPROVAL_REQUIRED | APPROVAL_EXPIRED | VALIDATION_REJECTED
| ENVIRONMENT | UNSUPPORTED_ADAPTER | BUDGET_EXHAUSTED | NO_PROGRESS
| IMAGE_REJECTED | IMAGE_STORAGE_LIMIT | SOURCE_BINDING_MISMATCH
| TIMEOUT | RESOURCE_LIMIT | CLEANUP_FAILED
```

Admission deny code는 exact mapping을 사용한다.

| Deny code | RuntimeBlockedReason |
| --- | --- |
| `CANDIDATE_MISMATCH` | `POLICY_DENIED` |
| `BUNDLE_MISMATCH` | `POLICY_DENIED` |
| `SNAPSHOT_MISMATCH` | `POLICY_DENIED` |
| `IMAGE_MISMATCH` | `IMAGE_REJECTED` |
| `ACTION_MISMATCH` | `POLICY_DENIED` |
| `TEMPLATE_NOT_ALLOWED` | `UNSUPPORTED_ADAPTER` |
| `PARAMETER_NOT_ALLOWED` | `POLICY_DENIED` |
| `PROBE_NOT_ALLOWED` | `POLICY_DENIED` |
| `ORACLE_NOT_ALLOWED` | `POLICY_DENIED` |
| `SANDBOX_PROFILE_DENIED` | `POLICY_DENIED` |
| `APPROVAL_REQUIRED` | `APPROVAL_REQUIRED` |
| `APPROVAL_EXPIRED` | `APPROVAL_EXPIRED` |
| `BUDGET_EXHAUSTED` | `BUDGET_EXHAUSTED` |
| `SOURCE_BINDING_MISMATCH` | `SOURCE_BINDING_MISMATCH` |

Case timeout/resource/cleanup은 Execution error가 아니라 `TIMEOUT | RESOURCE_LIMIT |
CLEANUP_FAILED` blocked reason이다. image import/storage block은 pre-loop에서
`IMAGE_REJECTED | IMAGE_STORAGE_LIMIT`으로 정규화한다.

`RuntimeVerdictReasonCode`는 `RuntimeBlockedReason`과 다음 값을 합친 closed union이다.

```text
CRITIQUE_UNKNOWN | CRITIQUE_DOWNGRADE | EVIDENCE_GATE_FAILED
| INVALID_ASSESSMENT_COMBINATION | SOURCE_BINDING_UNVERIFIED
```

## `VerdictDecisionInputV1`

| Field | Enum |
| --- | --- |
| `version` | literal `verdict-decision-input-v1` |
| `assessment` | terminal assessment 5종; `CONTINUE` 금지 |
| `expectation_match` | `MATCHED | PARTIAL | NOT_MATCHED | NOT_EVALUATED` |
| `reachability` | `REACHED | PARTIAL | NOT_REACHED | CONTRADICTED | NOT_EVALUATED` |
| `impact` | `OBSERVED | NOT_OBSERVED | NOT_EVALUATED` |
| `failure_class` | `NONE | TARGET_BEHAVIOR | HARNESS | ENVIRONMENT | POLICY | BUDGET` |
| `critique` | `KEEP | DOWNGRADE | UNKNOWN` |
| `critique_issue_codes` | sorted unique tuple 0..16 of `RuntimeCritiqueIssueCode` |
| `evidence_gate` | `SUFFICIENT | INSUFFICIENT | INVALID` |
| `source_binding` | `DECLARED | VERIFIED` |
| `blocked_reason` | `RuntimeBlockedReason` or null |
| `host_blocked_reason` | `RuntimeBlockedReason` or null; host record에서만 생성 |

Terminal assessment:
`CONFIRMED_CLAIM | SUPPORTED_CLAIM | NOT_TRIGGERED_CLAIM | CONTRADICTED_CLAIM |
BLOCKED_CLAIM`.

## ordered transition

아래 순서가 overlap precedence다.

1. schema, Evaluation validity table 또는 Critique validity rule 밖의 combination이면
   `NEEDS_REVIEW / INVALID_ASSESSMENT_COMBINATION`.
2. `BLOCKED_CLAIM + NOT_EVALUATED reachability/impact + ENVIRONMENT|POLICY|BUDGET failure_class +
   non-null blocked_reason`이고 `blocked_reason = host_blocked_reason`이면 Critique/evidence/source
   상태와 무관하게
   `BLOCKED / <blocked_reason>`.
3. Critique가 `UNKNOWN`이면 `NEEDS_REVIEW / CRITIQUE_UNKNOWN`.
4. Critique가 `DOWNGRADE`인데 assessment가 `CONFIRMED_CLAIM`이 아니거나 issue가
   `OVERCLAIMED_IMPACT | ALTERNATIVE_EXPLANATION`의 subset이 아니면
   `NEEDS_REVIEW / CRITIQUE_DOWNGRADE`.
5. evidence gate가 `INSUFFICIENT` 또는 `INVALID`면
   `NEEDS_REVIEW / EVIDENCE_GATE_FAILED`.
6. remaining terminal mapping을 적용한다.

| Assessment | Reachability | Impact | Critique | Source | label | reason_code |
| --- | --- | --- | --- | --- | --- | --- |
| `CONFIRMED_CLAIM` | `REACHED` | `OBSERVED` | `KEEP` | `VERIFIED` | `CONFIRMED_FINDING` | null |
| `CONFIRMED_CLAIM` | `REACHED` | `OBSERVED` | `DOWNGRADE` with impact-only issues | `VERIFIED` | `VERIFIED_REACHABILITY` | `CRITIQUE_DOWNGRADE` |
| `CONFIRMED_CLAIM` | `REACHED` | `OBSERVED` | `KEEP` | `DECLARED` | `RUNTIME_SUPPORTED` | `SOURCE_BINDING_UNVERIFIED` |
| `CONFIRMED_CLAIM` | `REACHED` | `OBSERVED` | valid `DOWNGRADE` | `DECLARED` | `RUNTIME_SUPPORTED` | `SOURCE_BINDING_UNVERIFIED` |
| `SUPPORTED_CLAIM` | `REACHED` | `NOT_OBSERVED | NOT_EVALUATED` | `KEEP` | `VERIFIED` | `VERIFIED_REACHABILITY` | null |
| `SUPPORTED_CLAIM` | `REACHED | PARTIAL` | `NOT_OBSERVED | NOT_EVALUATED` | `KEEP` | `DECLARED` | `RUNTIME_SUPPORTED` | `SOURCE_BINDING_UNVERIFIED` |
| `SUPPORTED_CLAIM` | `PARTIAL` | `NOT_OBSERVED | NOT_EVALUATED` | `KEEP` | `VERIFIED` | `RUNTIME_SUPPORTED` | null |
| `NOT_TRIGGERED_CLAIM` | `NOT_REACHED` | `NOT_OBSERVED | NOT_EVALUATED` | `KEEP` | any | `NOT_TRIGGERED` | null |
| `CONTRADICTED_CLAIM` | `CONTRADICTED` | `NOT_EVALUATED` | `KEEP` | `VERIFIED` | `ROUTE_REJECTED` | null |
| `CONTRADICTED_CLAIM` | `CONTRADICTED` | `NOT_EVALUATED` | `KEEP` | `DECLARED` | `NEEDS_REVIEW` | `SOURCE_BINDING_UNVERIFIED` |

`BLOCKED_CLAIM`은 precedence 2에서만 처리하므로 표에 넣지 않는다. 그 밖에 표에 없는 combination은
1번 invalid rule이다.

Critique validity는 `KEEP ⇔ issue_codes empty`, `DOWNGRADE | UNKNOWN ⇔ issue_codes non-empty`다.

## `RuntimeVerdictV1`

| Field | Type |
| --- | --- |
| `version` | literal `runtime-verdict-v1` |
| `label` | `CONFIRMED_FINDING | VERIFIED_REACHABILITY | RUNTIME_SUPPORTED | NOT_TRIGGERED | ROUTE_REJECTED | BLOCKED | NEEDS_REVIEW` |
| `reason_code` | `RuntimeVerdictReasonCode` or null |

Label/reason validity:

- `BLOCKED` iff reason은 `RuntimeBlockedReason`.
- `CONFIRMED_FINDING | NOT_TRIGGERED | ROUTE_REJECTED`는 reason이 null.
- `VERIFIED_REACHABILITY`는 null 또는 `CRITIQUE_DOWNGRADE`.
- `RUNTIME_SUPPORTED`는 null 또는 `SOURCE_BINDING_UNVERIFIED`.
- `NEEDS_REVIEW`는 `CRITIQUE_UNKNOWN | CRITIQUE_DOWNGRADE | EVIDENCE_GATE_FAILED |
  INVALID_ASSESSMENT_COMBINATION | SOURCE_BINDING_UNVERIFIED` 중 하나.

## 저장

P0는 DB table을 만들지 않는다. 후속 writeback은 같은 Working Security Graph에
`runtime_attempts`, `runtime_events`, `runtime_verdicts`를 추가하고 frozen Stage I candidate row를
수정하지 않는다. graph row는 `EvidenceGraphModel`과 canonical set/sequence 규칙을 사용한다.

## 완료 기준

- precedence와 표의 각 행, invalid combination을 unit test가 고정한다.
- Critique는 label을 상향하지 못한다.
- P6/P7 composition은 같은 process에서 `RuntimeAgentLoopV1.run()` 반환값만 P5에 전달하고, P5 signature는
  별도 event/ref 입력을 받지 않으며 candidate/attempt/case scope를 다시 검사한다.
- 별도 graph, per-event hash와 receipt graph가 없다.

## Amendment — 2026-10-10: P4 loop outcome binding

P5 Evidence Gate는 P4 `RuntimeLoopOutcomeV1`의 existing `graph_run_id`, candidate/bundle/snapshot/image identity,
source-binding status, ordered attempts, terminal Evaluation source와 Critique를 입력으로 받는다. Event ref는
P4에서 supplied host event에 resolve된 상태여야 하며 P5가 candidate/bundle/snapshot/image/attempt binding과
evidence floor를 다시 검증한다.

P4 lease release가 실패해도 terminal Evaluation/Critique나 boundary failure를 폐기하지 않고 별도
`cleanup_blocked_reason=CLEANUP_FAILED`로 보존한다. P5는 primary `HOST_BLOCKED`가 있으면 그 reason을 유지하고,
`BOUNDARY_FAILURE`와 cleanup failure가 함께 있으면 boundary failure를 우선하며 cleanup은 diagnostic으로만
보존한다. 그 밖의 terminal claim + cleanup-only outcome에서는 `assessment=BLOCKED_CLAIM`, `reachability=NOT_EVALUATED`,
`impact=NOT_EVALUATED`, `failure_class=ENVIRONMENT`, `blocked_reason=CLEANUP_FAILED`,
`host_blocked_reason=CLEANUP_FAILED`인 decision input을 P5가 합성한다. terminal Evaluation에 host block을
덧붙이지 않는다. P4 boundary failure는 final verdict가 아니며 P5가
`NEEDS_REVIEW / INVALID_ASSESSMENT_COMBINATION`으로 정규화한다.

## Amendment — 2026-10-11: P5 deterministic evidence semantics

P5는 public `RuntimeLoopOutcomeV1`만으로 event producer를 인증한다고 주장하지 않는다. 같은 process의
P6/P7 composition이 `RuntimeAgentLoopV1.run()` 반환값만 P5에 전달하는 것을 신뢰 경계로 삼고, P5 finalizer는
별도 event/ref 입력을 받지 않는다. Candidate와 outcome은 strict snapshot하고 image intake에서는 released
lease를 검사하거나 복제하지 않고 exact `SourceBindingV1`만 snapshot한다.

Candidate↔outcome 또는 source-binding↔outcome identity mismatch는 terminal kind와 cleanup보다 먼저
`NEEDS_REVIEW / INVALID_ASSESSMENT_COMBINATION`으로 닫는다. Source-binding↔candidate mismatch가 P4의
`HOST_BLOCKED/SOURCE_BINDING_MISMATCH`와 결합되면 exact blocked result를 유지하고, 다른 terminal 조합이면
invalid로 닫는다. Matching `UnverifiedImageIntakeV1`과 `HOST_BLOCKED/SOURCE_BINDING_MISMATCH`도 exact blocked
result를 유지한다. `UnverifiedImageIntakeV1`과 그 외 outcome 조합은 identity가 맞더라도 HARNESS invalid row다.
Verified intake에 defensive input으로 `DECLARED` binding이 오면 invalid로 바꾸지 않고 existing source-binding
cap을 적용한다.
Host-blocked reason의 failure class는 closed mapping으로 결정하고, primary host block은 cleanup failure보다,
boundary failure는 cleanup failure보다 우선한다.

Terminal refs는 모두 P4 attempt execution에서 resolve되어야 한다. Missing 또는 enclosing
candidate/attempt/case가 다른 ref는 `INVALID`, 둘 이상의 attempt에 걸친 resolved refs는 `INSUFFICIENT`다.
Evidence floor는 모든 cited ref가 공유하는 한 attempt에서만 판단한다. BASELINE negative는 `ABSENT`인 ORACLE
event가 아니라 full BASELINE event set에 ORACLE event가 없는 상태다.

`NOT_TRIGGERED_CLAIM`은 floor action이 candidate sink를 probe하고, successful BASELINE/PROOF 및 cited
entrypoint→source가 있어야 한다. Floor PROOF에 candidate-sink `SINK_CALL`이 하나라도 있으면 canary/root 상태와
무관하게 insufficient다. 모든 retained PROOF event를 attempt/status와 무관하게 스캔하며 candidate sink의
entry-rooted/PRESENT `SINK_CALL` 또는 각 attempt action의 oracle과 일치하는 entry-rooted/PRESENT `ORACLE`은
counter-evidence다. `CONTRADICTED_CLAIM`도 모든 retained PROOF를 스캔하며 expected next dispatch, candidate
sink call 또는 expected next node를 포함한 이후 route node의 entry-rooted/PRESENT
`PROBE_HIT | DISPATCH | SINK_CALL`은 forward-progress counter-evidence다.

Current `Stage2CandidateViewV1`은 runtime gap ID에서 route hop으로 가는 mapping을 보존하지 않는다. P5 v1은
gap event를 추론하거나 REACHED의 필수 조건으로 만들지 않는다. SUCCEEDED case event가 P3의 Adapter overlay와
dispatch-target allowlist를 이미 통과했다는 composition invariant를 사용하고, P5는 candidate route와 retained
action만으로 판정 가능한 node/ref 조건만 다시 검사한다. 이 gap-to-hop 미결속은 P6 writeback 전까지
documented residual risk이며 P5에서 새 field나 graph를 추가해 우회하지 않는다.

P5 public finalizer는
`finalize_runtime_outcome_v1(Stage2CandidateViewV1, VerifiedImageIntakeV1 | UnverifiedImageIntakeV1,
RuntimeLoopOutcomeV1) -> RuntimeEvidenceGateResultV1`이다. Wrong exact class, malformed wire와 duplicate route는
`RuntimeEvidenceGateInputError`다. Candidate/outcome은 strict snapshot하고 intake에서는 exact
`SourceBindingV1`만 snapshot하며 released lease는 읽지 않는다.

`RuntimeEvidenceGateResultV1`은 version, graph-run/candidate/bundle/snapshot/image identity,
`source_binding_status`, max-64 sorted-unique `accepted_event_refs`, exact `decision_input`과 exact `verdict`만
보존한다. Validator는 `SUFFICIENT ⇔ non-empty refs`, non-empty refs의 single attempt,
`decision_input.source_binding == source_binding_status`, `SUFFICIENT`와 non-blocked assessment,
`verdict == decide_runtime_verdict(decision_input)`을 강제한다.

Host-synthesized row는 `assessment=BLOCKED_CLAIM`, expectation/reachability/impact `NOT_EVALUATED`,
`critique=KEEP`, issues empty, `evidence_gate=INVALID`, snapshotted source status를 공통으로 쓴다. Identity mismatch와
boundary failure는 `failure_class=HARNESS`, blocked fields null로 invalid-combination verdict를 만든다. Matching
HOST_BLOCKED는 두 blocked field에 host reason을 넣고 다음 closed map을 쓴다.

- `POLICY`: `POLICY_DENIED | APPROVAL_REQUIRED | APPROVAL_EXPIRED | VALIDATION_REJECTED |
  UNSUPPORTED_ADAPTER | IMAGE_REJECTED | SOURCE_BINDING_MISMATCH`
- `BUDGET`: `BUDGET_EXHAUSTED | NO_PROGRESS`
- `ENVIRONMENT`: `ENVIRONMENT | IMAGE_STORAGE_LIMIT | TIMEOUT | RESOURCE_LIMIT | CLEANUP_FAILED`

Terminal-claim cleanup-only는 `ENVIRONMENT/CLEANUP_FAILED` blocked row다. Primary host block은 cleanup보다,
boundary failure는 cleanup보다 우선한다. Normal terminal Evaluation projection은
`host_blocked_reason=null`로 고정한다.

## Amendment — 2026-10-11: P6 Working Graph writeback boundary

P6는 같은 process에서 P4 outcome과 P5 result를 함께 받아 repeated identity, derived verdict와 accepted event
ref를 다시 검사한 뒤 frozen candidate 아래에 runtime attempt/event/verdict를 atomic append한다. 상세 schema와
transaction, parent prerequisite는 Working Graph Writeback이 소유한다.

Owner-private Working Security Graph schema v4와 candidate store는 이미 구현되어 있지만 Stage II product query
adapter와 identity bridge는 없다. P6는 candidate/image/P4에서 P5를 exact 재계산하고 별도 WSG binding으로
base import, snapshot/revision, WSG bundle digest, evidence path/line과 frozen candidate source/sink
endpoint의 node-scoped gap을 결속한다. 따라서 위 gap-to-hop residual은 P5 계산식 자체를 바꾸지 않고 P6
durable write boundary에서 endpoint runtime event까지 결속해 닫힌다. P6B는 같은 repository가 schema v5 migration과
runtime append를 소유하며 graph version/topology는 변경하지 않는다. Runtime row와 receipt에는 새 content hash를
추가하지 않는다.

## Amendment — 2026-10-20: Agent semantic verdict plus Host integrity attestation

### Purpose, scope, and current-to-target gap

The final Stage II contract shall combine typed Evaluation and Runtime Critique meaning with a separate Host integrity
attestation. Included are event/ref existence, provenance/non-forgery, exact execution binding, semantic decisions, bounded
retest outcome and final `CONFIRMED | REFUTED | INCONCLUSIVE`. Excluded are Host interpretation of reachability, impact,
exploitability, guard sufficiency or oracle meaning; raw host shell; credentials; unrestricted network; and any weakening
of sandbox, approval, budget, hash, receipt, replay, cleanup or deterministic-storage protections.

The historical `RuntimeEvidenceGateResultV1`, evidence floor and `RuntimeVerdictV1` table remain replayable. In the target,
event patterns are typed observation inputs for Agents, not Host semantic floors. Host verifies that cited evidence exists,
belongs to the exact execution/candidate, has valid provenance and was not forged or altered; it does not decide what those
events prove.

### Versioned contracts and final combination

`RuntimeSemanticAssessmentV1` is Evaluation-owned and contains
`CONFIRM | REFUTE | REQUEST_RETEST | INCONCLUSIVE`, cited observation refs, expected supporting/refuting-signal outcomes,
causal rationale and alternative explanations. `RuntimeCritiqueDecisionV2` contains
`KEEP | REJECT | REQUEST_RETEST | INCONCLUSIVE`, cited refs and issue codes. `KEEP` confirms the Evaluation interpretation,
including a `REFUTE`; `REJECT` rejects that interpretation and therefore cannot itself confirm or refute the candidate.

`ExecutionEvidenceIntegrityAttestationV1` binds candidate/survivor, snapshot/image/source, exact approved Adapter action or
code digest, Validation/approval/one-use handle, attempts/cases/authenticated observations and execution receipts,
sandbox profile, budget, cleanup and replay before semantic review. Its status is
`VALID | INVALID_REFERENCE | SNAPSHOT_MISMATCH | OUT_OF_SCOPE | BUDGET_EXCEEDED | BINDING_INVALID | PROVENANCE_INVALID |
NONFORGERY_FAILED | CLEANUP_FAILED`; it has no semantic or persistence field. `RuntimeStorageReceiptV1` owns later storage.

After Evaluation and Runtime Critique, Host creates immutable `AssessmentEvidenceBoundaryResultV1` over the
execution-attestation, assessment and Critique hashes. Its status is `VALID | EMPTY_REFS | UNEXECUTED_ATTEMPT |
INVALID_REFERENCE | RAW_OUTPUT_REFERENCE | HISTORICAL_REFERENCE`; it checks both Agent outputs' citation membership and
parent binding and cannot mutate the pre-semantic attestation or judge evidence strength. Invalid execution attestation
prevents semantic review, leaving this phase `NOT_APPLICABLE`. The Stage II README owns the closed status, terminal and
precedence map.

`RuntimeFinalVerdictV2` is exactly:

- `CONFIRMED` when Evaluation is `CONFIRM`, Runtime Critique is `KEEP`, execution-evidence attestation and assessment-evidence
  boundary are both `VALID`, and every cited supporting observation ref exists;
- `REFUTED` when Evaluation is `REFUTE`, Runtime Critique is `KEEP`, execution-evidence attestation and assessment-evidence
  boundary are both `VALID`, and every cited refuting observation ref exists;
- `INCONCLUSIVE` otherwise, including rejected/uncertain interpretation, exhausted retest, missing/invalid integrity, or
  operational blockage.

The combination function may validate enum/state consistency and store the result deterministically. It may not derive or
overwrite `REACHED`, `NOT_REACHED`, `IMPACT`, `EXPLOITABLE`, guard effectiveness, or claim-class oracle semantics.

For a `VALID` assessment boundary, every accepted Evaluation/Critique citation must be an exact member of the immutable
execution attestation and share its attempt. A retest request must likewise bind that attestation and cite only its accepted
current observations before any retest preparation or execution. These are identity/existence checks; the Host does not
interpret whether an observation supports or refutes the vulnerability claim.

Retest delta authorization compares the proposed program with the Planner/program hashes retained by the original
attestation; a caller cannot rewrite the purported prior plan. After authorization, the new attestation rejoins the exact
authorized Planner/program, image, sandbox profile, admitted execution binding and authoritative budget in addition to the
attempt, Validation and approval hashes. These joins validate authority provenance only and do not alter Agent semantics.

### Data flow, safety, errors, compatibility, and activation

Sandbox execution → cleanup → immutable execution/evidence integrity attestation → full-context Evaluation → Runtime
Critique → assessment evidence boundary → optional bounded retest → pure final combination → Graph append → storage receipt.
`REQUEST_RETEST` can authorize another attempt only after its boundary is `VALID` and never reaches final combination until
the bounded loop settles; every retest produces a new pre-semantic attestation and post-Critique boundary.
Execution/provider/policy/budget/environment/cleanup failure is recorded as `OPERATIONAL_BLOCKED` alongside semantic
`INCONCLUSIVE`, never as `REFUTED`.

Historical V1 contracts, reason codes, labels, graph rows, hashes and replay fixtures remain unchanged; V2 is an explicit
sibling and rollback ignores it. No V1 `CONFIRMED_FINDING`, `VERIFIED_REACHABILITY`, `NOT_TRIGGERED` or `ROUTE_REJECTED`
is auto-converted into V2 semantic decisions.

Tests must exhaust the Evaluation×Critique×attestation matrix, cited-ref existence/non-forgery, retest settlement,
operational-vs-semantic separation, Host non-semantic sentinels, deterministic combination, Graph round-trip, historical
goldens and cross-version rejection. Activation requires implemented V2 storage/migration, sandbox qualification, shadow
comparison, explicit approval and all existing quality/cost/security gates.

### Normative evidence, attestation, and verdict closure

`VALID` execution integrity requires the exact bound execution to be successful and `executed=true`. A blocked or otherwise
non-success result cannot enter semantic review under `VALID`; standalone boundary validation treats `executed=false` as
`UNEXECUTED_ATTEMPT` before citation-cardinality faults.

`CONFIRM` and `REFUTE` each require a non-empty canonical tuple of `AuthenticatedObservationRefV1` values. Every ref must
resolve to an `AuthenticatedObservationV1` emitted by the Host-owned isolated collector for an actually executed bound
attempt and exact candidate/snapshot/action or program. Empty refs, raw stdout/stderr refs, historical-memory refs,
unexecuted cases, foreign attempts and provenance-invalid observations are structurally invalid as
an invalid `AssessmentEvidenceBoundaryResultV1`; terminal `ASSESSMENT_EVIDENCE_INVALID` settles the run as
`INCONCLUSIVE/OPERATIONAL_BLOCKED`. This rule does not permit Host plausibility, quantity, quality, strength or usefulness
thresholds. Matrix tests cross Evaluation disposition, Critique disposition, executed-attempt presence,
authenticated-ref cardinality, execution-attestation status and assessment-boundary status.

The README's closed phase map is authoritative. Collector capture/binding faults settle in the pre-semantic execution
attestation; Evaluation citation faults settle in the later assessment boundary without rewriting that attestation.
Unknown/malformed values fail at the reached boundary, and explicit `NOT_APPLICABLE` closes all later phases. These mappings
settle only operational result and semantic-claim availability; they never synthesize `REFUTE` or alter Agent interpretation.

Collector events are the only authenticated evidence channel. `TargetRawOutputV1` and `HarnessRawOutputV1` preserve origin
and may be cited only after the collector creates a distinct authenticated observation with attempt/case/sequence,
Host-only nonce, capture digest and source binding. Printed fake-event JSON remains raw output. Sandbox writes to the
collector/store, nonce or origin forgery, sequence reuse and post-capture mutation are `PROVENANCE_INVALID`; artifact hashes
and execution receipts do not substitute for this boundary.

The pre-semantic `ExecutionEvidenceIntegrityAttestationV1` is frozen after cleanup, before Evaluation/Critique, and binds hashes of the
survivor, approved plan/program, Validation, fresh human approval, attempt and collector manifests, authenticated
observations, sandbox, budget and cleanup result. Final combination consumes this attestation. Post-persistence
`RuntimeStorageReceiptV1` instead binds the execution-attestation, Evaluation, Critique and final-verdict parent hashes,
transaction identity and exact readback digest; it is never a parent of its own inputs.

Cleanup failure produces `CLEANUP_FAILED` and no valid execution attestation for `CONFIRMED`/`REFUTED`. Failure before
commit produces `STORAGE_PRECOMMIT_FAILED` and no storage receipt. An ambiguous commit performs request-key readback:
exact content yields the stored receipt, absence permits an idempotent retry, and partial/different content yields
`STORAGE_COMMIT_AMBIGUOUS` or `STORAGE_READBACK_MISMATCH`; none changes semantic meaning.
