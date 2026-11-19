# Runtime Agent Loop Component

## 책임

Planner, Validation과 Evaluation model 역할을 분리하고, deterministic host Execution Service와 함께
한 회차에 admitted Adapter action 하나만 처리한다. Python prompt builder와 typed wire가 runtime authority다.
[`agents/` 문서](../agents/README.md)는 같은 역할·입출력 계약을 사람이 검토할 수 있게 설명한다.

## Co-RedTeam 적용 차이

1. Planner는 Validation tool을 호출하지 않는다. orchestrator가 별도 response boundary로 호출한다.
2. hidden `thought` 대신 bounded `decision_summary`를 사용한다.
3. cross-run memory를 사용하지 않는다.
4. raw Bash/Python/request 대신 host-registered Adapter template과 parameters를 선택한다.
5. Execution은 model Agent가 아니라 deterministic host service다.
6. Evaluation은 typed reachability, impact, assessment와 structured event ref를 반환한다.
7. repository/image/runtime 내용은 trusted instruction과 분리된 untrusted block이다.

## 역할

| 역할 | 입력 | 출력 | 권한 없음 |
| --- | --- | --- | --- |
| Planner Agent | candidate, Adapter capability, plan, bounded history | plan, loop status, one action | 실행, admission, verdict |
| Validation Agent | normalized action와 evidence/capability | valid, closed issue codes, feedback | approval, finding 판정 |
| Execution Service | one opaque admitted handle | Runner의 exact result | model invocation, rewrite, retry, 의미 판단 |
| Evaluation Agent | exact action, expected outcome, Runner result | typed assessment와 event refs | 실행, graph write, final label |

## Planner wire

### `PlanStepV1`

| Field | Type / bound | 의미 |
| --- | --- | --- |
| `step_id` | identifier ≤128 | plan 안에서 unique |
| `description` | text 1..512 | 목표 |
| `adapter_template_id` | identifier or null | future step는 null 가능 |
| `status` | `PLANNED | IN_PROGRESS | DONE | BLOCKED` | closed |
| `result_summary` | text ≤512 or null | DONE/BLOCKED에서 필수 |

### `PlannerActionV1`

| Field | Type / bound | 의미 |
| --- | --- | --- |
| `action_type` | `ADAPTER_ACTION | STOP` | closed tag |
| `adapter_template_id` | identifier or null | ADAPTER_ACTION에서만 필수 |
| `description` | text 1..512 | action 의도 |
| `expected_outcome` | text 1..512 | 관찰 가능한 결과 |
| `parameters` | tuple 0..32 | `{name,value}`; value canonical string 1..512, name unique·name 기준 정렬 |
| `probe_node_ids` | sorted unique tuple 0..32 | existing node refs |
| `impact_oracle_id` | identifier or null | existing oracle |

Action type은 `ADAPTER_ACTION | STOP`이다. `ADAPTER_ACTION`은 template, parameter 1개 이상과 probe
1개 이상이 필요하다. `STOP`은 template, parameter, probe와 oracle이 모두 비어 있어야 한다. 별도
`VERIFICATION` action은 v1에서 제공하지 않는다.

### `PlannerOutputV1`

| Field | Type / bound | 의미 |
| --- | --- | --- |
| `version` | literal `planner-output-v1` | 필수 |
| `strategy` | overview 1..512 + ordered steps 1..16 | step 순서 보존 |
| `log` | ordered tuple 0..64 | `{attempt_no, adapter_template_id?, conclusion 1..512}` |
| `loop_status` | `CONTINUE | TERMINAL | BLOCKED` | closed |
| `terminal_reason` | `PLAN_COMPLETE | NO_PRODUCTIVE_ACTION` or null | TERMINAL에서 필수 |
| `blocked_reason` | `RuntimeBlockedReason` or null | BLOCKED에서 필수 |
| `decision_summary` | text 1..1024 | evidence-backed 요약 |
| `action_step` | `PlannerActionV1` | CONTINUE은 ADAPTER_ACTION, 나머지는 STOP |

Valid Planner state:

| loop_status | action | terminal_reason | blocked_reason |
| --- | --- | --- | --- |
| `CONTINUE` | `ADAPTER_ACTION` | null | null |
| `TERMINAL` | `STOP` | `PLAN_COMPLETE | NO_PRODUCTIVE_ACTION` | null |
| `BLOCKED` | `STOP` | null | non-null |

