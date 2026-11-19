# Host Admission Component

## 책임

Validation을 통과한 normalized action이 candidate, image, policy와 사람 승인 범위에 정확히 속하는지
deterministically 검사하고 one-use in-memory handle을 발급한다. Validation output은 권한이 아니다.

## `AdmissionRequestV1`

| Field | Type / bound | 규칙 |
| --- | --- | --- |
| `version` | literal `admission-request-v1` | 필수 |
| `candidate_id` | identifier ≤128 | handoff와 일치 |
| `candidate_bundle_hash` | existing canonical hash | approval binding |
| `source_snapshot_hash` | existing canonical hash | approval binding |
| `source_binding` | `SourceBindingV1` | current image 검사 결과 |
| `image_id` | engine image ID ≤256 | exact 실행 identity |
| `image_source_root` | absolute container path ≤256 | archive input과 동일 |
| `attempt_no` | integer 1..64 | budget 안 |
| `validated_action` | exact `ValidatedActionV1` | Validation boundary가 host-side 생성 |
| `sandbox_profile_id` | identifier ≤128 | policy allowlist |
| `approval` | `RuntimeApprovalV1` or null | null이면 deny |
| `expires_at` | timezone-aware datetime | 미래, bounded TTL |

`ValidatedActionV1`은 literal `validated-action-v1` version, exact `PlannerActionV1 action`과 exact
`ValidationOutputV1 validation`을 한 object로 묶는다. model이 만들지 않고 Validation response boundary가 action과 result를 함께
revalidate한 뒤 생성한다. `validation.action_is_valid=true`이고 issue가 0개여야 한다. 별도 action과
Validation output을 나중에 조합할 수 없다.

## 사람 승인 binding

`RuntimeApprovalV1`:

| Field | Type / bound | binding |
| --- | --- | --- |
| `version` | literal `runtime-approval-v1` | 필수 |
| `approval_id` | identifier ≤128 | audit identity |
| `approver_subject_id` | identifier ≤128 | 사람 principal |
| `issued_at`, `expires_at` | UTC datetime | issued < expires, TTL 최대 24시간 |
| `candidate_id` | identifier ≤128 | exact |
| `candidate_bundle_hash` | existing canonical hash | exact |
| `source_snapshot_hash` | existing canonical hash | exact |
| `source_binding_status` | `DECLARED | VERIFIED` | exact |
| `image_id` | text ≤256 | exact |
| `image_source_root` | absolute container path ≤256 | exact |
| `adapter_template_id` | identifier ≤128 | exact |
| `parameters` | exact canonical tuple | exact |
| `probe_node_ids` | exact sorted tuple | exact |
| `impact_oracle_id` | identifier or null | exact |
| `sandbox_profile_id` | identifier ≤128 | exact |
| `max_attempt_no` | integer 1..64 | resource envelope |

P0는 exact `RuntimeApprovalV1` fixed fake fixture만 사용한다. 실제 approval issuer, UI와 persistent record는 product
activation phase에 구현한다. approval을 생략하거나 Validation boolean으로 대체하지 않는다.

## closed deny code

`CANDIDATE_MISMATCH | BUNDLE_MISMATCH | SNAPSHOT_MISMATCH | IMAGE_MISMATCH |
ACTION_MISMATCH | TEMPLATE_NOT_ALLOWED | PARAMETER_NOT_ALLOWED | PROBE_NOT_ALLOWED |
ORACLE_NOT_ALLOWED | SANDBOX_PROFILE_DENIED | APPROVAL_REQUIRED | APPROVAL_EXPIRED |
BUDGET_EXHAUSTED | SOURCE_BINDING_MISMATCH`

P3 runtime admission은 exact P2 outcome만 받는다. `UnverifiedImageIntakeV1`은
`SOURCE_BINDING_MISMATCH`로 거부하고, `VerifiedImageIntakeV1`만 live lease 검사 뒤 handle을 받을 수 있다.

