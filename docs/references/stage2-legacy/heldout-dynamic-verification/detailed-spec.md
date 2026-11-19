# Detailed spec — held-out source-review dynamic verification (v3.1)

> **v3.3 (2026-11-08)** — Codex r3 (M2 RESOLVED; H2·H3 PARTIAL; H1 NOT-RESOLVED). 교정: H3 overlay 는 shadow-loop
> 의 seed/frontier/DEFINES_ROLE 기계장치를 피해 **VulnPy raw-insert 선례**로 정렬(사용자 택한 (B)의 가장 충실한
> 실현), H2 required-empty 필드 + ordered step 은 EvidencePath.hops(claim_id 조인), H1 주장 범위를 정직히 좁힘.
> (아래는 r2 반영 내역) Codex r2 (H4·M1 RESOLVED; H2·H3·M2 PARTIAL; H1 NOT-RESOLVED) 반영. 교정:
> H3 overlay 는 shadow-loop API(write_security_delta_readback 아님) + 멀티-candidate 충돌 가드, H2 필수 필드
> 전체 + terminal 기반 route step, M2 usage 정직 집계/fail-closed, H1 git-committed report-hash 사전등록.
> 리뷰 기록: `heldout-dynamic-spec-v3-review-r1.md`, `heldout-dynamic-spec-v31-review-r2.md`.

Development unit: **`platform/heldout-source-review-dynamic-verification`**. 위험도 **High**
(Stage I↔II persistence/contract, 보안 경계, 영속 데이터). 기존 Stage II 스펙을 최대한 amend 한다:
`stage-ii-runtime-poc/candidate-handoff.md`(survivor producer intake), Stage II README /
`docker-sandbox-backend.md`(web-app target 실행). **Agent-confirmation 검증**이며 독립 host oracle
은 두지 않는다(2026-11-08 수렴 결정).

> 결정 LOCKED 2026-11-08 (user: "추천안대로해"):
> 1. **핀 권한** = Label_Manifest_Scoring git 등록 체인 재사용(`evaluation/Label_Manifest_Scoring/heldout.py`
>    `_require_registration_chain`, `_provider_checks`). 새 발급기 없음.
> 2. **(REVISED 2026-11-08)** 그래프 persistence = **VulnPy-선례 경로를 실제/guarded owner-loop API 로**.
>    `freeze_candidate` 전체 재사용은 하지 **않는다** — grounding 이 밝힌 바: freeze_candidate 는 그래프
>    상태에서 bundle 을 재구성·readback 검증하므로 진짜 재사용은 finding 마다 build_candidate-valid dataflow
>    증거 행렬 합성이 필요하고, 이는 source-review 가 그 입도로 확립하지 않은 dataflow 증명을 날조할 위험이
>    있다. Stage II survivor reader `read_current_runtime_candidate_material_v2` 는 bundle 을 readback-
>    rebuild 하지 않는다("legacy DTO bytes are not semantic authority"). 따라서 경로:
>    `import_projection` → `prepare_shadow_round` → `advance_shadow_role_step`(delta = SOURCE/SINK nodes +
>    evidence + OPEN nonblocking gap, **edge 없음**) → terminalize → `candidate_evidence_bundles`
>    INSERT(disposition INCOMPLETE, bundle_hash == graph parent) → siblings materialize/persist(T3). 정직한
>    INCOMPLETE; 여전히 CRITIQUE_SURVIVOR + VALID attestation + Stage2SurvivorHandoffV1 산출. 어댑터가 3 txn
>    (import / overlay-write+terminalize / sibling append) 순서·복구를 직접 소유한다.
> 3. **Phase B 토폴로지** = B-i loopback 런처(sandbox는 `network=NONE` 유지; 새 loopback 앱 런처 +
>    `runtime_v3_local_http` `HostPreboundConnectorV3` 위 Host prebind). B-ii 네트워크 계약 개정은 안 한다.

## 1. 목적 (Purpose)
Stage I Critique를 통과한 v7/v8 source-review finding을 기존 Stage II runtime-agent-loop로 **공격을 통해
동적 검증**(agent confirmation)하고, held-out 동적 recall/precision을 산출한다. 확인된 한 갭을 닫는다:
v7/v8은 영속 `CRITIQUE_SURVIVOR` 결정 + VALID `HostIntegrityAttestationV1` + `Stage2SurvivorHandoffV1` 을
방출하지 않는다.

## 2. 범위 (Scope)
### 포함 (In)
- **(Stage I) source-review survivor→persistence 어댑터** — Phase A, 지금 구현, 오프라인/가역.
  verified-complete 한 v7/v8 sealed run에서, final-gate 선정이 끝난 RETAIN claim을 typed 의미 결정 +
  host-유도 integrity attestation + 영속 sibling 레코드로 만들어 기존 producer 체인에 넣는다.
- **(Stage II) web-app 동적 검증 경로** — Phase B, 설계 확정·구현은 Phase A 이후.
  bound candidate + Dockerized web-app target을 Planner→Validation→admission→execution→Evaluation→Critique→
  Evidence Gate→verdict 로 흘린다. Planner가 HTTP 공격을 작성(ADAPTER_ACTION / EXPERIMENT_PROGRAM).
- **(측정)** 동적 verdict → 사전등록 known-vuln 목록 대비 held-out recall/precision.
### 제외 (Out)
- 독립 host oracle 없음, causation-control 장치 없음, agent graph-write 툴 없음, durable in-session
  retrieve-by-coordinate 메모리 없음(현재-attempt authenticated citation + terminal audit 만).
- 사용자 명시 확인 없는 live PyGoat/DVGA 실행 없음. frozen Stage I schema 바이트, 범용 sink 테이블,
  static label-manifest scorer 변경 없음.
- RETAIN→survivor 이름만 바꾸기 없음. graph membership 으로부터 VALID 유도 없음. local P1 을 global
  좌표로 취급 없음.

## 3. 현재→목표 갭 (Gap)
- 기존 VulnPy producer 체인은 end-to-end 조합된다: `agent_led_actual_runtime.py` →
  `materialize_mission_semantic_review_result_v1` → `persist_phase_e_stage_i_siblings_v1` →
  `load_agent_led_vulnpy_stage_i_products_v1` → `agent_led_stage2_composition.py`.
- v7/v8 은 RETAIN claim 을 sealing 하지만(§4.0 참조) 다음을 전혀 방출하지 않는다: mission-review
  `CRITIQUE_SURVIVOR` 결정, VALID `HostIntegrityAttestationV1`, 영속 sibling, `Stage2SurvivorHandoffV1`.
- **핵심 사실**: v7/v8 sealed 레코드는 survivor 의 *의미 내용*은 담지만 mission-analysis **바인딩 신원**
  (mission/target/snapshot hash, candidate_id/revision, source/scope/provenance digest, `*_parent_hash`,
  `evidence_ref_hash`/`context_hash`/`envelope_hash`)은 하나도 담지 않는다 → 어댑터가 이것들을 **생성(mint)
  하고 일관되게 꿰어야** 한다. threading 순서(grounded): CurrentEvidenceRefV1 를 먼저 mint →
  AnalysisHostIntegrityContextV1 의 source/scope/provenance_digest 는 그 refs 에서
  `current_evidence_coordinate_digest_v1` 로 **파생** → envelope 는 integrity_status=VALID + 4 parent
  hash + 완전 membership 동일성 요구(`proposal_contracts.py:381-500`).