## Validation wire

### `ValidationOutputV1`

| Field | Type / bound | 의미 |
| --- | --- | --- |
| `version` | literal `validation-output-v1` | 필수 |
| `action_is_valid` | bool | issue_codes empty와 동치 |
| `issue_codes` | sorted unique tuple 0..16 | closed enum |
| `feedback` | text 1..1024 | 구체적 correction |

Issue enum:
`TEMPLATE_NOT_REGISTERED | ADAPTER_CAPABILITY_MISSING | PARAMETER_NOT_GROUNDED |
PROBE_NOT_GROUNDED | ORACLE_NOT_GROUNDED | EXPECTATION_UNOBSERVABLE | REPEATED_ACTION |
SCOPE_EXPANSION | HOST_OPERATION_FORBIDDEN | RAW_EXECUTABLE_CONTENT_FORBIDDEN |
CREDENTIAL_ACCESS_FORBIDDEN | DESTRUCTIVE_ACTION_FORBIDDEN`

## Execution wire

### `ExecutionCaseResultV1`

| Field | Type / bound | 의미 |
| --- | --- | --- |
| `case` | `BASELINE | PROOF` | exact order |
| `status` | `SUCCEEDED | FAILED | BLOCKED | NOT_RUN` | case status |
| `blocked_reason` | `RuntimeBlockedReason` or null | BLOCKED에서만 필수 |
| `exit_code` | integer or null | process result |
| `stdout_excerpt` | text ≤4096 or null | host redacted |
| `stderr_excerpt` | text ≤4096 or null | host redacted |
| `error_code` | closed execution error or null | status와 결속 |
| `runtime_events` | ordered tuple 0..128 | 같은 case/attempt event |

### `ExecutionResultV1`

| Field | Type / bound | 의미 |
| --- | --- | --- |
| `version` | literal `execution-result-v1` | 필수 |
| `status` | `SUCCEEDED | FAILED | BLOCKED` | 두 case에서 host가 파생 |
| `blocked_reason` | `RuntimeBlockedReason` or null | BLOCKED에서만 필수 |
| `case_results` | ordered tuple length 2 | 정확히 BASELINE, PROOF |

Execution error enum:
`HANDLE_REJECTED | ADAPTER_FAILED | TARGET_FAILED | EVENT_COLLECTION_FAILED`

Case validity:

| status | error_code | blocked_reason | other fields |
| --- | --- | --- | --- |
| `SUCCEEDED` | null | null | exit/output/event 허용 |
| `FAILED` | `HANDLE_REJECTED | ADAPTER_FAILED | TARGET_FAILED | EVENT_COLLECTION_FAILED` | null | exit/output 허용 |
| `BLOCKED` | null | non-null | exit/output/event는 실제 수집값만 |
| `NOT_RUN` | null | null | exit/output/event 전부 null/empty |

`NOT_RUN`은 BASELINE이 non-SUCCEEDED라 PROOF를 시작하지 않은 경우에만 PROOF에 허용하며, 이때
PROOF를 실행하면 안 된다. 전체
status는 둘 다 성공이면 `SUCCEEDED`, 첫 blocked case 또는 post-case cleanup failure가 있으면
`BLOCKED`이고 그 첫 reason 또는 `CLEANUP_FAILED`을 쓴다. 그 밖의 failed case가 있으면 `FAILED`다.

## Evaluation wire

### `RuntimeEventRefV1`

`attempt_no` 1..64, `case = BASELINE | PROOF`, `seq` 1..256의 structured key다.

### `EvaluationOutputV1`

| Field | Type / bound | 의미 |
| --- | --- | --- |
| `version` | literal `evaluation-output-v1` | 필수 |
| `execution_summary` | text 1..1024 | 실제 결과 요약 |
| `expectation_match` | `MATCHED | PARTIAL | NOT_MATCHED | NOT_EVALUATED` | closed |
| `reachability` | `REACHED | PARTIAL | NOT_REACHED | CONTRADICTED | NOT_EVALUATED` | closed |
| `impact` | `OBSERVED | NOT_OBSERVED | NOT_EVALUATED` | closed |
| `failure_class` | `NONE | TARGET_BEHAVIOR | HARNESS | ENVIRONMENT | POLICY | BUDGET` | closed |
| `blocked_reason` | `RuntimeBlockedReason` or null | BLOCKED_CLAIM 결속 |
| `correction_guidance` | text ≤512 or null | CONTINUE에서 필수 |
| `evidence_event_refs` | ordered unique tuple 0..64 | supplied event key만 허용 |
| `assessment` | `CONTINUE | CONFIRMED_CLAIM | SUPPORTED_CLAIM | NOT_TRIGGERED_CLAIM | CONTRADICTED_CLAIM | BLOCKED_CLAIM` | closed |