Admission은 `source_binding.candidate_id`, `image_id`, `image_source_root`, `source_snapshot_hash`가
request와 approval의 동일 field에 exact 일치하는지 검사한다.
`source_binding.eligible_evidence_ids`는 handoff `source_bindings`에서 excerpt/coverage/truncation
규칙으로 계산한 eligible subset과 exact 일치해야 한다.

P0 wire는 request expiry가 approval의 `issued_at < expires_at <= approval.expires_at` 안에 있는지
검사한다. P3 Admission Service는 trusted host clock으로 request와 approval이 현재도 유효한지 다시
검사하며, model 또는 user가 제공한 시간을 현재 시각으로 사용하지 않는다.

## handle

성공 시 host는 opaque `admitted_action_handle`을 메모리에만 만들고 다음 exact object에 결속한다.

```text
candidate + existing hashes + source binding + image ID + attempt
+ normalized action + sandbox profile + approval + expiry
```

handle은 한 번만 atomic consume할 수 있고 process 재시작 뒤 복구하지 않는다. DB row, receipt graph,
seal 또는 새 hash를 만들지 않는다.

Nested input은 `type(value) is ExpectedClass`를 요구하거나 exact dict로 다시
`model_validate(..., strict=True)`한다. `FrozenStrictModel`의 subclass instance를 그대로 신뢰하지 않는다.

## 완료 기준

- 한 field라도 substitution되면 deny한다.
- expired/consumed handle은 Runner에 도달하지 않는다.
- fake approval과 fake handle로만 P0 unit test를 수행한다.

## Amendment — 2026-10-10: P3 service 경계

P3 Admission Service는 caller가 만든 `AdmissionRequestV1`을 권한으로 받지 않는다. Exact candidate,
verified intake와 live lease, validated action, approval, attempt/profile과 construction-bound trusted host
clock에서 성공 request를 파생한다.
Valid input mismatch는 existing `AdmissionDenyCode` precedence로 닫고 malformed input은 handle 없이 internal
`AdmissionInputError`로 닫는다. Approval issuer와 persistent record/revocation은 P7 비범위다.

성공 handle은 process-local exact object이고 one-use atomic consume 뒤 record를 제거한다. 문자열 token,
serialization, DB, receipt와 새 hash가 없다. 한 lock 아래 graph-run/candidate-scoped issued attempt를 기록해 approval과
action이 달라도 replay와 non-increasing attempt를 거부한다. P3는 live lease를 admission과 consume에서 확인하지만 release와
전체 attempt lifetime ownership은 P4 host loop가 담당한다.

Host policy를 approval보다 먼저 검사하고 이후 approval exact binding과 half-open validity
`issued_at <= now < expires_at`를 검사한다. invalid handle은 P4가 `BLOCKED/POLICY_DENIED`로 short-circuit하며
Evaluation model에 전달하지 않는다.

Registry는 construction 뒤 한 `AdmissionServiceV1`에만 issuer capability를 한 번 결속하고 public handle mint
API를 노출하지 않는다. Capability 내부의 handle issue는 같은 lock에서 attempt/cap/closed를 재검사하고 expired handle record만 purge한 뒤 ledger와
handle을 함께 commit한다. 전달된 run/candidate/attempt/backend 인자가 payload authority와 다르면 internal
configuration error로 거부한다. Admission/registry는 같은 host clock object를 사용한다. Handle payload는 admission에서
resolve한 Adapter, immutable profile snapshot과 backend key를 소유한다.

현행 `RuntimeApprovalV1`에는 graph run field가 없다. 모든 candidate/bundle/snapshot/image/action/profile binding이
exact 일치하면 같은 approval envelope를 서로 다른 graph run에서 다시 사용할 수 있고 run별 ledger는 독립적이다.
P7 approval issuer가 run binding과 revocation을 추가하기 전까지의 wire-compatible 제한이다.

## Amendment — 2026-10-11: P7 approval authority