## 4. 계약 (Contracts)
모든 file:line 은 현재 worktree 기준. 핵심 파일:
`src/agent_workflow/stage_i/mission_review/semantic_decision.py`(결정/attestation/materializer),
`src/agent_workflow/working_security_graph/phase_e_handoff.py`(graph parent/siblings),
`src/agent_workflow/working_security_graph/sqlite_store.py`(3 txn),
`src/agent_workflow/contracts/stage_i_persistence.py`(Stage2SurvivorHandoffV1),
`src/agent_workflow/stage_i/mission_analysis/proposal_materializer.py`(mint helper),
`evaluation/VulnPy_Full_E2E/agent_led_preparation.py`(재사용할 minting 경로),
`src/agent_workflow/static_analysis/source_review_contracts.py`(sealed record).

### 4.0 입력 run 의 진본성 (fixes H2)
어댑터는 단일 scope report 가 아니라 **완전한 sealed run** 을 요구·검증한다. sealed record 타입(grounded):
- `SourceReviewV7BatchReportV1`(source_review_contracts.py:5566; v8 = `SourceReviewV8BatchReportV1`:5832) =
  report.json. `status` ∈ {"SUCCEEDED","INCOMPLETE"}; `request_hash`/`revision`/`final_gate_hash`/
  `final_graph_hash`/`final_site_table_hash`/`report_hash` 보유. **run_id·site_id 은 top-level 에 없음.**
- `SourceReviewV7ScopeReportV1`(:5494) per (wave,batch_id): `final_claims: tuple[SourceReviewV7Finding]`,
  `claim_rounds: tuple[SourceReviewV7ClaimRound]`, `scope_report_hash`.
- RETAIN 판정: `SourceReviewV7ClaimRound`(:5484) `final_decision: Literal["RETAIN","DISCARD"]`(:2529),
  `final_reason_code`, `termination`(CRITIQUE_DECISION 은 *termination* 값이지 disposition 이 아님).
  retained = `{row.claim_id for row in scope.claim_rounds if row.final_decision=="RETAIN"}`
  (source_review_v7_batch.py:1184).
- Finding/site: `SourceReviewV7Finding`(:5343, `SourceReviewV4Claim`:1326) — `claim_id`, `site_id`,
  `vulnerability_class`, `citation_ids: tuple[Hash]`(본문 아닌 ID 해시); site 좌표는 `SourceReviewV4Site`(:1054)
  `path/callable_id/kind/span`, `SourceReviewV4Span`(:1013) byte/line/col.
- final-gate exclusion set: `SourceReviewV7FinalGateV1`(:5247) `rejections: tuple[...FinalGateRejection]`(:5102,
  reason `FINAL_SINK_SITE_FORWARDS_IN_REPO`). exclusion 은 `frozenset((wave,batch_id,claim_id))` 로 표현
  (source_review_v7_batch.py:1194; `report.final_snapshot.excluded_claims`, source_review_v7_waves.py:415-419).
  `verify_source_review_v7_batch_report`(:1693) 는 {report,request,phase0,expansion,final_plan,wave_plans,
  wave_records,final_gate} 를 반환(:1847).

**admission 조인(verdict-4 교정):** `final_snapshot` 은 scope 좌표+count 를 담지 claim 목록이 아님
(source_review_contracts.py:5543). 따라서 선정된 verified scope 의 `final_claims` 항목을 그에 매칭되는
retained `SourceReviewV7ClaimRound`(`final_decision=="RETAIN"`)에 **조인**한 뒤 exclusion frozenset 을
확인한다. claim 은 다음을 모두 만족할 때만 admit: `final_decision == RETAIN`, 선정 scope 의 final_claims 에
존재(조인 성립), **final-gate exclusion set `(wave,batch_id,claim_id)` 에 부재**, 모든 parent hash 가
byte-exact 검증, `status == SUCCEEDED`, 그리고 §4.0a 핀+replay 통과. 그 외 → typed producer error,
survivor 없음(fail closed). hash 자기일치만으로는 불충분.

### 4.0a 핀 custody + replay (fixes H1) — 결정 1
**grounded 사실(H1):** 현재 Label_Manifest_Scoring 등록/prepare-gate 필드 집합에는 `report_hash` 가 **없다**
(heldout.py `STAGE1/2/2B_V2_FIELDS`·`PREPARE_GATE_V2_FIELDS`:1030-1045). `report_hash` 는 오직 **post-run**
run-summary(`RUN_SUMMARY_V2_FIELDS`:1043)에만 있고, `_check_score_v2`(:1424)는 replay 된 report 를 *그 동일한*
post-run summary 에만 대조한다(`report.report_hash == summary["report_hash"]`:1439) — 즉 **자기정합 검사**다.
등록이 bind 하는 것은 REQUEST 쪽(`profile_request_hash`, STAGE2B_ARM_FIELDS:1042; `_summary_bound`:1356)뿐이고
RESPONSE(report_hash)는 사전 커밋되지 않는다. report+summary 동시 치환이 자기정합으로 통과할 수 있다.

**threat model:** 자가운영 held-out 평가의 *과학적 무결성*(자기기만/overfitting 방지)이 대상이다. report_hash 는
본질상 post-run 산출이라 실행 전 그 값을 커밋할 수 없다 — 얻을 수 있는 custody 는 **git-커밋된 사후 등록**이다.

**규약(이 유닛이 소유, Label_Manifest_Scoring 미개정 — 선호):** 어댑터는 held-out run 의 `expected_report_hash`
(+ `expected_revision`)를 **git 에 커밋된 report-hash 사전등록 아티팩트**(HEAD 의 ancestor revision 에서,
custody root = git 이력)에서만 resolve 한다; untrusted output_root 의 자체 run-summary 를 신뢰하지 않는다.
그 커밋된 값으로 `verify_source_review_v7_batch_report(output_root, expected_report_hash,
expected_revision=..., profile=V7|V8)`(source_review_v7_batch.py:1693) replay 를 admission·VALID **이전에**
요구한다(`REPORT_PIN_MISMATCH`/`REVISION_MISMATCH` 강제, `_replay_revision` source_review_v4_batch.py:524).
커밋된 등록이 없으면 `PIN_UNREGISTERED`; replay 실패면 `REPLAY_FAILED`. 둘 다 survivor 없음. **거부된 대안:**
Label_Manifest_Scoring 의 STAGE2B_ARM_FIELDS/prepare-gate 에 expected_report_hash 를 추가(cross-unit, eval
권위 계약 변경 — blast radius 큼).