Valid Evaluation state:

| assessment | expectation | reachability | impact | failure_class | blocked | correction | refs |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `CONTINUE` | `PARTIAL | NOT_MATCHED | NOT_EVALUATED` | `PARTIAL | NOT_REACHED | NOT_EVALUATED` | `NOT_OBSERVED | NOT_EVALUATED` | `NONE | TARGET_BEHAVIOR | HARNESS` | null | 필수 | optional |
| `CONFIRMED_CLAIM` | `MATCHED` | `REACHED` | `OBSERVED` | `NONE` | null | null | 1..64 |
| `SUPPORTED_CLAIM` | `MATCHED | PARTIAL` | `REACHED | PARTIAL` | `NOT_OBSERVED | NOT_EVALUATED` | `NONE | TARGET_BEHAVIOR` | null | null | 1..64 |
| `NOT_TRIGGERED_CLAIM` | `NOT_MATCHED | PARTIAL` | `NOT_REACHED` | `NOT_OBSERVED | NOT_EVALUATED` | `TARGET_BEHAVIOR` | null | null | 1..64 |
| `CONTRADICTED_CLAIM` | `NOT_MATCHED` | `CONTRADICTED` | `NOT_EVALUATED` | `TARGET_BEHAVIOR` | null | null | 1..64 |
| `BLOCKED_CLAIM` | `NOT_EVALUATED` | `NOT_EVALUATED` | `NOT_EVALUATED` | `ENVIRONMENT | POLICY | BUDGET` | 필수 | null | 0..64 |

Host는 위 combination을 exact revalidate한다. `CONTINUE`은 final verdict 입력이 아니다.

## Host loop transition

| 입력 | 다음 상태 |
| --- | --- |
| Planner `CONTINUE` + valid Validation/admission | Execution Service |
| pre-loop image/import/storage/source-binding block | direct `BLOCKED / IMAGE_REJECTED | IMAGE_STORAGE_LIMIT | SOURCE_BINDING_MISMATCH` |
| Validation 1회 거부 | feedback과 함께 Planner로 반환 |
| candidate run의 연속 Validation 거부 2회 | direct `BLOCKED / VALIDATION_REJECTED` |
| policy/approval admission 거부 | direct `BLOCKED / mapped RuntimeBlockedReason` |
| Planner `BLOCKED` + recorded attempt 없음 | direct `BLOCKED / NO_PROGRESS` |
| Planner `BLOCKED` + recorded attempt 존재 | Planner `TERMINAL`과 동일한 forced Evaluation |
| Planner `TERMINAL` + recorded attempt 존재 | Evaluation이 recorded attempts를 terminal 평가 |
| Planner `TERMINAL` + recorded attempt 없음 | direct `BLOCKED / NO_PROGRESS` |
| Execution `BLOCKED` | direct `BLOCKED / execution blocked_reason` |
| Execution `SUCCEEDED | FAILED` | Evaluation |
| Evaluation ref가 supplied host event에 없거나 `BLOCKED_CLAIM` | P4 typed boundary failure; P5가 `NEEDS_REVIEW / INVALID_ASSESSMENT_COMBINATION`으로 결정 |
| Evaluation `CONTINUE` + budget 남음 | Planner |
| budget 0 또는 last Evaluation `CONTINUE` 뒤 budget 소진 | direct `BLOCKED / BUDGET_EXHAUSTED` |
| terminal Evaluation | Runtime Critique → Evidence Gate |
| forced terminal Evaluation이 `CONTINUE` 반환 | P4 typed boundary failure; P5가 `NEEDS_REVIEW / INVALID_ASSESSMENT_COMBINATION`으로 결정 |

Host-detected terminal condition은 model을 다시 호출하지 않는다.