P7B는 현행 `RuntimeApprovalV1`, Admission ordered decision과 `RuntimeApprovalSourceV1` port를 유지하고 별도
admission 계층을 만들지 않는다. Approval authority는 WSG와 분리된 version 1 SQLite file 하나를 소유한다.
이 파일은 approval request/approval/run claim만 저장하며 WSG schema v5를 변경하지 않는다.
Store는 process 시작 시 exact schema version을 검사하고 자동 destructive migration을 하지 않는다. Rollback은
service를 중지한 뒤 authority file을 보존하고 P7 activation을 끄는 것이다.

Configured private `authority_root/approval-v1.sqlite3`의 `user_version`은 1이다. Table 책임과 key는 다음으로
고정한다.

- `approval_requests(request_id PK, graph_run_id, base_import_id, candidate_id, candidate_bundle_hash,
  source_snapshot_hash, source_binding_status, claim_generation, attempt_no, exact_action_json, image_id,
  image_source_root, profile_id, state, decision_mode nullable, created_at, expires_at,
  UNIQUE(graph_run_id, base_import_id, candidate_id, claim_generation, attempt_no))`
- `approvals(approval_id PK, request_id UNIQUE, exact_approval_json, issued_at, expires_at)`
- `run_claims(graph_run_id, base_import_id, candidate_id, owner_session_id, claim_generation, state, started_at,
  finished_at, PRIMARY KEY(graph_run_id, base_import_id, candidate_id))`

세 table은 `STRICT`이며 SQLite 3.37 이상을 preflight한다. Integer column은 `typeof`, 범위와 closed-state
CHECK를 중복 적용한다. Request state는 `PENDING | APPROVED | DENIED | EXPIRED | REVOKED | CONSUMED`다.
`decision_mode`는 `PENDING | EXPIRED`에서 null이고 operator가 만든 `APPROVED | DENIED | CONSUMED`에서
필수다. `REVOKED`는 원 상태의 provenance를 유지해 PENDING에서 왔으면 null, APPROVED에서 왔으면 non-null이다.
Approval row는 CONSUMED request에 결속한 immutable issued record다.
Preflight는 자동 생성된 request unique index까지 확인한다.

JSON columns은 strict contract를 canonical JSON으로 다시 parse하며 bounded exact action/approval만 담는다. Raw
provider body와 자유형 text는 허용하지 않는다. Unknown version, missing index/constraint와 integrity failure는
자동 repair 없이 fail-closed한다. V2 migration이 필요하면 별도 amendment와 copy-verify-swap 계획을 작성한다.
`attempt_no`는 exact action JSON에서 추론하지 않고 integer column으로 저장한다. 따라서 같은 claim generation의
한 attempt에는 action이 달라도 pending request와 approval을 하나만 만들 수 있다. WSG runtime key와 동일하게
`base_import_id`를 authority identity에 포함한다. INSERT transaction은 `attempt_no = 기존 request의
COALESCE(max(attempt_no), 0) + 1`도 강제한다. 따라서 한 generation의 첫 request는 attempt 1이고 이후
request는 gap 없이 증가하며 duplicate와 non-increasing attempt를 함께 거부한다.

V1 principal은 authority directory와 DB file을 소유한 local OS uid다. Directory mode는 0700, file mode는 0600,
`effective uid == directory owner == file owner`를 요구하며 symlink와 group/other write를 거부한다. Remote identity,
free-form username과 caller-provided subject는 인증 근거가 아니다. Issued record의 `approver_subject_id`는 host가
`local-uid:<uid>`로 만든다.

`approval_for()`는 live Planner/Validation이 고른 exact action에 대해 다음 blocking workflow를 수행한다.

1. Product가 pre-intake에 획득한 `(graph_run_id, base_import_id, candidate_id, owner_session_id,
   claim_generation)` durable run claim이 current인지 확인하고, claim-bound facade는 전달된 candidate의
   graph run/candidate identity도 token과 exact match하는지 DB write 전에 검사한다.