**보장 범위 명시(H1, r3 반영 — 정직한 한계):** git-커밋 핀은 **커밋 이후의 치환**만 탐지한다. 자가운영자가
replay-valid 한 report+summary 를 먼저 만들고 그 해시를 커밋하는 **커밋-전 selective-rerun** 은 기술적으로 막지
못한다(ancestor-of-HEAD 는 first-result custody 를 세우지 못함). 이는 자가운영 held-out 평가에 **내재된** 한계다.
따라서 이 유닛은 **first-result 무결성을 암호가 아니라 리포의 기존 preregistration 프로세스 규율에 의존**한다:
E2E 실험 규칙(experiments README 에 실행 **전** PLANNED 행 + 정확한 commit revision 고정; [[token-usage-per-wave]]
및 통합 명세의 실험 비교 기록 규칙)에 따라 held-out run 의 expected_report_hash 를 **결과(recall/precision) 산출·
열람 전에** append-only 로 커밋한다. 스펙의 기술적 보장은 "**post-registration 치환 탐지**"로 한정하고, first-run
custody 는 이 프로세스 통제로 명시한다(§4.5 측정 사전등록과 동일 규율).

### 4.1 Minting + threading 설계 (fixes H1 — 어댑터가 VALID 를 유도)
**원칙: 모든 해시는 VulnPy producer 가 쓰는 동일 helper 로 mint — hand-roll 금지.** 재사용 경로(grounded):

minting 순서 (각 admit 된 RETAIN claim 을 slot 에 매핑):
1. **mission/target/snapshot hash** — `agent_led_preparation.py:85-88` 공식 재사용:
   `source_rows = tuple((path, sha256_bytes(content)) ...)`; `snapshot_hash = canonical_hash(source_rows)`
   (= snapshot_binding_hash); `target_hash = canonical_hash({"commit":<pinned>, "sources":source_rows})`;
   `mission_hash = canonical_hash({"run_id":run_id, "target_hash":target_hash})`. (mission-identity 불변식은
   fresh_graph:273 이 재확인.)
2. **CurrentEvidenceRefV1** — `issue_current_evidence_ref_v1(revalidation, *, historical_ref=None)`
   (proposal_materializer.py:261)로 발급(어댑터가 `evidence_ref_hash` 를 직접 계산하지 않음). VulnPy 는
   `source_digest = snapshot_binding_hash`, `scope_digest = graph["projection_hash"]`,
   `provenance_hash = canonical_hash(provenance{commit,source_manifest,graph_projection_hash,
   graph_provenance_hash})` 로 채움(agent_led_preparation.py:196-210). candidate_id/revision 은 slot 배정
   (VulnPy: `slot-{i:03d}`/`scope-{i:03d}`, revision=1).
3. **AnalysisHostIntegrityContextV1 (integrity_status=VALID)** — `build_analysis_host_integrity_context_v1`
   (proposal_materializer.py:354; `integrity_status` 기본 "VALID":362). source/scope/provenance_digest 는
   `current_evidence_coordinate_digest_v1(refs,"<field>")`(proposal_contracts.py:190)로 refs 에서 **파생**.
4. **MissionAnalysisCandidateProposalV4** (≥1 impact_codes, ≥1 route_alternatives 각 ≥2 step, ≥1 support_ref)
   → **MissionAnalysisProposalV4** → **SemanticCritiqueInputEnvelopeV1** (4 parent hash + 완전 membership;
   proposal_contracts.py:381-500). envelope 는 `integrity_context.integrity_status=="VALID"` 를 강제.

#### 4.1a Host-유도 integrity (VALID 의 출처) — 핵심 보안점
`materialize_mission_semantic_review_result_v1`(semantic_decision.py:659)의 `integrity_status_by_candidate`
는 **caller 가 주는 `{candidate_id: "VALID"}` dict**(:667-689); seam 은 파생하지 않는다. 따라서 VALID 를
공급하기 전에 어댑터는 자체 **host 검증 알고리즘**을 실행해야 한다: VALID ⇔ 모든 parent artifact(report/
scope/path-table/wave/snapshot/evidence/ledger)가 trust root 대비 byte-보존 hash commitment 로 검증 + run
SUCCEEDED + §4.0a 핀+replay 통과 + claim 의 source/evidence 바인딩이 정확히 포함된 바이트로 resolve.
**graph membership 으로부터 VALID 는 절대 아님.** 결정론적: 같은 sealed run → 같은 결과.

**M1 교정 — invalid 는 envelope 구성 *전에* 제거:** `materialize_mission_semantic_review_result_v1` 는
`integrity_status_by_candidate` 의 key set 이 envelope candidate_id set 과 **정확히 일치**하지 않으면
`CARDINALITY_INVALID`(semantic_decision.py:676)로 거부한다. 그러므로 "map 에서 빼고 eligibility 가 False 가
되게" 하는 방식은 불가능하다. 대신 host 검증을 **먼저** 수행하고, 비-VALID candidate 는 proposal/envelope 를
구성하기 **전에** 드롭하여 `INTEGRITY_NOT_VALID` 를 기록한다. envelope·materializer 에는 VALID candidate 만
들어간다. 전부 드롭되어 0개가 남으면 survivor 없는 typed **empty-batch 결과**(에러 아님).

### 4.1b claim→candidate 결정적 필드 매핑 (fixes H2 — "rename 아님" 보증)
매핑은 sealed claim 의 검증된 내용에서만 소싱한다; 자유 서술을 지어내지 않는다. 필수 필드를 소싱할 수 없으면
claim 을 `UNMAPPABLE_SEMANTICS` 로 거부(survivor 없음). 핸드오프가 구성된 필드를 해시하므로(phase_e_handoff
.py:273), 매핑이 내용을 바꾸면 handoff_hash 가 바뀌어야 하고 — 이는 "rename 아님"을 테스트로 증명한다.

grounded: `MissionAnalysisCandidateProposalV4`(proposal_contracts.py:255)의 **필수** 필드 =
candidate_id/revision, vulnerability_class, `profile_ids`(≥1, AnalysisProfileId 7-값 enum),
`hypothesis_summary`(CanonicalText ≤512), `impact_codes`(≥1), `route_alternatives`(≥1), `support_refs`(≥1),
`confidence_band`(LOW/MEDIUM/HIGH). `AnalysisRouteAlternativeV4`(:234)의 필수 =
route_id, `route_kind`(Identifier), `step_codes`(**≥2**), `supporting_evidence_ref_ids`(≥1),
`guard_assessment_code`(CONFIRMED/UNCERTAIN/MISSING). `AnalysisSemanticGapV4`(:46)는 5-값 enum 코드.
**모든 required 필드를 반드시 설정**(empty 허용 필드도 키는 present): candidate `precondition_codes`,
`counterevidence_refs`, `semantic_gaps`, `open_semantic_obligation_codes`, route `counterevidence_ref_ids` 는
default 가 없으므로 **빈 tuple 이라도 명시**한다(소싱 없으면 `()`).
**중요(ordered step 출처):** finding 은 `site_id` 가 **1개**(singular, source_review_contracts.py:1333)이고
`SourceReviewV4Terminal.site_ids`(:1298)는 **유일성만** 검증(순서 아님). 따라서 ≥2 ordered step 은
**`SourceReviewV4EvidencePath.hops`**(:1712, footprint, **(batch_id,claim_id)로 직접 키**, `_v4_chain` 으로
entry→terminal 순서 검증:1724)에서 가져온다 — alias 해석 불필요(terminal 에는 alias 필드 없음). 각 hop 은
(source,target) callable 쌍이며, **ordered hop 체인을 step_codes 로 결정적 인코딩**(예: 첫 hop.source 이후 각
hop.target 을 순서대로); 서로 다른 callable 이 2개 미만이면 `UNMAPPABLE_SEMANTICS`. **site_ids 를 step 으로
쓰지 않는다.**