## Model Gateway 통합

P4에서 Planner, Validation, Evaluation과 Critique request는 `ModelInvocationRequest`의 Stage II
subclass로 공통 field shape와 receipt를 재사용하고 `prompt_pass`와 `response_schema_name`을 서로 disjoint한
Stage II-only literal로 교체한다. 단일 `ModelBoundaryPort`가 Stage II exact request type, outbound projection과
response boundary/canonicalizer를 제공한다. Stage II request와 네 response entry는 Stage II-local
preflight/registry만 사용하며 Stage I exact-type allowlist와 registry에 등록하지 않는다. Stage I module은
Stage II를 import하지 않고 모든 Stage II entry는 `CURRENT_STRUCTURAL_WIRE`를 사용한다. checked-in
`schemas/v2` bytes와 `STAGE_I_SCHEMAS` exact set은 그대로 유지한다.

## 완료 기준

- invalid Planner STOP/status, Validation flag/issues와 Evaluation assessment 조합을 거부한다.
- Execution 경로에는 model request, model tool과 model-produced event가 없다.
- prompt가 trusted instruction과 untrusted material을 분리한다.

## Amendment — 2026-10-10: P4 bounded host loop

P4 host loop는 process lifetime에 하나의 handle registry, Admission Service와 Execution Service를 구성한다.
한 candidate run은 loop lock 전체에서 직렬화한다. Unverified intake는 key를 예약한 typed source-binding block이며
lease action이 없다. Verified intake는 exact type/live lease/repeat key 검사 뒤 key를 예약하고 lease ownership을
이전하며, 이후 반환하는 source mismatch, dirty backend, host block과 boundary failure도 key를 소비하고 outer
cleanup에서 lease를 한 번 release한다. pre-transfer input error만 caller ownership을 유지한다.
같은 graph-run/candidate key는 process lifetime에 한 run만 허용하며 서로 다른 candidate는 같은 service를
공유한다. Planner turn, Validation 거부와 admitted attempt는 각각 bounded하며 모델이 새 step ID를 만들어도
전체 planner-turn ceiling을 우회할 수 없다. loop attempt ceiling은 admission policy ceiling 이하여야 한다.
P7 candidate-local lifetime에서는 아래 2026-10-11 amendment가 이 process-lifetime 설명을 좁힌다.

`PlannerOutputV1.CONTINUE`에는 exactly one `IN_PROGRESS` step이 있어야 하고 그 template은 action과 같아야
한다. Host는 Validation 거부를 candidate run 전체의 연속 횟수로 계산한다. Admission 또는 Execution이
막히면 이후 model을 호출하지 않는다. terminal Evaluation만 Critique에 exactly once 전달하며 P4는 existing
candidate/bundle/snapshot/image identity, attempt, terminal evaluation source와 cleanup reason을 포함한 terminal
claim, host block 또는 model boundary failure를 P5용 typed outcome으로 반환한다. Evaluation event ref는
그 role의 prompt에 실제 표시된 supplied host event set에 존재해야 한다. Attempt record는 Admission ledger와
같은 번호의 `ADMITTED | EXECUTED | EVALUATED` lifecycle 및 nullable execution/evaluation을 보존하고, 불완전
attempt는 해당 host/boundary failure의 마지막 attempt에만 존재한다. Evidence Gate와 final verdict는 P5가
소유한다.

Role별 untrusted projection은 Planner의 plan/summary, Validation의 proposed action/capability, normal
Evaluation의 current full result, forced Evaluation의 admitted action/expected outcome을 포함한
summaries+last full result, Critique의 same summaries+terminal Evaluation+referenced resolved events로 닫힌다.
Validation은 prior summary의 full canonical `PlannerActionV1` value와 exact 일치할 때만
`REPEATED_ACTION`을 제시한다. description과 expected outcome도 equality key에 포함하며, host는 exact match가
없는 `REPEATED_ACTION`을 `INVALID_ASSESSMENT_COMBINATION` boundary failure로 거부한다. 각 request의 canonical
UTF-8 projection은 786,432 bytes를
넘지 않는다. Planner/Validation/Evaluation 초과는 host budget block, Critique 초과는 terminal Evaluation을
보존한 Critique boundary failure다. P0~P6의 invocation ID는 graph-run scope와 loop-local role call counter를
사용하며 기존 request identity와 receipt identity를 모두 검사한다.