2. Exact candidate/image/action/profile/expiry와 attempt를 가진 bounded `PENDING` request를 INSERT-only로 만들고
   request ID를 operator boundary에 노출한다. Unique conflict는 기존 row를 바꾸지 않고 fail-closed한다. Raw
   model response, rationale, executable과 evidence body는 저장하지 않는다.
3. Current invocation은 verified image lease와 run claim을 유지하되 SQLite transaction을 열어 둔 채 기다리지
   않는다. Bounded deadline까지 같은 local uid가 exact request를 `APPROVED` 또는 `DENIED`로 결정한다.
4. `APPROVED`이면 runner-side authority가 request row의 stored source-binding status와 live binding을 다시
   비교하고 Admission과 같은 injected UTC clock으로 기존 `RuntimeApprovalV1` wire를 만든다. Approval TTL은
   positive·24시간 이하이며 admission과 execution에 필요한 bounded interval을 제공한다. 한
   `BEGIN IMMEDIATE`에서 current claim과 request attempt를 재검사하고 immutable approval row 생성과 request
   `APPROVED → CONSUMED` CAS를 완료한다. Facade는 identity+generation+attempt로 조회하며 action 유사도로 찾지
   않고 `max_attempt_no = request.attempt_no`로 고정한다. `DENIED`/timeout/duplicate이면 null을 반환해 existing
   `APPROVAL_REQUIRED` path로 닫는다.

Operator decide는 current claim이 같은 `(owner_session_id, claim_generation)`의 `RUNNING`인지 확인한 뒤
`UPDATE ... WHERE request_id=? AND state='PENDING' AND expires_at>now` compare-and-set으로만 상태를 바꾼다. Runner
timeout도 `PENDING → EXPIRED` compare-and-set 뒤 row를 다시 읽으며, 그 사이 operator가 먼저 commit했다면
`APPROVED`를 존중한다. Decide transaction은 closed `decision_mode =
INTERACTIVE_LOCAL_UID | SCRIPTED_LOCAL_UID`도 함께 기록한다. Startup은 이전 owner의 `PENDING` request를
expire하고 이전 owner의 unconsumed `APPROVED` request만 revoke한다. `CONSUMED` request와 그 immutable
approval row는 실행 기록으로 유지한다.

Timeout/deny 결과는 graph에 persist하지 않는다. 같은 `RuntimeAgentLoopV1` instance는 재사용하지 않으며 다음
product invocation은 fresh loop를 만든다. Timeout된 request는 승인할 수 없고 새 claim generation의 exact request와
approval이 필요하다.

Single-runner exclusivity와 operator DB access는 서로 다른 lock이다. Runtime process만
`authority_root/runtime.lock`을 exclusive `flock`으로 보유한다. 두 번째 runtime process는 side effect 전에
fail-closed한다. SQLite는 WAL mode와 bounded busy timeout을 사용하고 모든 runner/operator mutation은 짧은
`BEGIN IMMEDIATE` transaction으로 끝낸다. Short-lived operator CLI는 DB file lock을 소유하지 않고 같은
euid/owner/mode/no-symlink preflight를 통과한 뒤 pending row를 읽고 decide한다. 따라서 runner가
`approval_for()`에서 기다리는 동안 별도 same-uid operator process가 approve/deny할 수 있다. Runner-side
authority와 Admission은 같은 injected UTC clock object를 사용하고 request deadline도 그 clock으로 계산한다.

P7C부터 product composition이 `RuntimeLockV1`을 한 번 획득하고 approval authority와 Docker daemon
authority에 같은 held object를 주입한다. Approval authority가 lock을 별도로 다시 열거나 소유권을 복제하지
않는다. 두 authority는 같은 canonical `authority_root`와 held 상태를 검사하고 product owner가 Docker
empty-store close 뒤 approval authority, 마지막으로 lock 순서로 닫는다. Operator CLI의 SQLite-only access는
이 변경과 무관하다. Product는 기존 mkdir+euid-owned `0700` root validation을 lock construction 전에 수행한다.
Injected-lock approval authority의 `close()`는 shared lock을 닫지 않는다. Docker close가 실패하면 approval
authority와 lock은 process exit까지 유지되고 HOLD recovery fact를 남긴다.