| candidate/route 필수 필드 | sealed source 출처 | 규칙 |
| --- | --- | --- |
| `vulnerability_class` | `SourceReviewV7Finding.vulnerability_class` | 그대로 projection |
| `profile_ids` (≥1) | vulnerability_class → AnalysisProfileId 고정 맵 | 매핑 없으면 거부 |
| `hypothesis_summary` | claim 의 검증된 review 요약을 canonicalize(≤512) | 비면 거부 |
| `impact_codes` (≥1) | class→impact 고정 코드 맵 | 매핑 없으면 거부 |
| `confidence_band` | claim `tier`/`termination` → LOW/MEDIUM/HIGH 고정 맵 | — |
| `route_kind` | terminal `tier`(PATH_VERIFIED/PATH_HYPOTHESIS) → route_kind 고정 맵 | — |
| `route_alternatives[].step_codes` (≥2) | `SourceReviewV4EvidencePath.hops`((batch_id,claim_id) 키, `_v4_chain` 순서) → ordered callable 체인 인코딩 | 서로 다른 callable <2 면 `UNMAPPABLE_SEMANTICS`; site_ids 사용 금지 |
| `guard_assessment_code` | claim 의 guard review 상태 → CONFIRMED/UNCERTAIN/MISSING 고정 맵 | 소싱 불가면 거부 |
| route `supporting_evidence_ref_ids` (≥1) | 그 route 를 받치는 citation→evidence slot | support_refs 부분집합 |
| `support_refs` (CurrentEvidenceRefV1, ≥1) | `citation_ids` 각 1개 → evidence slot 좌표 | §4.1 helper 로 mint |
| `rationale_codes` (sorted-set, ≥1) | `final_reason_code`+review rationale → reason→rationale 고정 맵 | 자유 텍스트 아님; 매핑 없으면 거부 |
| `counterevidence_refs` | gate_rejected/counter 라운드 | support 와 disjoint |
| `semantic_gaps`(5-값 enum) + `open_semantic_obligation_codes` | 미해결 review 의무 + `completeness_gaps` | 의미 보존(날조 금지); 없으면 `()` |
| `precondition_codes`, `counterevidence_refs`, route `counterevidence_ref_ids` | 해당 review 내용; 없으면 `()` | required 이나 empty 허용 — 키 반드시 present |

**필수 필드 중 하나라도 sealed claim 에서 결정적으로 소싱 불가 → `UNMAPPABLE_SEMANTICS` 거부(survivor 없음).**
disposition 매핑(RETAIN→CRITIQUE_SURVIVOR)은 위 전체 필드 매핑이 성립할 때에만 건전하다; 그 자체만으로는 rename.
테스트: rationale/route step/guard/evidence-role/profile 을 변형하면 handoff_hash 가 바뀌거나 거부되어야 한다
(= 민감도가 아니라 의미보존을 증명하려면, 각 필드가 변형 시 거부 또는 해시 변화 중 하나를 내는지 명시 검증).

### 4.2 정확한 seam 입력 + 호출 순서 (fixes H1)
grounded 시그니처:
- **CritiqueSemanticDecisionDraftV1**(semantic_decision.py:86) = 5필드만: version, candidate_id,
  candidate_revision, disposition∈{CRITIQUE_SURVIVOR,REJECTED,NEEDS_MORE_EVIDENCE}(:29), `rationale_codes`
  (sorted-set, ≥1; 비정규 tuple 은 raise). proposal/evidence/parent-hash 는 draft 에 싣지 않음 — materializer
  가 envelope 에서 당겨옴. **RETAIN → draft(disposition="CRITIQUE_SURVIVOR")** 매핑.
- **materialize_mission_semantic_review_result_v1(*, envelope, decisions, integrity_status_by_candidate,
  usage)**(:659): `decisions` 는 **envelope candidate 당 정확히 1개, envelope 순서**
  (`_preflight_decision_sequence(complete=True)`:637 — 순서가 expected 와 정확히 일치해야 함);
  `integrity_status_by_candidate` key set = envelope candidate_id set(:676, 아니면 CARDINALITY_INVALID);
  **`usage`(M2 교정, r2 반영):** `MissionSemanticObservedUsageV1` 은 정확히 analysis=1/critique=1(=2)의 *관측*
  usage 를 요구하므로 날조가 된다. `MissionReviewUsage`(contracts.py:157) 도 bounded·필수 정수 필드라 항상 진실히
  표현되지 않는다 — per-wave ledger 는 **unknown-usage 시도를 별도로 기록**하며 그 토큰 합을 알게 해주지 않는다
  (source_review_v7_batch.py:1086). **규약:** ledger 의 **알려진** per-wave 토큰 합만 정확한 집계식으로 채우고
  필드 bound 를 지킨다; 어떤 필수 필드라도 알 수 없어(=unknown-usage 포함) 날조해야 하면 **fail-closed**
  (`USAGE_UNREPRESENTABLE`, survivor 없음). 두 기존 계약 모두 표현 불가가 구조적이면, provenance-aware usage
  계약을 명시적으로 amend 한 뒤에만 진행(이 경우 work item 에 cross-contract 변경 기록). 반환
  `MissionSemanticReviewResultV1`(:242) — decisions·integrity_attestations 가 각 candidate 당 1개, 같은 순서(:256).
  VulnPy 동일 호출: agent_led_actual_runtime.py:410-418 (`integrity_status_by_candidate =
  {c.candidate_id:"VALID" for c in ...}`).
- **graph parent per candidate**: `issue_phase_e_graph_candidate_parent_v1(*, graph_run_id, base_import_id,
  candidate_id, candidate_revision, candidate_bundle_hash, target_hash, source_snapshot_hash,
  snapshot_binding_hash)`(phase_e_handoff.py:92) → `PhaseEGraphCandidateParentV1`(:59). 모든 parent 가
  하나의 (graph_run_id, base_import_id) 공유(materialize 가 강제:175). `candidate_bundle_hash` 는 T2 가
  쓰는 bundle_hash 와 정확히 일치해야 함(_candidate_sibling_parent 가 T3 에서 읽음).
- **materialize_phase_e_stage_i_siblings_v1(*, review_result, graph_parents)**(phase_e_handoff.py:327):
  len(parents)==len(decisions), (candidate_id,revision) tuple 순서 일치, 각 evidence ref 의 target/snapshot
  hash 가 parent 와 일치(:356). 모든 candidate 에 semantic+integrity record, **survivor_handoff 은
  `phase_e_handoff_eligible_v1` True 인 candidate 에만**(:373). 반환 `PhaseEStageISiblingMaterializationV1`.
- **phase_e_handoff_eligible_v1(envelope, decision, attestation)**(:758) = 최종 필터: 모든 parent hash 일치
  AND `disposition=="CRITIQUE_SURVIVOR"` AND `integrity_status=="VALID"`(:795). 예외 시 False.