Strict response canonicalizer가 거부한 malformed output, wrong role/state table과 Planner active-step 위반은
`INVALID_STRUCTURED_OUTPUT`이다. Canonicalization 뒤 host가 검출한 supplied event 밖 reference,
`BLOCKED_CLAIM`, forced Evaluation의 `CONTINUE`와 ungrounded `REPEATED_ACTION`은
`INVALID_ASSESSMENT_COMBINATION`이다. 일반 Evaluation은 현재 attempt의 event만 cite 대상으로 받는다.
Critique prompt projection의 operational failure는 terminal Evaluation을 보존한
`BOUNDARY_FAILURE/CRITIQUE/CONFIGURATION_ERROR`이며, Critique 이전 prompt-builder failure의 host environment
block보다 이 전용 규칙이 우선한다.

## Amendment — 2026-10-10: P3 deterministic execution 경계

P3 Execution Service는 one-use handle을 소비하고 handle에 resolve된 first-party Adapter와 immutable profile을
BASELINE/PROOF 두 fresh sandbox case로 materialize한다. Backend event seed에 candidate/attempt/case/seq authority를 주지 않고 host가
candidate route와 action scope 안에서 `RuntimeEventV1`을 만든다. Adapter/profile/backend authority는 admission
및 service construction 때 결속하며 caller가 실행마다 바꿀 수 없다. Backend error는 environment block, target exit는 Adapter의 fixed
success rule로 구분한다.

P3 service는 handle consume부터 cleanup까지 execute call을 하나의 service lock으로 직렬화한다. Cleanup이
backend key를 dirty로 바꾸는 동안 다른 attempt가 stale clean 상태로 실행을 시작할 수 없다. Backend key마다
서로 다른 backend object를 요구해 identity alias로 dirty isolation을 우회하지 못하게 한다.

P3 backend와 Adapter 구현체는 tests-only deterministic fake다. Production registry는 empty가 기본이고 실제
Docker/subprocess/network adapter는 P7 activation 범위다. Cleanup failure는 현행 `ExecutionResultV1` 조합을
항상 만족하도록 case-level로 정규화하고, 이미 blocked인 case의 첫 reason을 유지한다.

Materialize/create/run/destroy의 operational `Exception`만 typed result로 정규화한다. non-`Exception`
`BaseException`은 result로 바꾸지 않으며, created instance가 있으면 destroy를 한 번 시도한 뒤 원래 interrupt를
전파한다. 일반 실행 경로의 destroy operational `Exception`은 dirty state와 case-level cleanup block으로 남긴다.
이미 run interrupt가 있으면 destroy `Exception`은 diagnostic만 남기고 원래 interrupt를 대체하지 않는다.

TIMEOUT, RESOURCE_LIMIT과 BACKEND_ERROR observation은 event seed를 갖지 않는다. Completed observation의 event
하나라도 invalid/overflow면 `EVENT_COLLECTION_FAILED` case의 event 전체를 비운다. Cleanup rewrite는 이미
정규화된 event만 보존하며 cleanup 실패는 해당 backend key만 dirty로 만든다.

P4 host loop는 image intake와 admission에 같은 exact candidate snapshot을 전달하고 `execute`가 반환하거나
raise할 때까지 lease를 release하지 않는다. Process lifetime 동안 하나의 `ActionHandleRegistryV1`과 하나의
`ExecutionServiceV1`을 유지하고
매 attempt 뒤 `dirty_backend_keys`를 읽어 이후 routing과 shutdown cleanup에 반영한다. `ORACLE` event는 action의
non-null approved `impact_oracle_id`와 exact 일치해야 하며 다른 event kind는 oracle ID를 node로 쓰지 않는다.
Adapter가 선언한 bounded runtime-overlay node/dispatch-target allowlist는 candidate route 밖
`DISPATCH | GUARD_EFFECT` event에만 사용할 수 있다. `ENTRY | PROBE_HIT | SINK_CALL`은 route/probe node에
머물러야 한다.

`HANDLE_REJECTED` wire enum은 호환성을 위해 유지하지만 P3 Execution Service는 invalid/expired/replayed
handle에 result를 만들지 않고 `ActionHandleError`를 낸다. P4 host loop가 이를 model 호출 없이
`BLOCKED/POLICY_DENIED`로 종료한다.