Product composition은 image intake/model call 전에 `(graph_run_id, base_import_id, candidate_id)` claim을 획득하고
`approval_for()`는 current `owner_session_id + claim_generation`을 확인만 한다. Claim state machine은
`RUNNING → STORED | NOT_PERSISTED | ABANDONED`다. `NOT_PERSISTED | ABANDONED → RUNNING`은 same/new owner의
strictly increasing generation에서만 허용하고 이전 generation의 unconsumed `PENDING | APPROVED` request를
expire/revoke한다. `STORED`는 다시 claim하지 않는다.
Process startup은 이전 owner의 `RUNNING` claim을 `ABANDONED`로 바꾸고 unconsumed `APPROVED` request를 revoke한다. Restart
뒤 admitted handle/attempt를 resume하지 않으며 cross-run, revoked, expired, foreign action/profile record와
non-increasing attempt는 approval을 반환하지 않는다.

`owner_session_id`는 runtime process가 `runtime.lock`을 보유한 한 lifetime이다. Process-wide authority에서
candidate loop에 넘기는 approval source는 current claim token에 결속한 facade이며, 기존
`RuntimeApprovalSourceV1.approval_for(...)` signature는 바꾸지 않는다. Pre-intake 순서는 product dirty latch →
WSG stored-verdict check → claim → image intake다. WSG verdict가 확인되면 `reconcile_stored`가 `RUNNING`(owner
무관)·`ABANDONED`·`NOT_PERSISTED`를 `STORED`로 전환하고 unconsumed `PENDING | APPROVED` request를 revoke한다. `STORED`에는
idempotent이며 실행하지 않는다. Claim decision은 `STORED → ALREADY_ATTEMPTED`, current `RUNNING → CONFLICT`,
`NOT_PERSISTED | ABANDONED → CLAIMED`로 고정한다.

Approval wire에 새 hash나 signature를 추가하지 않는다. Caller가 제출한 `RuntimeApprovalV1` JSON은 authority가
아니다. P7B 완료에는 blocked runner + concurrent same-uid operator approval, pending→approve/deny, bounded wait,
issue/read/revoke, local-owner rejection, claim generation과 reclaimed-generation decide rejection, atomic attempt
consumption, cross-run replay, two-runner rejection, approve/timeout race, stale pending expiry, expiry, corruption과
restart-abandon regression이 포함된다. Reconcile matrix는 RUNNING(any owner)·ABANDONED·NOT_PERSISTED→STORED,
STORED idempotency와 unconsumed request revoke를 포함하고, startup revoke와 runner/Admission shared-clock
identity도 검증한다.
UI와 광범위 Control Room 재설계는 제외한다.

## Amendment — 2026-10-11: interactive decision attestation

Operator CLI는 caller가 decision mode 문자열을 고르는 `--mode`를 제공하지 않는다. Interactive
`approve|deny`는 stdin과 stdout이 모두 TTY이고, CLI가 표시한 bounded pending summary의 exact request ID를
operator가 다시 입력했을 때만 `INTERACTIVE_LOCAL_UID`로 mutate한다. non-TTY, EOF 또는 mismatch는 pending row를
바꾸지 않는다. 자동화는 명시적인 `approve-scripted|deny-scripted` subcommand로 분리하고 항상
`SCRIPTED_LOCAL_UID`를 기록한다. Public operator API는 `decide_scripted()`만 제공하고 interactive mutation은
CLI module-private TTY+retype boundary만 호출한다. `decision_mode`가 persisted path attestation이며 별도 retype
field는 추가하지 않는다. 이는 same-uid operator attestation이며 human identity의 cryptographic proof는 아니다.
기존 authority schema, CAS와 approval wire는 바꾸지 않는다.