- **Stage2SurvivorHandoffV1** 정의 = `contracts/stage_i_persistence.py:75`(binder :65); `_survivor_handoff`
  (phase_e_handoff.py:273)가 생성. `route_alternative_hashes`/`source_binding_hashes`/
  `evidence_binding_hashes` 는 min_length=1 → survivor 는 ≥1 route alt, ≥1 source binding, ≥1 evidence
  binding 필수. `stage2_eligibility` = 상수 "RUNTIME_REQUIRED".

### 4.3 Stage2CandidateView mappability (fixes M1)
모든 RETAIN claim 은 candidate-handoff.md 가 요구하는 `Stage2CandidateViewV1` 아티팩트를 정확히 resolve
해야 한다: frozen ordered route, runtime gap, same-run evidence, matching catalog/bundle, ≥1 완전·비절단
SNIPPET_LINES source binding; operation provenance 보존. 모두 resolve 못 하는 claim 은 **non-executable
거부**(reason code 기록) — 어댑터는 모든 RETAIN claim 이 실행 가능하다고 약속하지 않는다. image-좌표 검증은
Phase B 관심사.

### 4.4 Stage II web-app 검증 (Phase B — B-i loopback, 설계-only) (fixes H4) — 결정 3
runtime-agent-loop 를 그대로 재사용. sandbox 는 `--network=none` 유지(docker_program_backend.py:269 이
격리 network context 생성). **B-i 가 요구하는 loopback 경계를 명시한다**(현재 미구현):
- **(a) loopback 런처(신규)**: target 앱을 통제된 **단일 instance** 안 numeric loopback 에 start+bind 하는
  Host 런처. `create_host_prebound_connector` 가 bind 하는 바로 그 instance 여야 한다.
- **(b) endpoint 신원 증명**: Host 는 prebound endpoint 가 **그 정확한 통제 instance 에 속함**을 증명해야 한다.
  `HostPreboundConnectorV3`(runtime_v3_local_http.py:329)는 connect-callable 을 감쌀 뿐 namespace/sandbox
  membership 을 **증명하지 않는다** — 그 증명은 composing Host 의 별도 의무이자 review gate.
- **(c) 동일 loopback 도달**: target 과 각 실행 모드(ADAPTER_ACTION / EXPERIMENT_PROGRAM)가 같은 numeric
  loopback 에 도달함을 보장.
- **(d) fail-closed 수명주기 + 음성 격리 테스트**: readiness 전 공격 차단, teardown 보장, prebound 아닌
  route 는 실패(negative isolation). 비-prebound route 시도는 반드시 거부.
capture 는 기존 C3 authenticated 경로(`contracts.py:1613`, `execution.py:461-604`,
`semantic_boundary.py:524-616`). verdict 는 기존 `decide_runtime_verdict` 집합; Critique downgrade-only;
WSG append 는 `append_runtime_semantic_v2` + `graph_writeback.py:909`. **Phase B 는 Phase A 착지 후 별도
게이트로 구현**한다.

### 4.5 측정 (fixes H5)
실제 verdict 라벨 사용(`CONFIRMED_FINDING`/`VERIFIED_REACHABILITY`/… — "verified-REAL" 은 verdict 아님).
실행 전 불변 사전등록: target+version, vuln ID, reachability 규칙, claim↔vuln 매칭+adjudication,
verdict→positive 규칙, dedup/many-to-one, 독립 FP adjudication 근거, denominator, missingness
(INCONCLUSIVE/BLOCKED/unassessed 별도 집계). experiments README 에 PLANNED 행 + 정확한 commit revision.

## 5. 데이터 흐름 (Data flow)
sealed v7/v8 report → **핀+replay(§4.0a)** → RETAIN 조인·admission(§4.0) → host 검증·VALID 선별(§4.1a) →
claim→candidate 매핑(§4.1b) → mint(evidence refs → context → proposal → envelope, §4.1) →
`materialize_mission_semantic_review_result_v1` → **import_projection(T1) → prepare_shadow_round →
advance_shadow_role_step(delta: SOURCE/SINK nodes + evidence + OPEN nonblocking gap, edge 없음) → terminalize →
candidate_evidence_bundles INSERT(INCOMPLETE, raw) (T2)** → graph parents → `persist_phase_e_stage_i_siblings_v1`
(T3) → 영속 CRITIQUE_SURVIVOR + VALID attestation + `Stage2SurvivorHandoffV1` → Stage II
`read_current_runtime_candidate_material_v2` → runtime-agent-loop(Planner 공격 → Validation →
admission+approval → sandbox 실행 → authenticated capture → Evaluation/Critique) → Evidence Gate →
decide_runtime_verdict → WSG append/readback → 측정.

## 6. 보안 불변식 (Security invariants)
- survivor 권한은 오직 명시적 영속 CRITIQUE_SURVIVOR 결정 + 정확한 sealed parents 위 VALID host integrity
  attestation 에서만 온다; graph edge membership 에서 절대 아님(merge_wave_edges 는 pre-Critique Analysis
  edge 를 admit).
- agent 는 host path/Docker socket/raw shell/DB write 를 못 얻는다; 공격은 human approval + one-use handle
  의 격리 sandbox 안에서만; Host 는 exploit 를 스크립트하지 않는다.
- frozen Stage I candidate row·schema 바이트 불변; evaluation-mode runtime row 는 append 만.
- live web-app 실행(PyGoat/DVGA)은 사용자 명시 확인 필요; 기본 비활성.
- 핀 권한은 Label_Manifest_Scoring 등록 체인(결정 1)에서만 유도; 새 발급기 금지.

## 7. 에러 동작 (Error behavior)
typed producer reason code: `NOT_RETAIN`, `EXCLUDED_BY_FINAL_GATE`, `RUN_NOT_SUCCEEDED`,
`PARENT_HASH_MISMATCH`, `MISSING_PARENT`, `WRONG_RUN`, `UNRESOLVABLE_CANDIDATE_VIEW`,
`UNMAPPABLE_SEMANTICS`(§4.1b), `PIN_UNREGISTERED`/`REPLAY_FAILED`(§4.0a), `REPLAY_INTERRUPTED`(§8a),
`USAGE_UNREPRESENTABLE`(§4.2 M2),
`EXISTING_ROW_CONFLICT`, `INTEGRITY_NOT_VALID`. VALID 0개면 typed empty-batch(에러 아님). 어느 것도
survivor 를 만들지 않음. Stage II 는 기존 닫힌
terminal 집합 재사용(WIRE_INVALID, VALIDATION_REJECTED, POLICY_DENIED, APPROVAL_REQUIRED, EXECUTION_FAILED,
EVIDENCE_GATE_FAILED …). 어느 것도 의미 verdict 아님.

## 8. Persistence + 복구 (3 transactions) — 결정 2 (REVISED, (B) 경로)
grounded 트랜잭션 경계 (3개 분리, 외부 포괄 txn 없음). (B) 경로는 `freeze_candidate` 대신 실제 owner-loop
API 로 overlay 를 쓴 뒤 INCOMPLETE bundle 을 INSERT 한다.

- **T1 = `import_projection`**(sqlite_store.py:2732, `BEGIN IMMEDIATE`@2738) — real `WorkingGraphProjection`
  (fresh_graph 재사용) 로 snapshot/run/graph import. analysis_runs 는 `owner_started=0,generation=0,
  terminal_reason=NULL` 로 시작(:2779). run 당 2번째 IMPORTED graph 거부(:2751); (run_id,import_id) 재생은
  reconcile(:2743).