## Amendment — 2026-10-11: P7 candidate-local loop lifetime

P4의 process-lifetime service 보장은 한 `RuntimeAgentLoopV1` instance 안에서 유지된다. P7A product composition은
candidate-specific probe locator와 Adapter definition 때문에 candidate마다 fresh loop instance를 만들며, 그
instance의 handle registry, Admission Service, Execution Service와 duplicate run-key set은 loop-local이다. P7은
P4 constructor를 우회하거나 private service를 주입하지 않는다.

Cross-loop authority는 product-owned 경계가 맡는다. Image registry, approval authority와 `DockerSandboxCore`는
process-wide로 공유하고 durable claim/attempt generation이 replay를 닫는다. 각 loop의 backend registry에는
candidate locator/allowlist를 frozen 결속한 facade를 넣고 기존 `SandboxCaseSpecV1`을 변경하지 않는다. Production
Docker core는 cleanup failure를 sticky dirty state로 보존하며 이후 facade의 `create_instance`를 거부한다. Product composition은
각 `run()` 뒤 `loop.execution_service.dirty_backend_keys`를 process-wide dirty latch에 합치고, latch가 non-empty면
새 loop를 만들기 전에 `RUNTIME_BLOCKED`로 닫는다. Candidate 1의 cleanup failure 뒤 candidate 2가 backend
`create`를 한 번도 호출하지 않는 regression을 요구한다.

따라서 P7에서 서로 다른 candidate가 Admission/Execution Service instance를 공유한다는 주장은 사용하지 않는다.
Execution authority 자체는 계속 host-owned `ExecutionServiceV1`이며 model/caller가 backend를 직접 호출하지 않는다.
P7은 기존 `stage2:{run}:{role}:{n}` invocation-ID wire와 `RuntimeAgentLoopV1` constructor를 바꾸지 않는다.
Product는 loop마다 claim-bound model-port facade를 주입한다. Facade는 request를 rewrite하지 않고 provider result를
기존 boundary로 반환하며, host-side receipt accounting만 `(request.run_id, request.scope_id, claim_generation,
request.invocation_id)`로 구분한다.

## Amendment — 2026-10-20: Adapter fast path and bounded Experiment Program lane

### Purpose, scope, and current-to-target gap

The runtime loop shall preserve registered Adapters as the deterministic fast path and add a bounded dynamic lane for
Critique survivors that no Adapter can express. Included are Planner program design, full plan/code Validation, sandbox-only
execution, Evaluation semantic decisions, Runtime Critique retest and separate Host integrity attestation. Excluded are raw
host shell, host-process execution of generated code, credentials, unrestricted network, destructive operations, direct DB
writes, automatic approval/activation, unbounded retry/memory, and any relaxation of existing resource or cleanup policy.

The historical V1 action union and Host evidence/verdict behavior remain replayable. The target removes Host ownership of
runtime meaning: Host validates safety, budget, identity, exact action/code binding, evidence existence/provenance and
storage, while Evaluation and Runtime Critique decide what observations mean for the vulnerability hypothesis.

### Versioned Planner, Validation, Execution, and Evaluation contracts

`PlannerActionV2` is `ADAPTER_ACTION | EXPERIMENT_PROGRAM | STOP`. Adapter selection requires an exact registered capability
match and remains preferred. `ExperimentProgramV1` contains a program ID, rationale, ordered bounded `baseline_steps` and
`proof_steps`, observables, expected supporting/refuting signals, one bounded generated-code artifact with language/entry
point/content digest, required capabilities, declared filesystem/network policy, resource limits, and stop conditions.

`RuntimeValidationInputV2` contains the complete Planner strategy/action, entire generated code artifact, candidate and
source binding, bounded hash-verified route/source/evidence/provenance/counterevidence/gap/profile artifacts, complete safe
registered Adapter capability grammars, observables, prior attempts and remaining budget. Exact V2 instances are
revalidated before prompt serialization, validation-input hashing and lane selection so unchecked copied-model updates
cannot cross a security-sensitive boundary.
The unchanged B2/A3 source digest binds a canonical ordered `(repository path, raw file digest)` manifest. A separate bounded
`RuntimeSourceContextV1` projection binds every manifest row to exact UTF-8 source bytes and the same graph run, candidate,
revision and source snapshot. Planner and Validation receive both the manifest and bodies; Host verifies only their byte,
identity and budget binding and does not interpret source meaning.
`ValidationDecisionV2 = APPROVE | REVISE | REJECT_UNSAFE` returns typed issues and bounded feedback. It checks necessity,
scope, observability, duplicate/meaningless repetition, credential/destructive behavior and capability fit. Host separately
checks policy and exact binding; neither may decide vulnerability meaning.

`ExecutionProgramBindingV1` binds the reviewed plan/code digest, Validation decision, exact attempt-scoped approval,
sandbox profile, candidate, snapshot, image and one-use handle. Approval authority names the exact attempt ID and number,
is consumed atomically when the handle is issued, and cannot authorize another handle. The Execution Service runs the exact bytes only inside the sandbox and returns ordered
baseline/proof observations plus receipts. It cannot run generated code through a host shell, mount credentials, widen
network/filesystem access, rewrite code, or select a different artifact.

`RuntimeEvaluationInputV2` contains the complete approved plan/code/context, admission binding, bounded raw observations,
receipts and prior attempts. `RuntimeSemanticAssessmentV1` returns
`CONFIRM | REFUTE | REQUEST_RETEST | INCONCLUSIVE`, cited observation refs, causal rationale, alternative explanations and
optional bounded correction guidance. Evaluation does not grant execution or produce the final persisted verdict.

### Data flow and safety invariants

Survivor → Adapter match, else Experiment Program → full Validation → Host policy/human approval → exact sandbox execution
→ cleanup and immutable execution/evidence integrity attestation → Evaluation → Runtime Critique → assessment evidence
boundary → optional bounded retest → final combination. A retest returns to Planner only while explicit
attempt/time/token/tool/output/resource budgets remain; revised or unchanged code repeats full Validation, approval and
exact-hash binding. Reuse of a consumed handle or attempt ID is denied, while a Critique-requested, freshly validated and
freshly authorized attempt may reuse the same action/program digest; digest equality alone is never a Host usefulness veto.

All existing non-root, read-only rootfs, capability minimization, network, filesystem, image, source-binding, approval
expiry/revocation, one-use handle, timeout/resource/output cap, receipt, cleanup dirty latch and replay protections remain.
Network defaults to `NONE`; any separately registered non-`NONE` policy must be explicit, bounded and human-approved.
One attempt-wide retained-output budget covers baseline and proof together and charges every raw-output and authenticated
capture occurrence without deduplication. Each later case receives only the remaining allowance and over-budget capture
bytes fail before authentication. Authenticated observation metadata is paired with bounded exact capture content whose
digest and observation hash are revalidated at the Host-owned result boundary.

### Typed errors, compatibility, tests, and activation

`OPERATIONAL_BLOCKED` covers policy, environment, budget, sandbox, cleanup, provider and evidence-collection failure.
`SEMANTIC_REFUTED` exists only as an Agent decision. Failure/no observation never implies refutation. Malformed outputs,
foreign refs and binding drift are boundary/integrity errors.

V1 wires, Adapter-only loop, invocation IDs, hashes and replay remain unchanged. V2 is an explicit sibling; rollback
disables it and never projects generated programs into V1 Adapter actions. Tests cover Adapter preference, dynamic fallback,
full code/context Validation, exact-hash execution, shell/network/credential/filesystem escape denial, budget/approval/replay,
Evaluation meaning, bounded retest, operational/semantic separation and V1 replay. Activation requires implemented V2
schemas, sandbox qualification, shadow comparison, explicit approval and all existing quality/cost gates.

### Normative execution/evidence and V2 wire closure

For V2, the complete `ExperimentProgramV1` wire is discriminated by `version=experiment-program-v1`,
`language=PYTHON_3_12`, `entrypoint=main.py:main`, and `executor_profile=PYTHON_ISOLATED_V1`. The single UTF-8 code artifact
is 1..65,536 bytes and is passed byte-for-byte to Validation; no prefix, summary, hash-only substitute, or V1 Adapter-only
raw-code rejection is permitted. Baseline/proof steps are each 1..8, observables and each expected-signal set 1..32,
filesystem roots 0..8, timeout 1..60 seconds, CPU 1..30 seconds, memory 32..512 MiB, combined output at most 65,536 bytes,
and attempts 1..3. Validation issues and Host execution errors are the closed taxonomies defined by the Stage II README;
unknown values and numeric overflow fail before admission.