- **T2 = overlay 작성 + terminalize (VulnPy raw 선례 — r3 교정)**: 지원 쓰기 경로 2개는 모두 부적합하다 —
  `write_security_delta_readback`(:6988)은 **edge 1개 강제 + gap 금지**(:7004)라 reader 가 요구하는 OPEN gap 을
  못 쓰고, `advance_shadow_role_step`(:7102) shadow-loop 는 **seed transition**(:7158)·endpoint 별 delta-local
  **DEFINES_ROLE** node-evidence 링크(:6684)·nonempty frontier/terminal 조건 같은 live-loop 기계장치를 강제한다.
  이는 합성 overlay 1개에 과하다. 따라서 **출하된 VulnPy 선례(raw-insert)로 정렬**한다(= 사용자 택한 (B)의 가장
  충실한 실현; reader 가 요구하지 않는 링크/seed 를 쓰지 않는다):
  - raw guarded owner-start: `UPDATE analysis_runs SET owner_started=1 WHERE run_id=? AND owner_started=0 AND
    terminal_reason IS NULL`(agent_led_preparation.py:551). 영향 0행이면 interrupted → §8a(새 run).
  - raw INSERT overlay — reader 가 요구하는 **최소**만: SOURCE·SINK `security_nodes`(evidence_refs_json 이 이
    candidate 의 support evidence 교집합), `security_evidence`(citation 좌표), OPEN·`blocks_candidate=0`·
    `node_id∈{SOURCE,SINK}` 인 `analysis_gaps` 1개(agent_led_preparation.py:575/615/622 패턴). **edge·
    node_evidence 링크 없음**(V2 reader 불요 — VulnPy 가 그것 없이 survivor 도달로 증명).
  - raw guarded terminalize: `UPDATE analysis_runs SET owner_started=1, generation=1, terminal_reason='NO_PROGRESS'
    WHERE run_id=?`(agent_led_preparation.py:627). (guard_owner_metadata 는 0→1 start, 1·NULL→terminal·gen1
    두 전이만 허용:529.) overlay 를 못 만들면 fail-closed(survivor 없음).
  - 이어서 `candidate_evidence_bundles` **raw INSERT**: disposition `INCOMPLETE`, `bundle_hash` 는
    `issue_phase_e_graph_candidate_parent_v1` 의 `candidate_bundle_hash` 와 **정확히 일치**(T3
    `_candidate_sibling_parent`:3917 read-back). freeze_candidate 는 호출하지 않는다(§4.4/결정 2).
  - **V2 reader 요구(grounded, sqlite_store.py:4931-5132):** candidate 의 `supporting_evidence_ref_ids` 와
    `evidence_refs_json` 이 교차하는 security_nodes 중 role SOURCE 1개·SINK 1개(**정확히 1+1**:5065), 그
    endpoint 에 붙은 OPEN·blocks_candidate=0 gap ≥1(:5067). **edge 불요.** 위 raw overlay 가 정확히 충족.
  - **멀티-candidate 충돌 가드(H3):** reader 의 SOURCE/SINK 검사는 SQL 에서 candidate scope 가 아니라 evidence
    교집합으로만 필터(:5046-5058)되므로, 두 candidate 가 evidence_ref 나 endpoint node 를 공유하면 1+1 이 깨져
    `CONFLICT "current runtime endpoints"`(:5065). 어댑터는 **candidate 당 support evidence·SOURCE/SINK node 를
    전역 disjoint** 하게 발급하고, 각 candidate 의 support evidence 가 자신의 **두 endpoint 모두**와 교차하도록
    보장한다(아니면 1+1 불성립). 불가하면 run 당 candidate 1개로 처리. 테스트: 공유-evidence 충돌.
- **T3 = `append_stage_i_siblings_v1`**(sqlite_store.py:4017, `BEGIN IMMEDIATE`@4055, 단일 COMMIT@4345) —
  `persist_phase_e_stage_i_siblings_v1`(:7424)이 materialize 후 호출하는 얇은 브리지. semantic→integrity→
  survivor-handoff 를 한 txn 에 atomic. `_candidate_sibling_parent`(:3917)가 T1+T2 산출을 read-back →
  **T1·T2 가 T3 전에 commit·IMPORTED 되어 있어야 함**(아니면 NOT_FOUND). 멱등 primitive
  `_insert_or_verify_stage_i_sibling`(:3991): 기존행 내용 일치면 no-write, 불일치면 `CONFLICT "<table>
  parent/content"`(silent overwrite 없음). handoff loop 는 저장된 semantic disposition=="CRITIQUE_SURVIVOR"
  + integrity_status=="VALID" 재강제(:4243).

### 8a. 복구 규약 + interrupted-owner 정책 (fixes H3)
owner-metadata 상태기계(sqlite_store.py:233-250, trigger `guard_owner_metadata`:529)는 **딱 두 전이만** 허용:
start(`owner_started 0→1`, terminal_reason NULL 유지), terminalize(`owner_started=1 ∧ terminal_reason NULL
→ terminal_reason NOT NULL ∧ generation=1`). generation 은 0→1 한 번, terminalize 와 분리 불가, un-terminalize
없음.

**핵심 제약(H3):** owner_started=1 인데 terminal_reason 이 NULL 인 run(= 중단된 owner-loop)은 재개하면 안 된다
— raw guarded start `UPDATE ... WHERE owner_started=0 AND terminal_reason IS NULL`(agent_led_preparation.py:551)
가 그런 run 에 0행을 반환하고, 지원 shadow 경로라면 `prepare_shadow_round` 가 `CONFLICT`(:6587)로 거부한다.
따라서 "T1 부터 재실행"은 일반 복구 보장이 **아니다**.

어댑터 복구 규약:
- 순서 고정: T1 → T2(overlay+terminalize) → (per-candidate bundle INSERT) → T3.
- **crash before owner-start**(T1 만 commit): run 을 terminalize 하지 못함 → 해당 run_id 는 재사용하지 않고
  **새 run_id 로 재시작**(T1 재-import). 부분 import 는 (run_id,import_id) reconcile 로 흡수.
- **crash after owner-start, before terminalize**(interrupted owner): 그 run 은 재개 불가(:6587) →
  `REPLAY_INTERRUPTED` 로 감지하고 **새 run_id 로 재시작**. 절대 owner_started 를 강제로 되돌리지 않는다.
- **crash after terminalize, before T3**: owner-loop 는 terminal(멱등 재진입 안전), bundle INSERT·T3 는
  insert-or-verify 멱등 → **같은 run 에서 재실행**하면 동일 레코드(byte-stable). 내용 불일치는 `CONFLICT`/
  `EXISTING_ROW_CONFLICT` 로 fail-closed.
- T3 는 모든 bundle INSERT commit 확인 뒤에만 호출.
crash 테스트: before owner-start / after start before terminal / between candidate freezes / before T3
(§9 참조).

## 9. 테스트 시나리오 (오프라인/synthetic 우선)
- Producer: RETAIN→survivor happy path(INCOMPLETE disposition); non-RETAIN 거부; excluded-by-final-gate
  거부; run-not-SUCCEEDED 거부; parent-hash tamper 거부; wrong-run 거부; byte-stable 멱등 재실행; existing-row
  충돌 typed; survivor 는 graph membership 에서 유도 불가; unmappable-candidate-view / `UNMAPPABLE_SEMANTICS`
  거부; attestation VALID 는 exact-parent match 에서만.
- 핀+replay(§4.0a): custody 에서 핀 resolve 안 되면 `PIN_UNREGISTERED`; report_hash 불일치 `REPORT_PIN_MISMATCH`;
  revision 불일치 `REVISION_MISMATCH`; self-consistent 치환 아티팩트는 replay 로 거부.
- 매핑(§4.1b): rationale/route-step/guard/evidence-role/profile 변형 시 handoff_hash 변화 또는 거부(= rename
  아님 증명); class→impact/profile/reason 매핑 부재 또는 terminal ordered-step<2 시 `UNMAPPABLE_SEMANTICS`.
- 멀티-candidate(§8 T2): evidence/endpoint 공유 2 candidate → V2 reader `CONFLICT`; 어댑터의 disjoint 발급이
  충돌을 막는지(= 공유-evidence 충돌 케이스가 통과).
- M1: 비-VALID candidate 는 envelope 구성 전 드롭(`INTEGRITY_NOT_VALID`); 전부 드롭 시 typed empty-batch.
- usage(§4.2 M2): 알려진 ledger 합만 집계; unknown-usage 포함 시 `USAGE_UNREPRESENTABLE` fail-closed.
- 복구/owner-loop(§8a, crash 테스트): before owner-start → 새 run; interrupted owner(started/terminal NULL)
  → `REPLAY_INTERRUPTED` + 새 run(재개 거부 :6587 확인); after terminalize before T3 → 같은 run 멱등 재실행;
  between candidate freezes → 멱등.
- Stage II(Phase B): synthetic Dockerized web-app(known-vuln 1 + safe 1); Planner HTTP 공격 →
  authenticated capture → Evaluation CONFIRMED (Evidence Gate 게이트); safe endpoint → NOT_TRIGGERED;
  approval/one-use-handle/isolation 강제; WSG append/readback.
- Composition: survivor → Stage II → verdict → WSG end-to-end (synthetic target, live provider/Docker 없음).
- 측정: recall/precision numerator/denominator; INCONCLUSIVE/BLOCKED 별도 집계.
모두 fakes/fixtures, Docker/provider 없음(Phase A). Phase B 는 명시 게이트된 로컬 Docker smoke 분리.

## 10. 완료 기준 (Completion)
- **Phase A**: 어댑터가 sealed v7/v8 fixture 로부터 valid survivor + handoff 영속; 오프라인 테스트 green;
  source-review 스펙+plan amend, Stage II survivor-handoff amend cross-link; 두 living 문서 + work item +
  structure 문서 갱신; Codex APPROVE; lint + `git diff --check` clean. commit + push.
- **Phase B**: synthetic web-app candidate end-to-end 오프라인 검증; H3 topology=B-i 구현; 명시 게이트 Docker
  smoke; live held-out 실행은 사용자 명시 확인에만.

## 11. 배치 (Placement)
- Phase A producer 스펙은 **source-review** 상세 스펙 + plan 을 amend(producer 는 Stage I scope),
  Stage II survivor-handoff amend 와 cross-link.
- Phase B 는 H3 topology 결정(B-i 확정) 후 `stage-ii-runtime-poc/`(README + docker-sandbox-backend.md +
  evidence-and-verdict.md) amend.
- 본 파일은 신규 독립 유닛의 상세 스펙(contract authority). 통합 명세서에 유닛명·책임·상태·링크·개발순서 등록.

## Amendment — 2026-11-08: intra-function route + unsourceable guard (Codex impl re-review r2)

구현 리뷰 r2가 §4.1b 매핑이 실제 sealed 데이터와 만나는 지점 두 곳을 정교화해야 함을 밝혔다. 두 변경 모두
sealed 레코드가 실제로 제공하는 것에 근거한 정직한 계약 정교화다.

- **Intra-function route(§4.1b step_codes).** v7/v8은 evidence-path hop 테이블이 없고, 경로는 plan의
  `SourceReviewV4Terminal`(entry/hops/site_ids)로 표현된다. source 와 sink 가 **같은 함수**일 때 terminal 의
  `hops` 는 비어 있다(실 PyGoat 예시가 이 패턴). 이 경우 route 의 2개 ordered step 은 **서로 다른 두 code
  location** — source 표현식 지점(terminal.entry callable)과 sink 지점(finding.site_id) — 으로 정의한다
  (callable-쌍 hop 이 아니라 endpoint-쌍). inter-function(hops 존재)은 종전대로 hop callable 체인을 쓴다.
  두 endpoint 가 동일하면 `UNMAPPABLE_SEMANTICS`.

- **guard_assessment_code 미소싱 → UNCERTAIN.** sealed v7/v8 레코드에는 per-claim guard/sanitizer 평가 필드가
  **없다**(edge kind 에 GUARDS 없음; guard 는 프롬프트 텍스트에만 존재). 따라서 guard_assessment_code 는
  소싱 불가다. RETAIN 을 "MISSING"(guard 부재 주장)으로 추론하는 것은 근거가 없으므로 금지하고, **"UNCERTAIN"**
  (불확실성 보존)으로 기록한다. "MISSING" 은 sealed 레코드가 guard 부재를 실제로 증빙할 때만 쓴다(현재 그런
  필드 없음 → 항상 UNCERTAIN).

## Amendment — 2026-11-08: replay bundle plan shape (real-data integration)

실 sealed PyGoat run으로 어댑터를 end-to-end 구동하며 `verify_source_review_v7_batch_report`의 반환 shape가
§4.0a에서 암시한 것과 다름을 확인했다(grounded, source_review_v7_batch.py:1848):

- `report`와 `phase0`는 파싱된 계약 객체다(`SourceReviewV7BatchReportV1`, `SourceReviewV4Phase0V1`).
- 그러나 `final_plan = execution.states[-1].plan`과 `wave_plans = [row.plan for row in states]`는 **raw dict**
  이다(`state.plan`은 dict 리터럴이고, strict v4 계약은 그 안의 JSON list를 tuple로 거부하므로 `model_validate`로
  객체화되지 않는다). 따라서 `final_plan["terminals"]`의 각 terminal과 그 `hops`도 raw dict다.

규약: resolver는 terminal/hop을 **dict·객체 양쪽**으로 받아야 한다(속성 접근 가정 금지). 어댑터는 attr-or-item
접근자(`resolver._get`)로 `callable_id`/`entry`/`hops`/hop `source`/`target`을 읽는다. `phase0.sites`/`vocabulary`는
파싱 객체로 유지되므로 속성 접근 그대로다. 이는 계약 변경이 아니라 replay 번들의 실제 shape에 대한 정직한 정교화다.

## Amendment — 2026-11-08: synthesis usage (Codex impl re-review r2, H8)