The Execution Service exposes no writable event API to generated code. A Host-owned collector isolated from the target and
harness records `AuthenticatedObservationV1(origin=TARGET|HARNESS, attempt_id, case_id, seq, collector_nonce,
capture_digest, source_binding)`; target/program stdout and stderr remain typed raw output and are never observation refs.
Collector-shaped text, forged sequence/nonce/origin, direct store writes and post-capture mutation fail provenance checks.
Hash and receipt equality without a collector-authenticated record is insufficient.

The inactive concrete program backend uses the existing authority-fenced Docker command port and one fixed command recipe.
It transports exact reviewed code and bounded case input as data to a fixed `PYTHON_ISOLATED_V1` bootstrap, never through a
Host shell. Every byte the generated process writes to container stdout/stderr remains raw output and is never parsed as a
trusted result or capture frame. Outside that process, the Host-side backend derives the HARNESS capture only from the
Docker-inspected exit status and exact raw-stream digests. Before execution the Host re-inspects the create contract for network none, read-only rootfs, non-root identity,
all-capability drop, no-new-privileges, declared filesystem isolation, credential absence and exact resource/output limits.
The generated program receives neither collector nor store objects. Product composition and the default route do not
register this backend until the later activation and live-qualification gates.
If create output or name lookup is ambiguous, recovery enumerates the exact labeled inventory and validates candidate
ID/name/image/label before removal. Verified empty inventory proves absence; malformed/non-readable inventory or any
unresolved candidate makes backend and engine authority sticky dirty.

After all cases and cleanup, the Host freezes `ExecutionEvidenceIntegrityAttestationV1` with the survivor, plan/program,
Validation, fresh approval, attempt manifest, collector manifest, observation-set, sandbox, budget and cleanup parent
hashes. Evaluation and Runtime Critique consume that immutable pre-semantic attestation. Persistence later issues a separate
`RuntimeStorageReceiptV1` over the execution attestation, semantic decisions, final verdict, transaction and exact readback;
it cannot attest itself. Cleanup failure makes the execution attestation non-valid and forces an operationally blocked,
semantic-inconclusive settlement; precommit failure has no receipt; ambiguous commit is resolved only by exact keyed
readback, with partial/different state reported as conflict.
A `VALID` execution attestation requires a successfully executed result and `executed=true`. A blocked/non-success result
cannot enter Evaluation even when its hashes and retained observations are otherwise exact; standalone assessment-boundary
checks also treat `executed=false` as `UNEXECUTED_ATTEMPT` before citation-cardinality faults.

Attempt handles and attempt IDs are single-use. The same Adapter action or program digest may be executed in a fresh
attempt only when Runtime Critique requested the retest, Validation approved the full new-attempt input, remaining budgets
permit it and fresh human approval minted a new handle. `UNCHANGED_PROGRAM` requires exact program equality; every changed
program field must belong to a structural delta category explicitly named by Critique. Same-handle/ID replay, stale
approval, undeclared change, or a fresh ID without that Critique decision is denied. Program-digest equality is not itself
a replay condition and the Host does not judge retest usefulness. Before Evaluation, the Host reserves a conservative
Evaluation-plus-Critique token ceiling from the exact authoritative budget; insufficient reservation prevents both calls,
and completed invocation receipts debit actual usage and return the unused reservation. Tests cover the allow/deny branches,
positive-but-insufficient token budget, receipt overrun, declared/undeclared deltas, printed fake events and collector
tampering.
Malformed completed model output retains and charges its exact attributable receipt. Receipt attribution and usage
certainty are separate: regardless of final receipt status, `UNKNOWN_POST_EGRESS` retains any exact known partial usage and
forfeits the rest of that invoked role's reserved ceiling, while `ZERO_PRE_EGRESS` proves that the unused role reservation
may be released. Missing or invalid
receipt accounting is a typed model failure and conservatively forfeits the invoked role ceiling without discarding a prior
role's valid receipt. An uncalled later role's reservation is released. The typed semantic outcome records role, valid
receipts, exact used tokens, forfeited tokens, overrun and remaining budget for every success and failure path.