§4.2 는 usage 를 sealed ledger 에서 유도하거나 표현 불가 시 `USAGE_UNREPRESENTABLE` 로 fail-close 하라고 했다.
그러나 어댑터는 **mission review 를 실행하지 않는다** — 이미 sealed 된 source-review finding 에서 survivor 를
*합성*한다. 따라서 어댑터 경로의 진실한 mission-review usage 는 **0** 이다(analysis/critique/tool/token 모두 0).
`MissionSemanticObservedUsageV1`(analysis=1/critique=1 강제)은 일어나지 않은 관측을 날조하므로 금지하고,
`MissionReviewUsage` 전부 0(`usage.py` `synthesis_usage()`)을 기본으로 쓴다. source-review run 자체의 토큰
비용은 **별도 실험 회계**(per-wave token 기록, 통합 명세 실험 규칙)이며, `MissionReviewUsage` 의 token 필드
상한(98,304)은 전체 run 을 담을 수 없으므로 여기 접어 넣는 것은 오히려 부정직하다. caller 가 usage 를 명시
제공하면 그 값이 쓰이되(계약 검증은 통과해야 함), 기본·권장값은 synthesis_usage() 다.

## Amendment — 2026-11-08: per-scope admission gate (integration test on real PyGoat run)

실-아티팩트 통합 테스트가 밝힌 사실: 실제 luna-medium source-review run 은 보통 aggregate
`status == INCOMPLETE`(stop_reason `NO_NEW_VERIFIED_EDGE`)로 끝난다 — 무관한 한 배치가 NO_PROGRESS 에
도달하기 때문. 그러나 **선택된(final_waves) scope 들은 개별로 SUCCEEDED** 하고 retained claim 을 낸다.
§4.0 의 원래 admission 게이트(aggregate `status == SUCCEEDED` 요구)는 이런 run 전체를 거부하여 실 held-out
run 에서 survivor 를 0개 생성한다(어댑터 사실상 사용 불가).

**개정(§4.0 admission):** admission 은 aggregate run status 를 하드-게이트하지 않는다. 대신 각 **선택된
scope 의 자체 `status == "SUCCEEDED"`** 일 때만 그 scope 의 RETAIN·비-excluded claim 을 admit 한다. per-scope
게이트는 aggregate 게이트보다 **엄격히 더 정밀**하며 여전히 **fail-closed** 다: 성공하지 못한 선택 scope 는
survivor 를 기여하지 않고, 성공한 선택 scope 가 하나도 없으면 아무것도 admit 하지 않는다. aggregate status 가
계약 범위(SUCCEEDED/INCOMPLETE) 밖이면 여전히 `RUN_NOT_SUCCEEDED` 로 fail-closed. 통합 검증: 실 PyGoat v7
run(INCOMPLETE) → 52 admitted / 13 survivor(런타임 지원 클래스) / 39 drop(미지원 클래스), 13 Stage2SurvivorHandoffV1
영속. integrity 의 per-candidate run-gate 는 admission 이 per-scope SUCCEEDED 를 보장하므로 성립한다.

## Amendment — 2026-11-09: three-verdict taxonomy and method-applicability conditions

Scope addition (verdict semantics). A dynamic-verification verdict for a survivor is one of three
values, not two. "NOT_CONFIRMED" is split because a failed black-box attack conflates two disjoint
meanings that must never be merged into "not a vulnerability":

- `CONFIRMED` — an attack produced an attack-induced observable (reflected active markup, an
  extracted secret/file line, or a code-execution side effect such as a marker file created by the
  app). Strong positive evidence of exploitability.
- `REFUTED` — the attack surface IS observable AND a representative set of class-appropriate
  payloads failed to produce the effect (e.g. every XSS breakout was HTML-escaped). Only here may a
  Stage I finding be treated as a dynamic false positive. Requires that the test had the power to
  observe success.
- `UNOBSERVABLE` — the sink executes with attacker input but exposes no black-box observable
  (the view discards the sink result; the sink is a read with no output; the request is mocked or
  blocked). The dynamic result carries zero information: the finding is neither confirmed nor
  refuted. It MUST NOT be scored as a false positive and MUST NOT be dropped.

Method-applicability conditions (which evidence settles a survivor):

- Static alone is sufficient to assert a vulnerability when the dataflow is clean: attacker input
  reaches an unconditionally dangerous sink (e.g. `os.system`, `eval`/`exec`, `pickle.loads`,
  `yaml.load`) with no sanitizer on the path and a feasible runtime path. Dynamic confirmation is
  demonstration, not a precondition, for this class.
- Dynamic black-box confirmation is required to resolve AMBIGUOUS dataflow — a path whose runtime
  feasibility or sanitizer effectiveness static cannot settle — AND only applies when the sink's
  effect is observable in the response/side effect.
- The intersection (ambiguous dataflow AND unobservable sink) is resolvable by neither static alone
  nor black-box dynamic alone; it requires host instrumentation (IAST/taint: observe sink reach with
  the static dataflow context). `UNOBSERVABLE` survivors in this intersection are routed to
  instrumentation or static high-confidence adjudication, never silently closed.

Consequence for scoring: a held-out dynamic recall/precision computed only from CONFIRMED/REFUTED
is defined over the OBSERVABLE subset of survivors; UNOBSERVABLE survivors are reported as a separate
count and excluded from the black-box denominator, not counted as misses or false positives.

## Amendment — 2026-11-09: instrumentation path resolves UNOBSERVABLE (IAST)

Scope addition (fourth verdict). `UNOBSERVABLE` is a "not yet instrumented" state, not an
unresolvable one. A fourth verdict resolves it:

- `CONFIRMED_BY_INSTRUMENTATION` — a lightweight in-container IAST probe (dangerous sink functions
  hooked before the app boots) records that attacker-tainted input (a marker) reached the dangerous
  sink at runtime, without relying on any HTTP-observable response. A benign baseline (no marker)
  must reach the sink WITHOUT the marker, so marker-at-sink is attack-induced. Epistemically this
  proves runtime REACH of the dangerous sink by tainted input — stronger than static (runtime
  reach confirmed) and weaker than a black-box effect demonstration (the downstream effect is not
  shown); for an unconditionally dangerous sink, tainted runtime reach equals exploitable.

Safety contract for the probe: outbound and execution sinks (urlopen, os.system, subprocess,
pickle.load/loads) are recorded then NEUTRALIZED (not performed); `builtins.exec`/`eval` are NOT
hooked because Python's import machinery runs module bodies through them. Data-read sinks
(sqlite execute, open, xml parsers) are recorded and passed through (contained under network=none;
the app discards their result anyway).

Method-applicability update: the ambiguous-AND-unobservable intersection is resolved by this
instrumentation path. Scoring: runtime-confirmed survivors are the union of CONFIRMED (black-box
effect) and CONFIRMED_BY_INSTRUMENTATION (tainted sink reach); these two evidence kinds are reported
as separate counts, never merged, because they establish different propositions (effect vs reach).
Empirical demonstration: VulnPy Stage II = 4/8 black-box CONFIRMED + 4/4 blind
CONFIRMED_BY_INSTRUMENTATION = 8/8 runtime-confirmed
(`results/vulnpy/vulnpy-static-source-review-v8-luna-medium-20261106-r1/stage-ii-instrumentation-20261109-r1/`).
