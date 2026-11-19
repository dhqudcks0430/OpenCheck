# Agent-Judgment 확정 + LLM-Wiki Self-Evolution — 상세 설계 명세

## 1. 문서 지위

| 항목 | 값 |
| --- | --- |
| 개발 단위 | `Agent-Judgment Confirmation + LLM-Wiki Self-Evolution` (신규 독립 단위) |
| 위험도 | HIGH — Stage II 확정 권위(Agent authority) 재배치, 신규 public 계약, 제품 데이터(④ recipe)에 대한 쓰기 경로 |
| 상태 | `SPEC_DRAFT` r4 — 코드 0. 독립 Codex 설계 리뷰 r1(Critical 1·High 6·Medium 2)·r2 재리뷰(Critical 1·High 4)·r3 재리뷰(잔존 High 1) 반영본, 재리뷰 대기. §11 DECISION은 owner-RESOLVED 또는 DEFERRED |
| 작업 기록 | [agent-judgment-self-evolution](../../development/work-items/agent-judgment-self-evolution.md) |
| 근거 결정 | 2026-11-14 owner 재결정(확정 = agent-judgment 중심, 그래프가 FP 관리 — 2026-11-15 owner 명확화로 대체: FP는 동적 실험, 그래프는 컨텍스트, ② 오라클 DORMANT, self-evolution 포함, 기억 기질 = LLM Wiki). 통합 명세서 §2 ② 행·§2.1, 현재 구현 상태 §5.8 ② 행에 반영돼 있다 |
| 선행 | ① [Provenance Type System](provenance.md), ② [Confirmation Oracle](../../references/stage2-legacy/confirmation-oracle/detailed-spec.md)(DORMANT), ④ [Threat Model Two-Layer](../02-threat-models.md), ⑤ [Joern CPG Substrate](cpg-substrate.md), [Experiment Registry](experiment-registry.md) — 모두 구현·머지됨 |
| 후행 | Phase 2 구조 WI(02/05/06/09). 활성 라벨 전환(§11 D-10, DEFERRED) |

### 1.1 domain 선택 근거 — `platform`

- Part A는 Stage II 최종 확정 권위(누가 verdict를 발급하는가)와 루프 오케스트레이션을 바꾼다. Stage II 권위 계약은 이미
  `platform`이 소유한다([Stage II Runtime PoC](../../references/stage2-legacy/runtime-poc/README.md), ②, held-out 동적검증).
- Part B는 런타임이 소비하는 제품 데이터(④ recipe)에 쓰기 제안 경로를 만들고 Stage II 궤적을 입력으로 쓴다. 순수 개발
  하네스(`development`, 예: 실험 레지스트리)가 아니다. `llm`은 모델 gateway·prompt·pass loop(LLM-n) 단위용이라 맞지 않는다.
- 신규 단위인 이유(amend 아님): ②의 범위는 "오라클이 라벨을 소유"하는 계약이고, 이 단위는 그 권위를 judge로 옮기며
  ②는 수정 없이 DORMANT로 보존한다. self-evolution은 어느 기존 명세의 범위에도 없다.

## 2. 목적

1. **Part A — Agent-Judgment 확정 계약.** Stage II 최종 verdict(`CONFIRMED / REFUTED / INCONCLUSIVE / UNOBSERVABLE`)를
   Evaluation(judge) 에이전트가 발급하되, **모든 verdict**는 (후보, attempt, 취약점 클래스, 관측 효과)를 ① 등급 그래프 사실에
   결속하는 **구조화 필수근거**(§5.1)를 요구하고 호스트가 그 결속을 결정론적으로 검증(§6.3)하며, `CONFIRMED`·`REFUTED`는
   Critique까지 통과해야만 성립한다. 단 `UNOBSERVABLE`은 호스트 발급 `CLASS_POLICY` 근거(§6.3 GB (b), 클래스 수준) 또는 유효
   `NO_CHANNEL_AT_SINK` 링크(attempt 수준)로 성립하며, 클래스 수준이면 judge `basis` 링크의 유효성과 무관하다. `CONFIRMED`는 source→sink 경로 전체가 OBSERVED 등급 flow 연쇄이고 관측 효과가 그 sink·그 주입에 인과 결속돼야 한다.
   유효한 호스트 검증 근거가 하나도 없으면(유효 등급 링크 0 ∧ `UNOBSERVABLE` class-policy 근거도 없음) `INCONCLUSIVE`를 포함한 **어떤 verdict도 발급하지 않고** 판정 없음 경계상태로
   종결한다(§6.3 우선순위 3). 자유서술 근거는 verdict 성립 요건이 아니다. FP 통제 기전은 오라클이 아니라 그래프다. ② 오라클은 계측 가능
   클래스에서만 선택적으로 참조하는 고보증 신호로 재배치한다(기본 DORMANT).
2. **Part B — LLM-Wiki Self-Evolution.** 독립 상위 추론 모델(Consolidator)이 dev 계보의 실행 궤적에서 교훈을 정제해 기존
   LLM Wiki(④ recipes + `PITFALLS.md` + 실험 레지스트리)에 **제안**한다. 제안은 `agent_proposed`로 격리되고, 호스트 결정론
   게이트(dev 회귀 근거 포함)와 owner 승인 PR 머지(검증된 diff에 결속)를 통과해야만 권위 Wiki로 승격된다. dev 계보에서만
   학습하고 held-out은 계보·식별·사전등록 manifest로 동결한다.

## 3. 범위

### 3.1 포함

- Part A: `JudgeEvidenceLinkV1`(구조화 근거), `JudgeAssessmentV1`(judge 출력), `JudgedFinalVerdictV1`(최종 기록), 호스트
  신뢰 사실 저장소 결속 계약(`GraphFactRecordV1`·호스트 class-policy 레코드, §6.2), 호스트 발급 주입 레코드와 경로·인과 결속(§5.1),
  인용 게이트 `admit_judgment()`의 결정론 규칙과 우선순위(§6.3),
  judge 경로 loop signal, ② 선택 참조(`oracle_corroboration`)와 증거 강도 표기.
- Part A: ② DORMANT 명문화 — ② 코드·스키마·명세 불변, 활성 경로는 `decide()`를 기본 호출하지 않음.
- Part B: `TrajectoryBundleV1`(입력)·dev-허용 Wiki 뷰(§5.5), `WikiProposalV1`(출력) 3종(`PITFALL_ADD`, `RECIPE_PATCH`,
  `REGISTRY_LESSON_LINK`), 격리 저장 위치, 결정론 사전 게이트·dev 회귀 근거·보류 규칙, 승격 결속(§5.8), 대상 분할·계보
  파일 계약(§5.9, `ever_dev` 일방통행 포함), held-out 사전등록 평가 manifest와 독립 disclosure 기록(§5.10).
- 두 Part의 오프라인 테스트 시나리오(§9)와 완료 기준(§10).

### 3.2 제외

- 코드·테스트 작성(이 문서는 명세만). 구현 계획은 이 명세 승인 후 `docs/design/self-evolution/`.
- ② `confirmation_oracle` 패키지·스키마·명세 수정, ① enum/권한 행렬·stamp 구현 수정(§11 D-1·D-8), ④ loader·compiler 수정, ⑤ 수정.
  (§6.2 결속은 ① stamp를 **바꾸지 않고** 이 단위의 호스트 저장소가 감싼다.)
- 레거시 `RuntimeFinalVerdictV2`(3 label)·`decide_runtime_verdict`(V1) 경로 변경. 둘 다 불변 유지.
- 활성 라벨을 `JudgedFinalVerdictV1`로 전환하는 결정(§11 D-10, DEFERRED). 이 단위는 계약과 opt-in 경로까지만.
- 벡터 DB·embedding 검색·불투명 기억. 런타임 에이전트 prompt에 Wiki 교훈을 주입하는 retrieval(§11 D-7).
- 심각도·업무 맥락 판정(사람 몫, PITFALLS 역할분할-2). 라이브 provider 호출을 요구하는 테스트.
- 프로세스 경계 밖 stamp 위조 방어(① §8.1과 같은 잔여, 로드맵). 대상 코드의 **부분 복사·변형 파생본**의 자동 탐지(§5.9 잔여).
- GitHub 브랜치 보호·CODEOWNERS 등 저장소 외부 설정 적용(owner 작업; 이 명세는 요구사항만 정한다).

## 4. 현재 → 목표 갭

| 영역 | 현재 (코드 기준) | 목표 |
| --- | --- | --- |
| 활성 확정 | `combine_runtime_final_verdict_v2`(`stage_ii/verdict.py`): Evaluation `RuntimeSemanticAssessmentV1.assessment` ∈ {CONFIRM, REFUTE} + Host 인증 관측 인용(`AuthenticatedObservationRefV1`) + Critique `KEEP` → 3 label. 사실상 agent-judgment지만 `UNOBSERVABLE` 없음, 정적 그래프 사실 인용·등급 규칙 없음 | 4-verdict judge + (후보·attempt·클래스·효과)↔등급 사실 구조화 결속 + 모든 verdict 근거 요구 + 오라클 선택 참조 + `review_disposition`(`JudgedFinalVerdictV1`, additive) |
| ② 오라클 | 구현·머지(PR #12), `RuntimeFinalVerdictV3`에서 라벨 소유(I1). 리빙문서는 DORMANT 표기만, 명세 계약은 없음 | DORMANT 명문화: 기본 비호출, 켜면 계측 가능 클래스에서 corroboration 신호만. I1은 ② 경로 내부에서만 유효 |
| FP·허위안전 통제 | 인용 존재·현재 attempt 귀속만 검사(V2) | + 사실 저장소 결속(fact_id·content_hash·issuance_path), load-bearing 등급 `OBSERVED/CONFIRMED`만(전 verdict), 관계↔사실 역할↔호스트 유도 효과 일치, CONFIRMED는 source→sink 경로 전체가 OBSERVED 등급 `FLOW_EDGE` 연쇄 + 효과가 그 sink locus·그 주입 토큰에 인과 결속 + 입력의 source 도달 관측, REFUTED는 후보 witness의 모든 sink에 활성 채널 무효과 근거, 클래스 관측성은 호스트 발급 class-policy 근거 |
| ① stamp 결속 | `ProvenanceStampV1`은 `{grade, issued_by}`만 인증하고 어떤 사실에도 결속되지 않음(① 의도된 범위) | 이 단위의 호스트 저장소가 stamp를 불변 (fact_id, content_hash, issuance_path)에 결속, 재부착·복사·형식 모방 거부 |
| 교훈 축적 | 사람이 `PITFALLS.md`·레지스트리 `lessons:`를 수기 작성. 자동 반성 단계 없음 | Consolidator가 dev 계보 궤적→구조화 제안을 격리 위치에 생성, 결정론 게이트 + owner 승인 머지(diff 결속·재검증)로 승격 |
| recipe 변경 | 사람 커밋만(④ I2: LLM은 diff 제안만) | ④ I2를 지키는 제안 형식·검증(④ validator dry-run)·영향 분류(WIDENING/NARROWING/ADVISORY)·직결 사례+반례·dev 회귀 근거·미측정 보류 |
| held-out 규율 | 사람 규율(AGENTS.md, 메모리 `no-vulnpy-overfitting`, PITFALLS 일반화-1·2), 분석 대상 README의 역할 표기 | origin·revision·tree digest·계보·불변 분할이력으로 식별 + 모델 입력 전체 오염 검사 + corpus 첫 접근 전 사전등록 manifest·독립 disclosure 기록 + `ever_dev` 대상의 held-out 재편입 영구 금지로 구조 강제 |
| PITFALLS 정합 | 확정-1·4·5, 정적발견-3, 증거등급-1·2, 역할분할-3이 "오라클만 확정 / Evaluation advisory"를 기술 | 현 권위와 정합하도록 주석·확정-7 신설(§11 D-4, 코디네이터 소유) |

## 5. 입출력 계약

필드명은 예시적 계약이며 **역할이 불변식**이다(구현 계획이 기존 `Stage2WireModel` 관례에 맞춰 확정). 모든 모델은 frozen,
`extra="forbid"`, 길이 상한을 가진다. 닫힌 enum 값 추가는 이 명세 amendment로만 한다.

### 5.1 Part A — `JudgeEvidenceLinkV1` (구조화 필수근거, load-bearing)

verdict를 떠받치는 근거는 자유서술이 아니라 이 구조화 링크의 집합이다. 링크 하나는 "이 관측이 이 등급 사실 위에서 이 효과를
보였다"는 관계를 선언하며, 호스트가 §6.3에서 전 항목을 재계산·대조한다.

| 필드 | 타입 | 의미 |
| --- | --- | --- |
| `relation` | `INPUT_AT_SOURCE \| EFFECT_AT_SINK \| NO_EFFECT_AT_SINK \| NO_CHANNEL_AT_SINK \| ATTEMPT_UNRESOLVED` | 관측↔사실 관계(아래 표) |
| `fact_ref` | `{fact_id: Identifier, content_hash: CanonicalHash}` | 후보 증거 서브그래프의 사실. **항상 필수** |
| `observation_ref` | `AuthenticatedObservationRefV1 \| None` | 현재 attempt의 Host 인증 관측. `INPUT_AT_SOURCE`·`EFFECT_AT_SINK`·`NO_EFFECT_AT_SINK`는 요구(누락은 스키마가 아니라 §6.3 E3 실패), `NO_CHANNEL_AT_SINK`·`ATTEMPT_UNRESOLVED`는 `None` 허용 |
| `claimed_effect` | `INPUT_REACHED \| EFFECT_PRESENT \| EFFECT_ABSENT \| NO_CHANNEL \| AMBIGUOUS` | judge가 주장하는 관측 효과. 호스트 유도값(§6.3 E3)과 **정확히 일치**해야 함 |
| `injection_ref` | `Identifier \| None` | **효과↔주입 인과 결속.** 검증된 계획의 주입 레코드 id(아래). `INPUT_AT_SOURCE`·`EFFECT_AT_SINK`·`NO_EFFECT_AT_SINK`는 요구(누락은 E3 실패), 그 외는 `None`이어야 함 |
| `path_refs` | `tuple[{fact_id, content_hash}, ...]` 0..64, **순서 보존**(정렬하지 않음 — 순서가 경로) | **연결성 필수 사실(path edge).** `EFFECT_AT_SINK`는 ≥1 요구: 같은 `injection_ref`의 `INPUT_AT_SOURCE` source 사실에서 이 sink 사실까지 이어지는 `FLOW_EDGE` 사실 연쇄. 다른 관계는 빈 tuple이어야 함 |

**주입 레코드(호스트 발급).** Validation 게이트가 계획을 승인할 때 호스트가 주입마다 `{injection_id, source_fact_id, correlation_token}`을
발급해 그 attempt 계획에 고정한다. `correlation_token`은 호스트 생성 nonce이며 모델이 정하지 않는다. Execution 증명의 source 도달·sink
효과 레코드는 센서가 포착한 토큰과 코드 위치(`locus`: 파일·라인·심볼)를 구조화 필드로 가진다.

| `relation` | 요구 사실 역할(`fact_role`, 호스트 부여) | 요구 호스트 유도 효과 |
| --- | --- | --- |
| `INPUT_AT_SOURCE` | `SOURCE` — `injection_ref` 주입 레코드의 `source_fact_id`가 이 사실 | `INPUT_REACHED` — 그 attempt 증명에 **source 도달 레코드**가 있고, 그 `locus`가 이 SOURCE 사실의 locus와 같고 토큰이 그 주입의 `correlation_token`과 같음. 요청 전송·실행 기록만 있으면 `INPUT_NOT_OBSERVED`(불일치) |
| `EFFECT_AT_SINK` | `SINK` (후보 witness의 sink) | `EFFECT_PRESENT` — 효과 레코드의 `locus`가 **이 SINK 사실의 locus**와 같고 토큰이 `injection_ref` 주입의 토큰과 같음. 위치나 토큰이 없거나 다른 효과(같은 attempt의 다른 sink·다른 요청·응답 마커·OOB 등 위치 없는 채널)는 `EFFECT_UNATTRIBUTED`(불일치) |
| `NO_EFFECT_AT_SINK` | `SINK` | `EFFECT_ABSENT` — 해당 sink locus의 관측 채널이 그 attempt에서 **활성**이었고 `injection_ref` 토큰을 가진 그 locus의 효과 레코드가 없음. 토큰 없는 같은 locus 레코드가 있으면 `EFFECT_UNATTRIBUTED`(부재로 세지 않음) |
| `NO_CHANNEL_AT_SINK` | `SINK` | `NO_CHANNEL` — 호스트 실행 기록이 그 attempt에서 그 sink 채널 비계측·격리 밖 효과를 기록(attempt 수준). 클래스 수준 미계측은 링크가 아니라 호스트 class-policy 근거(§6.2)가 진다 |
| `ATTEMPT_UNRESOLVED` | `SOURCE` 또는 `SINK` | 효과 제약 없음(`AMBIGUOUS` 포함). `INCONCLUSIVE` 근거 전용이며 사실 등급 요건(E2)은 동일하게 적용 |

**경로 연결성(path) 검사.** 호스트는 judge가 인용한 `path_refs`를 **구조 대조만** 한다(그래프 탐색·도달성 판정 아님, §1.4-5):
모든 항목이 `fact_role=FLOW_EDGE`이고 E1·E2를 통과하며, 첫 edge의 `from_node` = source 사실 노드, 각 edge의 `to_node` = 다음 edge의
`from_node`, 마지막 edge의 `to_node` = sink 사실 노드여야 한다(노드 값은 저장소 레코드 `content`의 구조화 필드). 한 edge라도
`AGENT_PROPOSED`·`INFERRED`·미발급이면 경로가 성립하지 않는다 — **미등급 bridge로 간극을 이을 수 없고**, `context_refs`에 둔 bridge는
경로를 채우지 않는다. source와 sink가 같은 호출 지점이어도 ⑤ 투영의 인자 edge 1개로 표현돼야 하며, 표현할 수 없으면 경로 미성립
(fail-closed; 구현 계획이 ⑤ 투영에서 확인).

**관측 효과는 호스트가 유도한다.** 유도 입력은 Execution 증명(attestation)의 구조화 필드(source 도달·sink 효과 레코드의 locus·토큰,
마커 존재 플래그, OOB 수신 기록, 채널 활성/비계측 기록)와 주입 레코드, 사실 레코드의 locus뿐이며, 응답 본문 의미 해석은
하지 않는다(통합 명세서 §1.4-5: 호스트는 도달성·악용 가능성을 판정하지 않는다 — 여기서는 judge 주장과 구조화 기록의 **일치**만
검사한다). 구체 필드 매핑은 구현 계획이 기존 `AuthenticatedObservationRefV1` 증명 내용에서 확정하며, 매핑할 수 없는 관측은
`EFFECT_NOT_DERIVABLE`로 유도돼 어떤 링크의 요구 효과와도 일치하지 않는다(→ load-bearing 불가). 따라서 위치 없는 채널(응답 마커·OOB)만
가진 클래스는 sink locus 계측이 생기기 전까지 `CONFIRMED`에 도달하지 못하고 `INCONCLUSIVE`가 된다(허위 확정보다 정직한 하향).

### 5.2 Part A — `JudgeAssessmentV1` (Evaluation judge 출력, 모델 작성)

| 필드 | 타입 | 규칙 |
| --- | --- | --- |
| `version` | literal `judge-assessment-v1` | |
| `candidate_id`, `attempt_no` | Identifier, int | 현재 루프와 일치(G0) |
| `vuln_class` | recipe class slug | 호스트 후보 레코드의 클래스와 일치(G3). 다른 클래스로 확정 전환 불가 |
| `verdict` | `CONFIRMED \| REFUTED \| INCONCLUSIVE \| UNOBSERVABLE` | |
| `basis` | `tuple[JudgeEvidenceLinkV1, ...]` 1..32, 정렬·중복 금지 | **모든 verdict에 필수**(스키마, G0). 구성 요건은 §6.3 B-규칙. 클래스 수준 `UNOBSERVABLE`(§6.3 우선순위 2)의 성립은 이 링크들의 유효성과 무관 |
| `context_refs` | `tuple[{fact_id, content_hash} \| AuthenticatedObservationRefV1, ...]` ≤32 | 맥락 참고(비 load-bearing). 해석·결속(G1·E1)은 검사하나 등급 무관, verdict 성립에 기여하지 않음 |
| `causal_rationale` | str ≤4096 | **보조 설명.** 게이트 입력이 아니며 verdict 성립 요건이 아니다(게이트 결과는 이 필드 값에 불변, T-A28) |
| `alternative_explanations` | tuple[str ≤512] ≤16 | 보조 설명, 게이트 비입력 |
| `unobservable_reason` | `NO_OBSERVATION_CHANNEL \| SENSOR_NOT_INSTRUMENTED \| EFFECT_OUTSIDE_ISOLATION \| None` | `verdict=UNOBSERVABLE`일 때만 필수. 기록용(게이트 비입력)이며 근거는 호스트 class-policy 근거(§6.2) 또는 유효 `NO_CHANNEL_AT_SINK` 링크가 진다 |

judge 출력에는 등급(`grade`/`issued_by`/`provenance`)·사실 역할 필드가 없다(① I1). 등급·역할은 호스트가 신뢰 저장소에서
조회한다(§6.2). ②의 `EvaluationOutputV2`(verdict 필드 금지)는 ② 경로 계약으로 그대로 두고, judge 경로는 이 별도 계약을 쓴다.
두 계약은 같은 모듈에서 섞이지 않는다(§7 S-A6).

### 5.3 Part A — `JudgedFinalVerdictV1` (호스트 조합, additive)

| 필드 | 타입 | 규칙 |
| --- | --- | --- |
| `version` | literal `judged-final-verdict-v1` | |
| `candidate_id` | Identifier | |
| `verdict` | 4-verdict | `admit_judgment()` 결과(§6.3). judge 주장과 다를 수 있는 경우는 결정론 규칙에 의한 **하향 조정만**(→`INCONCLUSIVE`/`UNOBSERVABLE`), 상향 0. 유효 근거(§6.3 GB: (a) 유효 `basis` 링크 ≥1 또는 (b) `UNOBSERVABLE` 한정 class-policy 근거)가 없으면 이 레코드 자체를 만들지 않는다(판정 없음 경계상태). (b)만으로 성립한 `UNOBSERVABLE`은 정상 레코드다 |
| `judge_assessment_hash` | CanonicalHash | 판정한 `JudgeAssessmentV1` |
| `critique_hash` | CanonicalHash | 바인딩된 Critique 결정(`RuntimeCritiqueDecisionV2` 재사용, 해시 바인딩) |
| `fact_store_digest` | CanonicalHash | 판정 시점 후보 사실 저장소 스냅샷(§6.2). 감사 재현용 |
| `host_basis_refs` | tuple[`{fact_id, content_hash}`] ≤1 | 호스트가 붙인 근거. `UNOBSERVABLE`이 클래스 수준으로 성립하면 그 후보의 `CLASS_POLICY` 레코드(§6.2) 1개, 그 외 빈 tuple. judge가 작성하지 않음 |
| `admission_codes` | tuple[closed enum] | 실패한 **모든** 규칙 코드, 정렬(§6.3). 조정 없으면 빈 tuple |
| `evidence_strength` | `GRAPH_GROUNDED_JUDGMENT \| ORACLE_CORROBORATED \| NONE` | `CONFIRMED/REFUTED`면 앞 두 값 중 하나, 그 외 `NONE` |
| `oracle_corroboration` | `NOT_CONSULTED \| AGREES \| DISAGREES \| ORACLE_NON_TERMINAL` | §6.4 |
| `oracle_verdict_ref` | `OracleVerdictRefV1 \| None` | `NOT_CONSULTED`가 아니면 필수(② 레지스트리 참조, 읽기만) |
| `sensor_trust` | `IN_PROCESS_UNATTESTED \| ATTESTED \| None` | 근거 링크가 인용한 IAST 관측 또는 오라클 근거의 센서 신뢰(⑥ 결정: 라벨 노출 필수) |
| `review_disposition` | `AUTO \| NEEDS_REVIEW` | 결정잠금 §2의 2필드 분리 재사용. verdict를 바꾸지 않음 |
| `review_reason_codes` | tuple[closed enum] | 호스트 결정론 코드만(LLM 판단 금지). `ORACLE_DISAGREEMENT`, `ORACLE_UNAVAILABLE`, `JUDGE_BASIS_INVALID`. (r3의 `INCONCLUSIVE_UNGROUNDED` review 코드는 폐기: 무근거 `INCONCLUSIVE`는 발급되지 않으므로 표시 대상이 없다. 같은 이름의 admission 코드는 유지) |

`ORACLE_CORROBORATED` ⇔ `oracle_corroboration == AGREES` ∧ `verdict ∈ {CONFIRMED, REFUTED}`. `CONFIRMED`는 어떤 경우에도
① `Provenance.CONFIRMED` stamp를 만들지 않는다(그 capability는 ② 모듈만 보유, §11 D-1).

### 5.4 Part B — `TrajectoryBundleV1` (Consolidator 입력, 호스트 조립)

| 필드 | 의미 |
| --- | --- |
| `run_id`, `experiment_unit_id` | 레지스트리에 존재하는 실험 유닛과 그 run(유닛 없는 궤적은 거부) |
| `run_manifest_digest` | sealed run manifest(§5.9)의 digest. manifest 없는 run은 거부 |
| `target_ref` | 호스트가 manifest의 (origin, revision, tree digest)로 분할 파일(§5.9)에서 **해석한** 정규 대상 키와 분할값. slug는 표시용이며 번들 작성자·manifest가 선언한 slug로 분할을 정하지 않는다 |
| `lineage` | manifest의 계보(조상 run·파생 데이터·라벨 manifest)와 각 항목의 해석된 분할. 모두 dev여야 함(§6.6 admission) |
| `steps` | plan → validation → execution 요약 → 인용된 관측 요약 → judge assessment → Critique → 최종 verdict 또는 판정 없음 경계상태 사유(verdict로 표기하지 않음, §6.3; class-policy 근거로 성립한 `UNOBSERVABLE`은 verdict), attempt 순 |
| `scoring` | dev 대상에 한해 라벨 매니페스트 채점 결과(TP/FP/FN 귀속, 후보·GT 연결). 없으면 `NOT_MEASURED` |
| `dev_view_digest` | 이 번들과 함께 모델에 들어가는 dev-허용 Wiki 뷰(§5.5)의 digest |
| `redaction` | raw payload·응답 본문은 넣지 않고 hash·길이·reason code만(실험 기록 규칙: raw는 `results/`에) |

권위 Wiki 전체 스냅샷 digest(`authority_snapshot_digest`)는 호스트 메타로만 보관하고(중복·stale 판정, §6.6) 모델 입력에 넣지 않는다.

### 5.5 Part B — dev-허용 Wiki 뷰 (Consolidator가 보는 유일한 Wiki)

권위 Wiki 스냅샷을 그대로 투입하지 않는다. 호스트가 결정론적으로 만든 다음 뷰만 투입한다.

- **recipes**: `policy/data/recipes/*.json` 전체(④가 target-neutral을 강제하는 제품 데이터). 오염 검사(아래)는 똑같이 적용.
- **PITFALLS**: 각 항목의 출처 괄호(EXP-id·run·대상)를 §5.9 계보로 해석해 **모든 출처가 dev**인 항목만 포함. 출처 미해석·held-out
  출처 포함·오염 검사 적중 항목은 본문째 제외(제외 개수만 호스트 메타에 기록).
- **실험 레지스트리**: `registry.json`·README 생성 블록·유닛 파일은 **투입하지 않는다.** 대신 dev 계보 유닛만 남긴 투영
  `{id, status, changed_vars, verdict, lessons}`을 투입한다(held-out 유닛은 id조차 제외; `target`·`run_ids`·`raw_path`·
  `impl_revision` 필드는 투영하지 않음).
- **오염 검사(fail-closed)**: 직렬화한 **전체 모델 입력**(번들 + 뷰 + 시스템 지시문 템플릿)에서 held-out 식별자 집합 — 분할 파일의
  held-out slug·별칭·origin 식별자·tree digest, held-out 유닛의 EXP-id·run_id·raw 경로, held-out 라벨 manifest digest — 이 하나라도
  등장하면 `WIKI:INPUT_CONTAMINATED`, Consolidator 호출 0. 검사 대상 식별자 집합 자체는 모델 입력에 들어가지 않는다.

### 5.6 Part B — `WikiProposalV1` (Consolidator 출력 + 호스트 메타)

공통 필드: `proposal_id`(`WP-<4자리>`), `provenance` = `"agent_proposed"`(① `Provenance.AGENT_PROPOSED` 값, `coerce_provenance`로
검증; ① stamp가 아님 — §11 D-8), `proposed_by` = `"consolidator"`, `model_role`(`model@effort`), `source_runs`(run_id·unit id
목록; 모두 번들 계보 안이어야 함), `kind`, `payload`, `evidence`, `rationale`(≤1024, 게이트 비입력), `status`, `gate_result`(§6.6),
`regression`(호스트 계산, §6.7), `content_hash`.

| `kind` | `payload` | 금지 |
| --- | --- | --- |
| `PITFALL_ADD` | `{section: 기존 헤딩, text: 1~3줄 선언형, sources: [EXP-id, PITFALLS#id...]}`. id는 호스트가 섹션 끝 다음 번호로 부여. `sources`의 EXP-id는 dev 계보만 | 기존 항목 본문·헤딩·번호 변경(PITFALLS 머리말 규칙), 섹션 신설(§11 D-9) |
| `RECIPE_PATCH` | `{class, language, op: ADD_SOURCE_IDIOM \| ADD_SINK_IDIOM \| ADD_SANITIZER \| REMOVE_IDIOM \| NEW_RECIPE, value}` | `confirmed_meaning`·`oracle_mode`·`expected_sink`·`cwe`·`poc_template_ref`·`static_discovery` 변경(④ I3 클래스 권위). `NEW_RECIPE`는 아래 고정 형식만 |
| `REGISTRY_LESSON_LINK` | `{unit_id, lesson: "PITFALLS#<id>"}` | `TERMINAL` 유닛 대상(터미널 불변), held-out 계보 유닛. TERMINAL이면 링크는 PITFALLS 항목의 출처 괄호로만 남김 |

**`RECIPE_PATCH.evidence` (필수):** `{cases: [{run_id, case_id, label: TP \| FP \| FN, fact_ref}], counterexamples: [{run_id, case_id, label, fact_ref}]}`.
`cases`는 이 변경과 **직결**된 dev 채점 사례다: `fact_ref`가 그 사례 후보의 증거 서브그래프(신뢰 저장소, §6.2)에 있고, 그 사실의
심볼이 바뀌는 idiom과 결정론적으로 일치해야 한다(정규식/식별자 매칭; 임의 FP 귀속 인용 불가). `counterexamples`는 같은 idiom이
일치하는 dev TP 사례(없으면 빈 목록 — 단, 빈 목록 여부는 호스트가 §6.7 회귀로 재확인). 요구 개수는 §6.7 영향 분류별.

**`NEW_RECIPE` 고정 형식(보수 기본값, 제안자가 바꿀 수 없음):** `schema_version: "opencheck.threat-recipe.v1"`, `kind: "sink"`
(`dispatch` 금지), `class`: 신규 slug(기존과 충돌 금지), `cwe` ∈ `PolicyAuthorityV1` 집합, `languages`: 정확히 1개 엔트리,
`static_discovery: true`, `source_idioms` ≥1, `sink_idioms` ≥1, `sanitizers: []`, `expected_sink: null`,
`confirmed_meaning: "unobservable"`(→ 이 클래스에서 `REFUTED`는 §6.3 R0와 호스트 class-policy 근거로 `UNOBSERVABLE`, 허위 안전 단정 불가),
`oracle_mode: "iast_sink"`(`expected_sink: null`이므로 ② 미호출), `poc_template_ref: null`. 클래스 권위 필드의 실제 값은 승격 후
별도 사람 커밋으로만 바꾼다(제안 경로 밖).

`status`: `PROPOSED → GATE_REJECTED | HELD | READY_FOR_REVIEW → PROMOTED | DECLINED | WITHDRAWN`. `HELD`는 거부가 아니라 필수
회귀 지표가 `NOT_MEASURED`인 상태(§6.7)이며, 측정 가능해진 뒤 재게이트로만 벗어난다. `PROMOTED`는 머지 후 검증(§5.8)만이 설정한다.
승격 후 교훈의 일반화 상태는 `validated_on: exploratory_only`이며, §5.10 사전등록 manifest로 동결 held-out을 측정해 판정이 나와야
`heldout_evaluated:<EXP-id>`로 기록할 수 있다(그 기록도 사람 커밋).

### 5.7 저장 위치

- 제안: `docs/development/wiki-proposals/WP-<id>/proposal.json` + 호스트가 결정론적으로 렌더링한 `preview.diff`(사람 검토용).
  ④ loader는 `policy/data/` 밖을 읽지 않으므로(④ I2) 제안 파일은 런타임에 도달하지 못한다(위치 기반 구조 격리; §11 D-6).
- 권위 Wiki: `src/opencheck/threat_models/data/recipes/*.json`, `PITFALLS.md`, `docs/development/experiments/units/*.md`
  (생성물 `registry.json`·README 블록은 기존 빌더만 쓴다).
- 분할·계보: `docs/development/analysis-targets/target-partition.json`(§5.9), held-out 평가 manifest:
  `docs/development/analysis-targets/heldout-manifests/HM-<id>.json`(§5.10). 둘 다 사람 커밋으로만 변경. 공개 이력은 manifest와
  분리된 append-only 기록 `heldout-manifests/HM-<id>.disclosure.jsonl`(§5.10).

### 5.8 Part B — 승격 결속 `PromotionBindingV1`

게이트 통과 결과는 정확한 변경 내용에 결속되고, 머지 시점에 재검증된다.

| 필드 | 의미 |
| --- | --- |
| `proposal_content_hash` | `proposal.json` canonical hash |
| `base_authority_digest` | 게이트 시점 권위 Wiki 트리(§5.7 권위 경로 전체) digest |
| `applied_diff_hash` | 결정론 applier를 `base_authority_digest` 트리에 적용했을 때 생기는 **권위 경로 전체 diff**의 canonical hash(대상 파일 + 생성물 재빌드 포함) |
| `gate_result_hash` | §6.6 게이트 결과(규칙별 통과 코드·`regression`)의 hash |
| `gate_impl_revision` | 게이트·applier 코드의 커밋 |

규칙:
1. **PR 내용 = applier 출력.** 승격 PR이 바꾸는 권위 경로의 diff는 `applied_diff_hash`와 바이트 단위로 같아야 하고, 권위 경로 밖
   변경은 `wiki-proposals/WP-<id>/`만 허용한다. 추가 hunk·다른 파일·수기 수정이 있으면 불일치.
2. **머지 시 재검증.** 필수 CI 체크 `wiki-promotion-verify`가 PR head에서 (a) `proposal_content_hash` 재계산, (b) 게이트 전체 재실행,
   (c) PR merge-base 권위 트리에 applier 재적용 후 `applied_diff_hash` 재계산·PR diff와 대조를 수행한다. base가 바뀌었으면
   `WIKI:STALE`(재생성 필요), 불일치면 `WIKI:PROMOTION_MISMATCH`.
3. **owner 승인.** 승인은 owner 신원이어야 하며 **PR head 커밋에 대한** 승인이어야 한다(head 변경 시 기존 승인 무효). 권위 경로·
   `wiki-proposals/`·`target-partition.json`·`heldout-manifests/`는 owner 필수 리뷰 대상. 브랜치 보호·CODEOWNERS 적용은 저장소 외부
   설정이라 owner 작업이며, 적용 전에는 이 단위가 승격 경로를 활성화하지 않는다(§10-8).
4. **applier 권한격리.** applier는 신뢰된 실행주체(owner 로컬 CLI 또는 `wiki-promotion-verify` CI 작업)만 실행한다. 에이전트 도구
   레지스트리에 등록되지 않고, Consolidator·번들러·게이트 모듈은 applier를 import·호출하지 않는다(정적 테스트). applier는
   `gate_result_hash`·`base_authority_digest`가 현재 재계산값과 일치할 때만 쓰며, 스스로 커밋·push하지 않는다(사람 커밋).
5. **PROMOTED 설정.** 머지 후 기본 브랜치의 merge commit에서 같은 재검증이 통과해야 `status=PROMOTED`, `promoted_in=<merge commit SHA>`.
   실패 시 `PROMOTION_DRIFT`로 기록하고 PROMOTED로 표기하지 않는다(자동 revert는 하지 않음 — owner 처리).

### 5.9 대상 분할·계보 파일 (`target-partition-v1`)과 sealed run manifest 결속

분할 파일은 slug 목록이 아니라 **대상 식별 레코드**의 목록이다.

```
{schema: "target-partition-v1",
 targets: [{key, slug, aliases: [..], origin: {repo_id, revision}, tree_digest,
            derived_from: [key..], partition: dev | heldout_frozen | heldout_reserved,
            ever_heldout: bool, ever_dev: bool,
            history: [{partition, effective_commit, reason}]}]}   # append-only
```

- **식별은 origin·revision·tree digest로.** 호스트는 run manifest의 `(origin.repo_id, origin.revision, tree_digest)`로 대상을 해석한다.
  slug·별칭은 표시용이다. 같은 origin 또는 같은 `tree_digest`를 가진 다른 slug는 **같은 대상**으로 해석된다(별칭 재표기 차단).
  어느 레코드와도 일치하지 않는 run은 미등록 → 거부(allowlist, fail-closed).
- **파생 전파.** `derived_from`(사람 등록 포크·복사·변형본)과 run manifest 계보의 조상 중 하나라도 held-out이면 그 run·데이터는
  held-out으로 취급(가장 제한적인 분할이 전파). 계보 항목을 해석할 수 없으면 fail-closed.
- **불변 이력.** `history`는 append-only이며 `effective_commit`은 그 분할 변경을 담은 분할 파일 커밋이다. 한 번이라도 held-out이었던
  대상은 `ever_heldout: true`가 영구 유지된다. held-out → dev 이동은 사람 커밋으로만 가능하고, `ever_heldout` 대상에서는
  (a) 이동 커밋 이전에 sealed된 run, (b) 이동 이후 run이라도 계보에 이동 전 산출물(run·채점·라벨 manifest·파생 데이터)을 포함한 run은
  학습 입력이 될 수 없다. 이동 후 학습 입력은 이동 이후 새로 sealed되고 계보가 이동 후 산출물만으로 닫힌 run뿐이다.
  이력의 과거 행 수정·삭제는 `PARTITION_HISTORY_REWRITTEN`(번들러가 git 이력과 대조해 탐지)으로 전 번들 생성을 막는다.
- **일방통행: dev 노출 corpus의 held-out 재편입 영구 금지.** 분할 방향은 held-out → dev만 허용한다. `ever_dev`는 `history`에 `dev`
  행이 한 번이라도 있으면 `true`이며(한 번이라도 dev로 학습 가능 노출), 호스트는 플래그 값을 믿지 않고 **append-only 이력에서 재계산**한다
  (플래그와 이력 불일치는 `PARTITION_HISTORY_REWRITTEN`). `ever_dev` 판정은 식별 규칙을 그대로 따른다: 같은 origin 또는 같은
  `tree_digest`를 가진 레코드, 그리고 `derived_from`으로 `ever_dev` 대상에서 파생된 레코드(포크·복사·변형본, 전이적)도 `ever_dev`다.
  `ever_dev` 대상에 대해 (a) `history`에 `heldout_frozen`/`heldout_reserved` 행 추가(신규 등록 포함), (b) §5.10 held-out 평가 manifest
  작성·실행, (c) 일반화 평가 기록은 영구 금지다. (a)가 분할 파일에 나타나면 `PARTITION_DEV_REENTRY` — 분할 파일 전체를 무효로 보고
  모든 번들 생성과 모든 held-out 평가를 중단한다(fail-closed, owner 조치까지). (b)·(c)는 `HELDOUT:TARGET_EVER_DEV`로 거부된다.
- **sealed run manifest 결속.** 번들 대상 run은 sealed manifest `{run_id, experiment_unit_id, origin: {repo_id, revision}, tree_digest,
  impl_revision, partition_file_commit, lineage: [{kind: run | label_manifest | derived_dataset, ref, digest}], sealed_at_commit}`을 가져야
  한다. 호스트는 manifest digest를 실험 유닛 기록과 대조하고, `tree_digest`를 raw 디렉터리의 sealed snapshot과 대조한다.
- **잔여(명시).** 등록되지 않은 부분 복사·변형 파생본(tree digest가 다르고 사람이 `derived_from`을 등록하지 않은 경우)의 자동 탐지는
  범위 밖이다. 이 경우 미등록 대상으로 거부되므로 안전 방향(fail-closed)이며, 등록 시 사람이 파생 관계를 선언할 책임이 있다.

### 5.10 held-out 사전등록 평가 manifest (`heldout-eval-manifest-v1`)

동결은 slug+`impl_revision`이 아니라 **대상 corpus에 처음 접근하기 전에** 커밋된 불변 manifest로 정의한다.

| 필드 | 의미 |
| --- | --- |
| `manifest_id` | `HM-<4자리>` |
| `target` | 분할 파일 `key` + `origin.repo_id`·`revision`(corpus commit)·`tree_digest`. 해석된 대상은 `heldout_frozen`이고 `ever_dev = false`여야 함(§5.9, 아니면 `HELDOUT:TARGET_EVER_DEV`) |
| `labels` | 라벨 manifest 참조 + digest(내용은 접근통제 위치, 작업 트리에 두지 않음 — 분석 대상 README의 PyGoat 방식) |
| `evaluator` | 평가기 경로·커밋·파일 digest |
| `metrics` | 지표 정의(예: mapped recall, ECP precision)와 주 지표 1개 |
| `selection` | 비교 arm, 각 arm의 pin된 `impl_revision`·`model_roles`, run 선택 규칙(재시도·중단 run 처리), 판정 임계값과 verdict 매핑 |
| `experiment_unit_id` | 이 측정을 기록할 실험 유닛(PLANNED 상태에서 manifest digest를 기록) |
| `reuse_policy` | `SINGLE_USE` 고정: `RESULTS_DISCLOSED` 이후 같은 대상으로 하는 측정은 새 manifest가 필요하고 그 결과는 `exploratory`로만 기록(일반화 판단 불가) |

manifest는 커밋 후 한 바이트도 바뀌지 않는다(공개 이력 필드를 manifest 안에 두지 않는 이유). **disclosure 기록**은 manifest와 분리된
append-only 파일 `HM-<id>.disclosure.jsonl`이며 한 줄이 `{seq, event: CORPUS_ACCESSED | LABELS_ACCESSED | RUN_STARTED |
RESULTS_DISCLOSED, actor_role, run_id | None, commit, purpose}`이다. 기록은 held-out corpus·라벨에 접근하는 유일한 경로인 평가
launcher가 접근 **직전에** 추가하고(사람 접근도 같은 형식으로 사람 커밋), 과거 행 수정·삭제는 git 이력 대조로 탐지해
`HELDOUT:DISCLOSURE_LOG_REWRITTEN`(그 manifest의 모든 측정을 `exploratory` 강제).

규칙(검증 가능한 순서, fail-closed):
1. **사전등록 = 첫 접근 이전.** manifest 커밋은 그 대상에 대한 **첫** `CORPUS_ACCESSED`·`LABELS_ACCESSED`·`RUN_STARTED` 기록의 `commit`의
   조상이어야 한다(git ancestry로 검증; manifest commit < 첫 접근 < 첫 평가 실행). launcher는 대상이 held-out인데 커밋된 유효 manifest가
   없으면 corpus를 내주지 않는다. 측정 run의 sealed manifest는 `heldout_manifest_ref: {manifest_id, digest, commit}`와 실행 시작 커밋
   `launch_commit`을 가져야 하며, manifest commit이 `launch_commit`의 조상이 아니면 사전등록 불인정(`HELDOUT:NOT_PREREGISTERED`).
2. **seal 직전 커밋 금지.** `sealed_at_commit`은 사전등록 판정 기준이 아니다. 평가 실행·결과 열람 뒤에 커밋된 manifest(같은 대상에
   대한 접근·실행 기록이 manifest commit보다 앞서는 경우 전부 포함)는 사전등록으로 인정되지 않고, 그 결과는 `exploratory`로만 기록한다.
   이 manifest보다 앞선 접근 기록이 다른 manifest·실험 유닛에 있어도 같다(대상 단위로 판정).
3. **측정 후 재해석 금지.** 다른 지표·임계값·arm·선택 규칙으로 재해석하려면 새 manifest가 필요하고, 그 대상엔 이미 접근 기록이 있으므로
   결과는 `exploratory`다. 이미 결과가 공개된 대상(예: PyGoat — 현재 탐색용)은 새 일반화 측정에 쓸 수 없다.
4. **잔여(명시).** launcher를 우회한 수기 접근(예: 로컬에 이미 있는 사본 열람)은 기록되지 않을 수 있다. 이 경우 사람이 disclosure 기록에
   추가할 책임이 있으며, 자동 탐지는 범위 밖이다.

이 manifest는 S-B4·§11 D-10의 held-out 측정 요건이며, 이 단위는 계약만 정하고 첫 manifest 작성은 해당 실험 유닛(코디네이터)이 한다.

## 6. 데이터 흐름

### 6.1 Part A 루프

```
Stage I survivor ─▶ Planner ─▶ Validation(계획 게이트) ─▶ Execution(결정론 도구, --network=none)
        │                                                   │ Host 인증 관측(응답·마커·IAST 이벤트·채널 활성 기록)
        │                                                   ▼
        │                     [opt-in] ② decide() ─▶ OracleVerdictRegistry (corroboration 전용, 기본 비호출)
        ▼                                                   ▼
  신뢰 사실 저장소(§6.2: fact_id·content_hash·issuance_path·fact_role·grade)
        │ (사실 내용·역할 제시)                               ▼
        └──────────────────────────────▶ Evaluation judge ─▶ JudgeAssessmentV1 (verdict + basis links)
                                                            ▼
                                              Critique (KEEP/REJECT/REQUEST_RETEST/INCONCLUSIVE)
                                                            ▼
                     Host admit_judgment(): 참조·결속·등급·관계/효과 일치·정책·예산만 검사(§6.3)
                                                            ▼
                         loop signal(§6.5) ─▶ halt ⇒ JudgedFinalVerdictV1 (+review_disposition) ─▶ WSG 감사 기록
```

### 6.2 신뢰 사실 저장소와 등급 결속

① stamp는 `{grade, issued_by}`만 인증하고 어떤 사실에도 결속되지 않는다(① 범위). 이 단위는 ①을 바꾸지 않고, 후보 증거
서브그래프를 조립하는 **호스트 프로세스 안의 저장소**가 결속을 소유한다.

`GraphFactRecordV1`(호스트 전용, 모델 비작성): `{fact_id, content_hash, content, candidate_id, fact_role: SOURCE | SINK | FLOW_EDGE |
SANITIZER_HINT | CONTEXT | CLASS_POLICY, issuance_path, grade, producer_ref}`. 레코드는 생성 후 불변이고, 저장소는 `(fact_id → 레코드)`를
1회만 등록한다. `content`의 구조화 필드: `SOURCE`/`SINK`는 `{node, locus}`, `FLOW_EDGE`는 `{from_node, to_node}`(§5.1 경로 검사),
`CLASS_POLICY`는 `{class, language, confirmed_meaning, oracle_mode, expected_sink, catalog_digest}`.

| `issuance_path` | 생성 조건 | `grade` |
| --- | --- | --- |
| `CPG_PROJECTION` | ⑤ `cpg_substrate` 투영 코드가 이 Stage I sealed run의 CPG 산출물(`producer_ref` = CPG run id + 산출물 digest)에서 같은 프로세스에서 생성 | `OBSERVED`(⑤ 고정값) |
| `GRAFT_PROJECTION` / `DERIVATION_PROJECTION` | 신뢰 생산자의 graft `confidence`·`EvidenceDerivation` 값을 ① 안전 투영(`provenance_of_graft_confidence`, `provenance_of_derivation`)으로 변환 | 투영 결과(`None`이면 미발급) |
| `STAMP_ISSUED` | 레코드 등록 시점에 신뢰 호스트 코드가 ① `verify_stamp` 통과 stamp를 이 레코드에 부착. 저장소가 `(fact_id, content_hash) ↔ stamp` 쌍을 함께 고정 | stamp 등급 |
| `AGENT_INPUT` | 에이전트·모델 JSON에서 온 모든 사실(bridge 제안 등). 내부에 `provenance`/`grade` 문자열·stamp 모양 값·CPG flow 모양 dict·class-policy 모양 dict가 있어도 무시 | `AGENT_PROPOSED` |
| `CLASS_POLICY_PROJECTION` | 호스트가 후보의 호스트 기록 클래스·언어로 ④ `RecipeCatalog`을 조회해 후보당 1개 생성. 카탈로그는 그 Stage I sealed run이 pin한 recipe 카탈로그 digest(`producer_ref`)와 일치해야 함. `fact_role=CLASS_POLICY`는 이 경로로만 생긴다 | ① 등급 아님(`None`). 등급 대신 이 issuance_path 자체가 호스트 발급 근거 자격이다 |

결속 검사(§6.3 E1·E2):
- 인용 `fact_ref.content_hash`는 저장소 레코드와 일치하고, 레코드의 `content_hash`는 소비 시 `content`에서 재계산한 값과 일치해야 한다
  (등록 후 내용 변조 → `EVIDENCE_UNBOUND`).
- stamp 등급은 **그 stamp가 등록 시 결속된 (fact_id, content_hash)** 에만 적용된다. 유효 stamp를 다른 사실·다른 내용에 재부착하거나
  복사한 것은 결속 불일치로 `EVIDENCE_UNBOUND`. ① 차원의 위조(복사 재등급 등)는 ① `verify_stamp`가 그대로 거부한다.
- 저장소는 직렬화된 외부 입력(파일·모델 출력)에서 재구성하지 않는다. CPG 형식을 모방한 미신뢰 투영은 `AGENT_INPUT`으로만 들어올 수
  있어 load-bearing 불가. 프로세스 경계 밖 위조 방어는 ① §8.1과 같은 잔여(로드맵)다.
- load-bearing 가능 등급은 **`OBSERVED`·`CONFIRMED`만**이며 이는 **모든 verdict(`INCONCLUSIVE` 포함)** 와 `basis`의 `fact_ref`·
  `path_refs` 전부에 일관 적용된다. `INFERRED`·`AGENT_PROPOSED`·미발급(`None`, 예: B1 결정 전 `HOST_VALIDATED`·`ADAPTER_PROVEN`)은
  어떤 verdict에서도 `context_refs`로만 쓸 수 있다(context-only). 예외는 없다(r2의 "`INCONCLUSIVE`는 미등급 근거 허용"을 폐기).
- **class-policy 근거.** `CLASS_POLICY` 레코드는 judge가 `basis`에 인용하지 않으며(인용하면 E3 역할 불일치), 호스트가 `admit_judgment()`
  시작 시 해석·결속 검사(위 content_hash 재계산 + `issuance_path = CLASS_POLICY_PROJECTION` + 카탈로그 digest 일치)한다. 이것이
  클래스 수준 관측성(R0·B-U)의 유일한 입력이다. 해석·결속에 실패하면 클래스 관측성을 알 수 없으므로 어떤 verdict도 발급하지 않는다
  (§6.3 G0b `CLASS_POLICY_UNRESOLVED` → `BOUNDARY_FAILURE`).

### 6.3 `admit_judgment()` 결정론 규칙

호스트는 도달성·악용 가능성·영향을 판정하지 않는다(통합 명세서 §1.4-5). 아래는 참조·결속·등급·관계 일치·정책 검사뿐이다.
**모든 규칙을 평가**하고, 실패 코드를 전부 정렬해 `admission_codes`에 기록한 뒤 아래 **우선순위**로 결과 verdict를 정한다.

| # | 규칙 | 실패 코드 |
| --- | --- | --- |
| G0 | 스키마 유효, `candidate_id`·`attempt_no`가 현재 루프와 일치 | (판정 없음) `BOUNDARY_FAILURE` |
| G0b | 후보의 호스트 `CLASS_POLICY` 레코드가 존재하고 §6.2 결속 검사(content_hash 재계산·`CLASS_POLICY_PROJECTION`·카탈로그 digest) 통과 | (판정 없음) `BOUNDARY_FAILURE` / `CLASS_POLICY_UNRESOLVED` |
| G1 | `basis`·`context_refs`의 모든 참조 해석: `observation_ref`는 현재 attempt 증명에 존재, `fact_ref`·`path_refs`의 `fact_id`는 이 후보 저장소에 존재, `injection_ref`는 현재 attempt 계획의 주입 레코드에 존재 | `CITATION_UNRESOLVED` |
| G2 | Critique 결정이 이 assessment 해시를 바인딩 | `CRITIQUE_UNBOUND` |
| G3 | `vuln_class` = 호스트 후보 레코드 클래스 | `CLASS_MISMATCH` |
| E1 | 모든 `fact_ref`·`path_refs` 항목이 §6.2 결속 검사 통과 | `EVIDENCE_UNBOUND` |
| E2 | `basis`의 모든 `fact_ref`·`path_refs` 사실 등급 ∈ {`OBSERVED`, `CONFIRMED`} — **verdict 무관 전 링크** | `LOAD_BEARING_UNGRADED` |
| E3 | `basis` 각 링크: 사실 `fact_role`이 `relation` 요구와 일치, 관측이 그 후보·attempt의 것, `injection_ref`·`path_refs`의 유무가 관계 요구와 일치, `claimed_effect` = 호스트 유도 효과(§5.1: locus·토큰 일치 포함) | `EFFECT_MISMATCH` |
| P1 | `EFFECT_AT_SINK` 링크의 `path_refs`가 §5.1 경로 연결성 검사 통과(전 항목 `FLOW_EDGE`·E1·E2 통과, 같은 `injection_ref`의 `INPUT_AT_SOURCE` source 노드에서 이 sink 노드까지 끊김 없음) | `PATH_UNGROUNDED` |
| B-C | `CONFIRMED`: 같은 `injection_ref`를 공유하는 유효 `INPUT_AT_SOURCE` 1개와 유효 `EFFECT_AT_SINK` 1개(P1 통과)의 쌍 ≥1. 효과는 그 sink locus·그 주입 토큰에 결속된 것(§5.1)이므로 같은 attempt의 다른 효과로 채울 수 없다 | 관측을 가진 유효 링크 0이면 `NO_RUNTIME_EVIDENCE`, 유효 `INPUT_AT_SOURCE` 0이면 `SOURCE_UNGROUNDED`, 유효 `EFFECT_AT_SINK` 0이면 `SINK_UNGROUNDED`, 링크는 유효하나 같은 주입으로 짝지어지지 않으면 `CAUSAL_UNBOUND` |
| B-R | `REFUTED`: 유효 `INPUT_AT_SOURCE` ≥1 ∧ 후보 witness의 **모든** `SINK` 사실이 **같은 `injection_ref`** 의 유효 `NO_EFFECT_AT_SINK` 링크로 덮임 | `REFUTATION_UNGROUNDED` |
| B-U | `UNOBSERVABLE`: G0b 레코드의 `confirmed_meaning = unobservable`(클래스 수준, 호스트 발급) ∨ witness `SINK` 사실에 대한 유효 `NO_CHANNEL_AT_SINK` ≥1(attempt 수준) | `UNOBSERVABLE_UNJUSTIFIED` |
| B-I | `INCONCLUSIVE`: 유효 `basis` 링크(G1·E1·**E2**·E3 통과, 어느 관계든) ≥1 | `INCONCLUSIVE_UNGROUNDED` |
| GB | **발급 전제(결과 verdict 무관):** 결과 verdict의 유효 호스트 검증 근거 ≥1 — (a) 유효 `basis` 링크(아래 정의, 사실 등급 `OBSERVED`/`CONFIRMED`) ≥1, 또는 (b) 결과가 `UNOBSERVABLE`이고 G0b `CLASS_POLICY` 레코드의 `confirmed_meaning = unobservable`(`host_basis_refs`로 기록, §6.3 우선순위 2 — judge `basis` 링크 유효성과 무관). (b)는 `UNOBSERVABLE` 전용이며 `INCONCLUSIVE`·`CONFIRMED`·`REFUTED`의 근거가 되지 않는다. `INFERRED`·`AGENT_PROPOSED`·미발급 사실, `context_refs`, 무효 링크는 개수에 들어가지 않는다 | (판정 없음) `BOUNDARY_FAILURE` / `NO_GROUNDED_BASIS` |
| C4 | `CONFIRMED`/`REFUTED`: Critique `KEEP` | `REQUEST_RETEST`면 `CRITIQUE_RETEST`, 그 외 `CRITIQUE_NOT_KEEP` |
| R0 | `REFUTED`: G0b 레코드의 `confirmed_meaning`(④ §7)이 `unobservable`이 아님 | `NO_OBSERVATION_CHANNEL` |

B-규칙은 **유효 링크**(G1·E1·E2·E3를 모두 통과한 링크, `EFFECT_AT_SINK`는 P1까지)만 센다. 무효 링크는 개수를 채우지 못하므로 무관
정당인용·미등급 사실·미등급 경로·다른 주입의 효과로 요건을 채울 수 없다. E2는 B-I에도 똑같이 적용된다: `INFERRED`·`AGENT_PROPOSED`만으로
된 `INCONCLUSIVE` 근거는 무효이며 `INCONCLUSIVE_UNGROUNDED`(§6.2 context-only 원칙과 일치). GB는 B-규칙과 같은 유효 링크
정의를 쓰되 judge가 주장한 verdict가 아니라 **결과 verdict**에 적용된다 — 하향으로 만들어지는 `INCONCLUSIVE`도 예외가 아니다.

우선순위(결과 verdict):
1. G0 또는 G0b 실패 → 판정 없음, 기존 `BOUNDARY_FAILURE` terminal(G0b면 `CLASS_POLICY_UNRESOLVED` 기록). 호스트 class-policy 근거가
   무효인 상태에서는 `UNOBSERVABLE`을 포함한 어떤 verdict도 발급하지 않는다.
2. G0b 레코드의 `confirmed_meaning = unobservable`이고 judge가 (a) `REFUTED`(R0 실패) 또는 (b) `UNOBSERVABLE`을 주장 →
   **`UNOBSERVABLE`**, `host_basis_refs = [G0b CLASS_POLICY 레코드]`. 이 결과는 호스트가 발급·결속 검사한 class-policy 근거로
   성립한다(GB (b)·B-U 충족 — "모든 verdict에 호스트 검증 근거"를 지킨다). 관측 채널이 없는 클래스에서 (a) 안전 단정은 근거 품질과
   상관없이 정직하지 않고 (b) 관측 불가 주장은 클래스 수준 호스트 근거만으로 성립하므로, 두 경우 모두 judge 링크·Critique 실패와 무관하게
   이 결과다(candidate-level `basis` 링크가 전부 미등급·미해석이어도 같다). 다른 실패 코드는 함께 기록되고 G1~C4 중 하나라도
   실패했으면 `review_reason_codes += JUDGE_BASIS_INVALID` → `NEEDS_REVIEW`. loop signal은 `escalate`(§6.5).
3. 우선순위 2에 해당하지 않고 유효 `basis` 링크 0(GB 실패: 유효 등급 링크 0 ∧ `UNOBSERVABLE` class-policy 근거 없음) → **판정 없음**,
   `BOUNDARY_FAILURE` terminal / `NO_GROUNDED_BASIS`. 우선순위 2 밖의 judge verdict 무관: judge `INCONCLUSIVE`(B-I 실패)와, 아래 4·5에서
   `INCONCLUSIVE`로 하향될 `CONFIRMED`·`REFUTED`, 클래스 채널이 있는 클래스의 `UNOBSERVABLE`(attempt 수준 B-U만 가능) 주장 모두 여기서
   종결한다. `JudgedFinalVerdictV1`을 만들지 않고, 경계 기록에 평가한 실패 코드 전부(정렬, 예: `LOAD_BEARING_UNGRADED`,
   `INCONCLUSIVE_UNGROUNDED`)와 judge assessment 해시만 남긴다(입력 내용 에코 금지). 이 경계상태는 verdict 축이 아니므로 loop signal
   상태표(§6.5)의 입력이 아니고(`INCONCLUSIVE` 예산·`replan`·`escalate` 미소비, 재시도는 G0와 같은 기존 provider 정책), 감사 집계·
   verdict 통계·Part B 궤적(§5.4)은 이를 verdict로 세지 않는다 — 모델의 무근거 포기가 유효 판정으로 기록되지 않는다.
4. judge `INCONCLUSIVE` → `INCONCLUSIVE`(이보다 약한 값이 없다. 우선순위 3을 지났으므로 유효 등급 링크 ≥1이 보장된다). 실패 코드는 기록한다.
5. 그 외 G1~C4·P1 중 하나라도 실패 → `INCONCLUSIVE`(우선순위 3을 지났으므로 유효 등급 링크 ≥1을 가진 하향만 남는다).
   `CRITIQUE_RETEST`가 있으면 loop signal은 `replan`(§6.5).
6. 실패 없음 → judge verdict 그대로(모든 B-규칙 통과이므로 GB 충족). 여기의 `UNOBSERVABLE`은 attempt 수준(유효
   `NO_CHANNEL_AT_SINK`) 성립뿐이다(클래스 수준은 우선순위 2에서 이미 종결).

게이트는 judge verdict를 **올리지 못한다**: 결과는 judge 주장이거나 그보다 약한 값(`CONFIRMED/REFUTED/UNOBSERVABLE → INCONCLUSIVE`,
`REFUTED → UNOBSERVABLE`), 또는 경계 실패·근거 부재로 인한 판정 없음(우선순위 1·3)뿐이다. 확인 못 한 경로를 안전으로 단정하지 않는다(§1.4-3). 게이트는 `causal_rationale`·
`alternative_explanations`·`unobservable_reason` 텍스트를 읽지 않는다.

### 6.4 ② 오라클 선택 참조 (DORMANT 기본)

- 스위치 `oracle_corroboration_enabled`(기본 `False`, 호스트 설정; 모델 도달 불가). 켜져 있고 후보 클래스의 ④ `oracle_mode`가
  오라클이 지원하는 모드이며 `expected_sink`가 있을 때만 호스트가 ② `decide()`를 호출하고 결과를 `OracleVerdictRegistry`에 등록한다.
- 꺼져 있거나 조건 불충족 → `NOT_CONSULTED`. 오라클 terminal(`CONFIRMED/REFUTED`)이 judge 수용 verdict와 같으면 `AGREES`,
  다르면 `DISAGREES`, 오라클 `INCONCLUSIVE/UNOBSERVABLE`이면 `ORACLE_NON_TERMINAL`.
- `DISAGREES`는 verdict를 바꾸지 않고 `review_reason_codes += ORACLE_DISAGREEMENT` → `NEEDS_REVIEW`(§11 D-2 RESOLVED).
- 오라클 결과는 judge 입력 번들에 넣지 않는다(판정 독립성; judge가 오라클을 베끼는 것 방지). IAST **센서 관측**은 오라클과
  별개로 인증 관측으로서 judge가 근거 링크에 쓸 수 있다(센서 ≠ 판사, PITFALLS 역할분할-1 유지: 판사는 judge, 센서는 관측만).

### 6.5 loop signal (judge 경로)

수용된 verdict 기준, ② `derive_loop_signal`과 같은 상태표: `CONFIRMED|REFUTED → halt`, `UNOBSERVABLE → escalate`,
`INCONCLUSIVE → replan`(예산 내) / 예산 소진 시 `escalate`(→`REFUTED` 변환 금지). `CRITIQUE_RETEST → replan`(같은 예산).
판정 없음 경계상태(§6.3 우선순위 1·3)는 이 상태표의 입력이 아니다. class-policy 근거로 성립한 `UNOBSERVABLE`(§6.3 우선순위 2,
judge `basis` 링크가 전부 무효여도)은 수용 verdict이므로 `escalate`다. 예산은 결정잠금 ③(b) 클래스당 3을 기본으로 한다. ② 함수 재사용 여부는 구현 계획이 정한다(② 파일 수정 금지).

### 6.6 Part B 흐름

```
TERMINAL 직전 실험 유닛 + sealed run(manifest §5.9) ─▶ 호스트 번들러
   admission: 유닛 존재 · manifest digest 일치 · (origin, revision, tree digest)→대상 해석 · 대상·계보 전부 dev ·
              ever_heldout 이동 규칙 · 분할 이력 무결(ever_dev 재계산·dev→held-out 재편입 0) · raw 경로 존재
                                                           ▼
                     TrajectoryBundleV1 + dev-허용 Wiki 뷰(§5.5) ─▶ 전체 모델 입력 오염 검사
                                                           ▼
                           Consolidator(독립 상위 모델, 읽기 전용) ─▶ 구조화 제안(JSON, ≤ 상한 5)
                                                           ▼
            호스트 사전 게이트(결정론): 스키마 · provenance=agent_proposed · source_runs ⊆ 번들 계보 · 금지 필드 ·
            일반성 lint · ④ validator + 임시 디렉터리 dry-run 로드 · 중복/stale(authority_snapshot_digest) ·
            영향 분류 · 직결 근거·반례 · dev 회귀(§6.7) · 미측정 → HELD
                                                           ▼
            docs/development/wiki-proposals/WP-<id>/ (proposal.json + preview.diff + PromotionBindingV1)  ── 전용 브랜치·PR
                                                           ▼
            owner 승인(PR head) + wiki-promotion-verify(재게이트·applier 재적용·diff 대조) ─▶ 사람 머지
                                                           ▼
            merge commit 재검증 → recipes/PITFALLS/unit `lessons:` 반영 확인 · 빌더 `--check` → PROMOTED(promoted_in), exploratory_only
```

### 6.7 영향 분류·직결 근거·dev 회귀·보류

dev 회귀는 provider 호출 없는 결정론 재계산이다: 번들 계보의 dev sealed CPG 산출물에 패치 전/후 recipe로 ④ resolve·compile·⑤ 질의를
재실행하고, dev 라벨 manifest로 후보 집합 변화를 채점한다. 결과는 `regression = {before, after, delta_candidates, recovered_tp,
lost_tp, removed_fp, new_unlabelled, status: MEASURED | NOT_MEASURED}`이며 호스트가 계산한다(모델 제출값 무시).

| op | 실제 영향 분류 | 승격 요건(모두 충족, 아니면 `GATE_REJECTED`; 필요한 지표가 `NOT_MEASURED`면 `HELD`) |
| --- | --- | --- |
| `ADD_SOURCE_IDIOM`, `ADD_SINK_IDIOM` | `WIDENING` — 후보 집합 확대 | 직결 `FN` 사례 ≥1, `recovered_tp ≥ 1`이고 그 TP가 인용 사례와 일치, `lost_tp = 0`. `delta_candidates`·`new_unlabelled`는 정밀도 영향으로 preview에 표기, `new_unlabelled > recovered_tp × 10`이면 `review_flags += PRECISION_RISK` |
| `NEW_RECIPE` | `WIDENING` (보수 고정 형식, §5.6) | 위 WIDENING 요건과 같음 + 고정 형식 일치 |
| `REMOVE_IDIOM` | `NARROWING` — 후보 집합 축소, 진짜 취약점 은폐 가능 | 직결 `FP` 사례 ≥1, `removed_fp ≥ 1`이고 인용 사례와 일치, **`lost_tp = 0`**, 반례 목록이 회귀로 찾은 영향 TP 집합과 일치(빈 집합) |
| `ADD_SANITIZER` | `ADVISORY` — ④ v1에서 sanitizer는 CPG pruning이 아니라 `sanitizer_hints`로 Critique/Analysis에 전달된다(④ §4). 후보 집합은 불변이어야 하며(회귀로 `delta_candidates = 0` 확인, 아니면 `GATE_REJECTED`), 영향은 에이전트 판단 편향(TP를 기각하도록 유도)이다 | 직결 `FP` 사례 ≥1(그 FP의 flow 사실에 sanitizer 심볼 존재), **dev TP 중 witness flow 사실에 그 sanitizer 심볼이 나타나는 사례 0개**(숨길 TP 없음 입증 — 정적 사실 대조), 있으면 `GATE_REJECTED` |

공통: 영향 분류가 `NARROWING`·`ADVISORY`면 `review_flags += NARROWING_REQUIRES_EVIDENCE`. dev 라벨이 없는 대상이 계보에 있거나,
sealed CPG 산출물이 없거나, 재실행이 실패하면 `regression.status = NOT_MEASURED` → `HELD`(측정 없이 승격 불가). ④ 이후 sanitizer
pruning이 도입되면 `ADD_SANITIZER`는 `NARROWING`으로 재분류되며, 그 변경은 이 명세 amendment로 한다. `PITFALL_ADD`는 런타임
효과가 없어 회귀 대상이 아니나 `sources`가 dev 계보 안이고 번들 근거 run과 연결돼야 한다.

## 7. 보안 불변식

### Part A

- **S-A1 구조화 그래프 근거 필수.** `CONFIRMED`·`REFUTED`는 §6.3 B-규칙이 요구하는 결속된 등급 근거 링크 없이는 성립하지 않는다.
  `UNOBSERVABLE`은 호스트 발급 class-policy 근거(G0b, GB (b) — 클래스 수준이면 judge `basis` 링크 유효성과 무관, §6.3 우선순위 2) 또는
  유효 `NO_CHANNEL_AT_SINK` 링크로만 성립하고, class-policy 근거가 무효면
  어떤 verdict도 발급하지 않는다(`BOUNDARY_FAILURE`). **발급되는 모든 verdict(`INCONCLUSIVE`·하향 결과 포함)는 유효 호스트 검증 근거
  ≥1(§6.3 GB: `OBSERVED`/`CONFIRMED` 사실의 유효 링크, 또는 `UNOBSERVABLE` 한정 class-policy 레코드)을 가진다.** 둘 다 없을 때만 verdict 대신
  판정 없음 `BOUNDARY_FAILURE` / `NO_GROUNDED_BASIS`로 종결하며, 이 경계상태는 loop·감사·Part B에서 verdict로 소비되지 않는다. 모든 verdict에서
  `INFERRED`·`AGENT_PROPOSED`는 context-only다. 모델의 자유서술·인용 존재만으로는 어떤 verdict도 성립하지 않는다(§1.4-3).
- **S-A2 단방향 조정.** 호스트 게이트는 judge verdict를 상향하지 못하고 하향(`INCONCLUSIVE`/`UNOBSERVABLE`)만 한다. Critique는
  verdict를 발급하지 않는다(게이트만).
- **S-A3 등급 비자기발급.** judge·Critique 출력 스키마에 등급·발급자·사실 역할 필드가 없다. load-bearing은 `OBSERVED`/`CONFIRMED`만.
- **S-A4 ① CONFIRMED 불변.** judge 경로는 ① `Provenance.CONFIRMED` stamp를 만들지 않으며 ①의 capability·allowlist를 건드리지 않는다.
- **S-A5 ② DORMANT.** 활성 경로는 기본적으로 `decide()`를 호출하지 않는다. 켜도 corroboration·`review_disposition`에만 영향,
  verdict 불변. ② 패키지·스키마·명세·`RuntimeFinalVerdictV3`는 수정하지 않는다. ②의 I1~I4는 ② 경로 안에서 계속 유효하다.
- **S-A6 계약 분리.** `JudgeAssessmentV1`과 ② `EvaluationOutputV2`/`EvaluationInputV2`는 같은 파싱 경로에 섞이지 않는다
  (정적 테스트). 레거시 V1/V2 경로 바이트·해시 불변.
- **S-A7 honest UNOBSERVABLE.** 관측 채널이 없는 클래스에서 `REFUTED` 불가(§6.3 우선순위 2: 유효 class-policy 근거가 있으면
  `UNOBSERVABLE`, 근거 자체가 무효면 판정 없음). 같은 클래스에서 judge `UNOBSERVABLE` 주장은 그 근거로 성립한다(무근거 경계상태 아님). attempt 수준 채널 비활성에서의
  `REFUTED`는 `EFFECT_MISMATCH`로 `INCONCLUSIVE`. ⑥ 해소 전에는 "host-attested 확정" 주장 금지, 모든 `CONFIRMED`에 `sensor_trust` 노출.
- **S-A8 증거 결속.** 등급은 신뢰 저장소의 불변 (fact_id, content_hash, issuance_path)에만 붙는다. stamp 재부착·복사, 등록 후 내용
  변조, CPG 형식 모방 미신뢰 투영은 load-bearing이 될 수 없다. 저장소는 외부 직렬화 입력에서 재구성되지 않는다.
- **S-A9 경로·인과 결속.** `CONFIRMED`는 source→sink 경로 전체가 OBSERVED/CONFIRMED 등급 `FLOW_EDGE` 연쇄로 이어져야 하고(미등급
  bridge·context 인용으로 간극을 메울 수 없음), 입력의 source 도달과 sink 효과가 모두 같은 호스트 발급 주입 토큰과 해당 사실 locus에
  결속된 관측이어야 한다. 같은 attempt의 무관한 효과·위치 없는 효과·실행 기록만으로는 성립하지 않는다.

### Part B

- **S-B1 AGENT_PROPOSED 격리.** 모든 self-evolution 쓰기는 `provenance="agent_proposed"`인 제안 파일이며 격리 위치에만 생긴다.
  Consolidator·그 하네스는 권위 Wiki 파일(`policy/data/`, `PITFALLS.md`, `experiments/units/`)에 쓰기 권한이 없다(정적 테스트:
  모듈 코드에 그 경로 쓰기 0). 권위 반영은 owner 승인 PR 머지로만(에이전트의 위협모델 무감사 자기수정 불가, ④ I2 유지).
- **S-B2 held-out 동결(최우선).** 대상은 slug가 아니라 origin·revision·tree digest로 식별하고, 별칭·`derived_from`·run 계보를 통해
  held-out이 전파된다. `ever_heldout` 대상의 이동 전 산출물과 그것을 계보에 포함한 run은 영구 학습 불가. 분할 방향은 held-out → dev
  일방통행이며, `ever_dev` 대상(같은 origin·tree digest·`derived_from` 파생본 포함)은 영구히 held-out 지정·평가·일반화 기록 불가
  (append-only 이력에서 재계산). 미등록·계보 미해석은 fail-closed.
- **S-B3 일반 규칙만.** 제안 텍스트·idiom은 일반성 lint를 통과해야 한다: 기존 benchmark-identity 금지 목록
  (`tests/stage_i/static_analysis/test_source_review_v5_isolation.py`의 `_forbidden()` 원천) + 분할 파일의 모든 slug·별칭 + 근거
  궤적의 저장소 경로·후보 id·GT id·route 문자열이 등장하면 거부. idiom은 언어/프레임워크 공개 API 수준이어야 한다(사람 검토 항목).
- **S-B4 일반화 주장 금지.** 승격된 교훈은 `exploratory_only`. 일반화 판단은 §5.10 사전등록 manifest로 측정한 동결 held-out에서만
  하며 그 기록도 사람이 한다. manifest는 대상 corpus 첫 접근·첫 평가 실행보다 앞서 커밋돼야 하고(git ancestry로 검증), 공개 이력은
  manifest와 분리된 append-only disclosure 기록에 남는다. held-out run은 manifest에 pin된 `impl_revision`에서 실행되므로 이후 승격이
  그 run을 바꾸지 않는다.
- **S-B5 선언적·감사가능.** 모든 Wiki 변경은 사람이 읽는 diff(recipe JSON, PITFALLS md, 유닛 frontmatter). 벡터·embedding·
  바이너리 기억 금지. 제안은 `content_hash`와 `source_runs`로 근거 run까지 추적된다.
- **S-B6 클래스 권위 불가침.** `RECIPE_PATCH`는 `confirmed_meaning/oracle_mode/expected_sink/cwe/poc_template_ref/static_discovery`를
  바꾸지 못하고 `NEW_RECIPE`는 고정 보수 형식만. idiom은 ④ I4 charset validator와 임시 디렉터리 dry-run(`parse_recipe_bytes` +
  `RecipeCatalog.build`)을 통과해야 한다.
- **S-B7 poisoning 경계.** Consolidator 출력은 신뢰되지 않은 입력이다(구조화 JSON만, 실행 0, 게이트 fail-closed). 모든 `RECIPE_PATCH`는
  직결 사례로만 정당화되고, 축소·advisory 변경은 dev 회귀로 `lost_tp = 0`(숨긴 TP 없음)을 입증해야 하며, 측정 불가면 `HELD`.
- **S-B8 터미널·앵커 불변.** TERMINAL 유닛과 기존 PITFALLS 항목(헤딩·번호·본문)은 제안 대상이 아니다.
- **S-B9 모델 입력 분할 필터.** Consolidator의 모든 입력(번들·Wiki 뷰·`source_runs`·지시문)은 dev 계보로 필터되며 권위 스냅샷 전체·
  `registry.json`은 투입하지 않는다. 오염 검사 적중 시 호출 0.
- **S-B10 승격 결속.** 승격은 `PromotionBindingV1`의 content hash·전체 대상 diff에 결속되고 머지 시·머지 후 재검증된다. owner 승인은
  PR head에 대한 것이어야 하며, applier는 신뢰된 실행주체만 실행하고 에이전트가 도달할 수 없다.

## 8. 에러 동작

| 코드 | 조건 | 동작 |
| --- | --- | --- |
| `JUDGE:BOUNDARY_FAILURE` | judge 출력 스키마·바인딩 실패(G0) | 판정 없음, 기존 `BOUNDARY_FAILURE` terminal. 재시도는 기존 provider 정책 |
| `JUDGE:CLASS_POLICY_UNRESOLVED` | 호스트 `CLASS_POLICY` 레코드 부재·결속 실패·카탈로그 digest 불일치(G0b) | 판정 없음(`UNOBSERVABLE` 포함 발급 0), `BOUNDARY_FAILURE` terminal, owner 조치 |
| `JUDGE:NO_GROUNDED_BASIS` | 우선순위 2 외에서 유효 `basis` 링크 0 ∧ `UNOBSERVABLE` class-policy 근거 없음(GB): 미등급(`INFERRED`·`AGENT_PROPOSED`·미발급)만 인용, 전 링크 미해석·결속 실패·관계 불일치 | 판정 없음(`INCONCLUSIVE` 포함 발급 0), `BOUNDARY_FAILURE` terminal, 실패 코드 전부 경계 기록에 보존, loop signal 미산출, verdict 집계·Part B 궤적에서 verdict로 세지 않음 |
| `JUDGE:*` admission codes | §6.3 G1~R0·P1 | §6.3 우선순위로 정한 verdict로 기록, 실패 코드 전부 보존, 메시지에 입력 에코 금지 |
| `JUDGE:EVIDENCE_UNBOUND` | 결속 불일치(재부착·변조·미신뢰 투영) | 해당 링크를 유효 근거에서 제외 후 **§6.3 우선순위로 재판정**: 보통 하향, 단 유효 G0b unobservable `CLASS_POLICY`면 우선순위 2로 `UNOBSERVABLE`+`host_basis_refs`+`NEEDS_REVIEW`(escalate); 유효 근거 0 ∧ class-policy 근거 없음이면 `NO_GROUNDED_BASIS`. 감사 기록에 fact_id만(내용 에코 금지) |
| `JUDGE:PATH_UNGROUNDED` / `JUDGE:CAUSAL_UNBOUND` / `JUDGE:SOURCE_UNGROUNDED` | 경로 누락·끊김·미등급 edge / source·sink 링크가 같은 주입으로 짝지어지지 않음 / 입력 source 도달 관측 없음 | **§6.3 우선순위로 재판정**: 보통 `INCONCLUSIVE` 하향, 단 유효 G0b unobservable `CLASS_POLICY`면 우선순위 2로 `UNOBSERVABLE`+`NEEDS_REVIEW`; 유효 근거 0 ∧ class-policy 근거 없음이면 `NO_GROUNDED_BASIS`. 코드 보존 |
| `ORACLE_DISAGREEMENT` | §6.4 | verdict 불변, `NEEDS_REVIEW` |
| `ORACLE:UNAVAILABLE` | 스위치 on인데 `decide()`가 오류 | `NOT_CONSULTED` + `review_reason_codes += ORACLE_UNAVAILABLE`, judge verdict 불변 |
| `WIKI:TARGET_NOT_DEV` | 해석된 대상 또는 계보 항목이 dev 밖, `ever_heldout` 이동 규칙 위반 | 번들 생성 거부, Consolidator 호출 0 |
| `WIKI:TARGET_UNRESOLVED` | manifest의 (origin, revision, tree digest)가 분할 파일과 불일치·미등록, slug만 일치 | 번들 생성 거부 |
| `WIKI:LINEAGE_UNRESOLVED` | 계보 항목 해석 불가, manifest digest·tree digest 불일치 | 번들 생성 거부 |
| `WIKI:PARTITION_HISTORY_REWRITTEN` | 분할 이력 과거 행 변경 탐지, `ever_heldout`/`ever_dev` 플래그와 이력 불일치 | 모든 번들 생성 중단, owner 조치까지 |
| `WIKI:PARTITION_DEV_REENTRY` | `ever_dev` 대상(별칭·같은 tree digest·파생본 포함)에 held-out 분할 행 추가·held-out 신규 등록 | 분할 파일 무효: 모든 번들 생성·모든 held-out 평가 중단, owner 조치까지 |
| `HELDOUT:TARGET_EVER_DEV` | `ever_dev` 대상에 대한 held-out manifest 작성·평가 실행·일반화 기록 | manifest 거부, launcher corpus 제공 0 |
| `HELDOUT:NOT_PREREGISTERED` | manifest commit이 그 대상의 첫 접근·실행 기록 또는 `launch_commit`의 조상이 아님, run에 `heldout_manifest_ref` 없음 | 사전등록 불인정, 결과 `exploratory`만 기록 |
| `HELDOUT:DISCLOSURE_LOG_REWRITTEN` | disclosure 기록 과거 행 수정·삭제 | 그 manifest의 모든 측정 `exploratory` 강제, owner 조치 |
| `WIKI:INPUT_CONTAMINATED` | 모델 입력 오염 검사 적중 | Consolidator 호출 0, 적중 범주만 기록(토큰 미기록) |
| `WIKI:UNIT_MISSING` / `WIKI:RAW_MISSING` | 레지스트리 유닛·raw 경로 없음 | 번들 생성 거부 |
| `WIKI:SCHEMA` | 제안 스키마 위반·금지 필드·`source_runs` 계보 밖 | 해당 제안 `GATE_REJECTED`, 다른 제안은 독립 처리 |
| `WIKI:NOT_GENERAL` | 일반성 lint 실패 | `GATE_REJECTED`(매칭 토큰은 기록하지 않고 범주만) |
| `WIKI:RECIPE_INVALID` | ④ validator·dry-run 실패, `NEW_RECIPE` 고정 형식 불일치 | `GATE_REJECTED`, ④ 오류 코드 보존 |
| `WIKI:CLASS_AUTHORITY` | 클래스 권위 필드 변경 시도 | `GATE_REJECTED` |
| `WIKI:EVIDENCE_UNLINKED` | `evidence.cases`가 변경 idiom과 직결되지 않음, 반례 목록이 회귀 결과와 불일치 | `GATE_REJECTED` |
| `WIKI:REGRESSION_FAILED` | `lost_tp > 0`, 요구 `recovered_tp`/`removed_fp` 미달, ADVISORY인데 `delta_candidates ≠ 0` 또는 sanitizer 심볼 TP 존재 | `GATE_REJECTED` |
| `WIKI:REGRESSION_NOT_MEASURED` | 필수 회귀 지표 `NOT_MEASURED` | `HELD`(거부 아님), 0으로 기록 금지 |
| `WIKI:DUPLICATE` / `WIKI:STALE` | 권위 Wiki에 동일 내용 / `authority_snapshot_digest`·`base_authority_digest` 불일치 | `GATE_REJECTED` / 재생성 필요 |
| `WIKI:PROMOTION_MISMATCH` | PR diff ≠ applier 출력, 권위 경로 밖 변경, head 승인 아님 | 머지 차단(필수 체크 실패) |
| `WIKI:PROMOTION_DRIFT` | 머지 후 merge commit 재검증 실패 | `PROMOTED` 미설정, owner 처리 |
| `WIKI:TERMINAL_UNIT` | TERMINAL 유닛에 lesson link | `GATE_REJECTED` |
| `WIKI:CAP_EXCEEDED` | run당 제안 상한(5) 초과 | 상한 이후 제안 폐기, 개수 기록 |
| `WIKI:CONSOLIDATOR_FAILED` | provider 오류·비JSON 출력 | 제안 0, run 기록에 `NOT_MEASURED`, 권위 Wiki 무변경 |

모든 실패는 권위 Wiki를 바꾸지 않는다(부분 쓰기 없음).

## 9. 테스트 시나리오 (모두 오프라인·결정론·provider 호출 0, fake judge/Consolidator 출력·fixture 회귀 결과 사용)

### Part A (`tests/stage_ii/agent_judgment/`)

fixture 전제(GB, §6.3 우선순위 3): 기대가 하향 `INCONCLUSIVE`인 시나리오(T-A2·A3·A5·A6·A9·A19~A26·A29~A34)는 시나리오의 결함 링크와
함께 유효 등급 링크 ≥1(예: T-A1의 유효 `INPUT_AT_SOURCE`, 또는 OBSERVED witness 사실의 유효 `ATTEMPT_UNRESOLVED`)을 포함한다. 그
유효 링크를 뺀 변형은 판정 없음 `NO_GROUNDED_BASIS`이며 T-A27·T-A35·T-A37이 검증한다.

| ID | 시나리오 | 기대 |
| --- | --- | --- |
| T-A1 | CONFIRMED + `INPUT_AT_SOURCE`(OBSERVED source, 주입 I1, source locus·I1 토큰 도달 레코드 → `INPUT_REACHED`) + `EFFECT_AT_SINK`(OBSERVED sink, 같은 I1, `path_refs` = source→sink OBSERVED `FLOW_EDGE` 연속 연쇄, sink locus·I1 토큰 효과 레코드 → PRESENT) + Critique KEEP | `CONFIRMED`, `GRAPH_GROUNDED_JUDGMENT`, `NOT_CONSULTED`, codes 없음 |
| T-A2 | CONFIRMED인데 basis가 관측 없는 링크(`ATTEMPT_UNRESOLVED`, `observation_ref=None`)와 관측 누락 `EFFECT_AT_SINK`뿐(정적 사실만) | `INCONCLUSIVE` / `NO_RUNTIME_EVIDENCE` |
| T-A3 | CONFIRMED, basis 중 한 링크의 사실이 `AGENT_PROPOSED` bridge / `INFERRED` / 미발급(`HOST_VALIDATED` 투영 `None`), 나머지는 유효 등급 링크(fixture 전제) | 각각 `INCONCLUSIVE` / `LOAD_BEARING_UNGRADED`. 전 링크가 미등급인 변형은 T-A37 |
| T-A4 | 같은 bridge를 `context_refs`로만 인용 + T-A1 basis(경로는 bridge 없이 OBSERVED edge만으로 이미 연속) | `CONFIRMED`(context bridge는 결과에 무영향) |
| T-A5 | 다른 attempt의 관측 ref, 다른 후보의 fact id | `INCONCLUSIVE` / `CITATION_UNRESOLVED` |
| T-A6 | **무관 정당인용**: OBSERVED 사실이지만 `fact_role=CONTEXT`(witness 밖 sink)를 `EFFECT_AT_SINK`로 인용 | `INCONCLUSIVE` / `EFFECT_MISMATCH` + `SINK_UNGROUNDED` |
| T-A7 | blind 클래스(응답 무반영)에서 witness sink locus·주입 토큰을 가진 IAST 이벤트를 OBSERVED witness sink에 `EFFECT_AT_SINK`로 결속(경로·source 도달은 T-A1과 같음) | `CONFIRMED`, `sensor_trust=IN_PROCESS_UNATTESTED` (PITFALLS 확정-4 회귀) |
| T-A8 | **호스트 class-policy 레코드가 유효**하고 `confirmed_meaning=unobservable`인 클래스에서 REFUTED — (i) 근거 완비, (ii) 관측 누락, (iii) 인용 미해석, (iv) Critique REJECT | 모두 `UNOBSERVABLE`, `host_basis_refs` = 그 CLASS_POLICY 레코드, codes에 `NO_OBSERVATION_CHANNEL` 포함. (i)은 `AUTO`, (ii)~(iv)는 `JUDGE_BASIS_INVALID` → `NEEDS_REVIEW`. class-policy 레코드가 무효인 경우는 T-A36 |
| T-A9 | Critique REJECT / REQUEST_RETEST / 해시 미바인딩 | `INCONCLUSIVE` `CRITIQUE_NOT_KEEP` / `INCONCLUSIVE` `CRITIQUE_RETEST` + loop `replan` / `CRITIQUE_UNBOUND` |
| T-A10 | 게이트 단조성: 4 verdict × 규칙 실패 부분집합 전수(G0b·P1 포함) × 유효 링크 수 {0, ≥1} | 결과 verdict가 judge 주장보다 강한 경우 0, 결과가 §6.3 우선순위와 정확히 일치, G0b 실패 시 verdict 발급 0, 우선순위 2 외 유효 링크 0이면 verdict 발급 0(`NO_GROUNDED_BASIS`), 발급된 모든 `JudgedFinalVerdictV1`이 GB 충족 |
| T-A11 | 스위치 off(기본) | ② `decide()` 호출 0(spy), `NOT_CONSULTED` |
| T-A12 | 스위치 on, 계측 가능 클래스, 오라클 CONFIRMED = judge CONFIRMED | `ORACLE_CORROBORATED`, `AGREES`, ref 등록 일치 |
| T-A13 | 스위치 on, 오라클 REFUTED vs judge CONFIRMED | verdict `CONFIRMED` 유지, `DISAGREES`, `NEEDS_REVIEW`/`ORACLE_DISAGREEMENT` |
| T-A14 | 스위치 on, 오라클 미지원 모드 또는 `expected_sink` null | 호출 0, `NOT_CONSULTED` |
| T-A15 | judge 입력 번들에 오라클 verdict 필드 부재(스키마 필드 집합 검사) | 통과 |
| T-A16 | loop signal 표: 4 verdict × 예산 경계, INCONCLUSIVE 예산 소진, 판정 없음(`NO_GROUNDED_BASIS`) | §6.5와 정확히 일치, `REFUTED` 변환 0, 판정 없음은 loop signal 미산출·`INCONCLUSIVE` 예산 소비 0 |
| T-A17 | 정적: judge/Critique 출력 스키마에 `grade`/`issued_by`/`provenance`/`fact_role` 없음, judge 모듈의 ① capability·`issue_stamp` 접근 0, ② `EvaluationOutputV2` import 0, 저장소 생성 함수가 역직렬화 입력을 받지 않음 | 통과 |
| T-A18 | 회귀: `combine_runtime_final_verdict_v2`·`combine_runtime_final_verdict_v3`·② 테스트 스위트 | 바이트·해시 불변, 전부 green |
| T-A19 | REFUTED에 그래프 근거 없음(basis가 `ATTEMPT_UNRESOLVED`만) | `INCONCLUSIVE` / `REFUTATION_UNGROUNDED` |
| T-A20 | REFUTED, witness sink 2개 중 1개만 `NO_EFFECT_AT_SINK` | `INCONCLUSIVE` / `REFUTATION_UNGROUNDED` |
| T-A21 | REFUTED, 해당 sink 채널이 그 attempt에서 비활성(호스트 유도 `NO_CHANNEL`)인데 `EFFECT_ABSENT` 주장 | `INCONCLUSIVE` / `EFFECT_MISMATCH` |
| T-A22 | `vuln_class`가 후보 클래스와 다름(다른 클래스로 확정 시도) | `INCONCLUSIVE` / `CLASS_MISMATCH` |
| T-A23 | `claimed_effect=EFFECT_PRESENT`인데 호스트 유도 `EFFECT_ABSENT` / `EFFECT_NOT_DERIVABLE` | `INCONCLUSIVE` / `EFFECT_MISMATCH` |
| T-A24 | 유효 OBSERVED stamp를 다른 fact_id 또는 다른 content_hash 사실에 재부착 | `INCONCLUSIVE` / `EVIDENCE_UNBOUND` |
| T-A25 | 모델 JSON에 CPG flow 형식(`provenance: "OBSERVED"`)을 모방한 사실을 basis로 인용 | 저장소 `AGENT_INPUT`·`AGENT_PROPOSED`, `INCONCLUSIVE` / `LOAD_BEARING_UNGRADED` |
| T-A26 | 등록 후 사실 `content` 변조(재계산 hash 불일치) | `INCONCLUSIVE` / `EVIDENCE_UNBOUND` |
| T-A27 | judge INCONCLUSIVE, basis 링크가 모두 미해석 | 판정 없음 `BOUNDARY_FAILURE` / `NO_GROUNDED_BASIS`, `JudgedFinalVerdictV1` 0, 경계 기록 codes에 `CITATION_UNRESOLVED`·`INCONCLUSIVE_UNGROUNDED` |
| T-A28 | 같은 basis에서 `causal_rationale`·`alternative_explanations`를 임의 텍스트(빈 문자열 포함)로 교체(property) | 게이트 결과·codes 불변 |
| T-A29 | UNOBSERVABLE 주장, 클래스 채널 존재(class-policy `confirmed_meaning≠unobservable`)·attempt 채널 활성 | `INCONCLUSIVE` / `UNOBSERVABLE_UNJUSTIFIED` |
| T-A30 | **미등급 bridge 경로**: CONFIRMED, 양끝 source·sink OBSERVED·관측 유효, `path_refs` 중 1개가 `AGENT_PROPOSED` bridge / `INFERRED` graft edge | `INCONCLUSIVE` / `LOAD_BEARING_UNGRADED` + `PATH_UNGROUNDED` |
| T-A31 | CONFIRMED, (i) `path_refs` 비어 있음, (ii) edge 간 끊김(간극을 잇는 bridge는 `context_refs`에만), (iii) 경로에 `FLOW_EDGE` 아닌 사실, (iv) 경로 끝이 다른 sink 노드 | 모두 `INCONCLUSIVE` / `PATH_UNGROUNDED` |
| T-A32 | **무관한 효과**: CONFIRMED, 경로·source 도달 유효, 같은 attempt의 효과 레코드가 (i) 다른 sink locus, (ii) 다른 주입 토큰, (iii) 토큰 없음; (iv) `INPUT_AT_SOURCE`(I1)와 `EFFECT_AT_SINK`(I2)가 각자 유효하나 다른 주입 | (i)~(iii) `INCONCLUSIVE` / `EFFECT_MISMATCH` + `SINK_UNGROUNDED`, (iv) `INCONCLUSIVE` / `CAUSAL_UNBOUND` |
| T-A33 | `INPUT_AT_SOURCE`가 요청 전송·실행 기록만 있고 source 도달 레코드 없음(`INPUT_REACHED` 주장, 호스트 `INPUT_NOT_OBSERVED`) — CONFIRMED / REFUTED 각각 | `INCONCLUSIVE` / `EFFECT_MISMATCH` + `SOURCE_UNGROUNDED` / `EFFECT_MISMATCH` + `REFUTATION_UNGROUNDED` |
| T-A34 | 위치 없는 채널만(응답 마커·OOB, 주입 토큰 일치)을 `EFFECT_AT_SINK`로 인용 | `INCONCLUSIVE` / `EFFECT_MISMATCH` + `SINK_UNGROUNDED` (`EFFECT_UNATTRIBUTED`) |
| T-A35 | judge INCONCLUSIVE, basis 링크가 해석·결속은 되지만 사실이 전부 `INFERRED`·`AGENT_PROPOSED` — (i) 그대로, (ii) OBSERVED witness 사실을 `context_refs`에만 추가 | 둘 다 **`INCONCLUSIVE` 미발급**: 판정 없음 `BOUNDARY_FAILURE` / `NO_GROUNDED_BASIS`, `JudgedFinalVerdictV1` 0, 경계 기록 codes `INCONCLUSIVE_UNGROUNDED`·`LOAD_BEARING_UNGRADED`, loop signal 미산출. (iii) 대조: (i)에 OBSERVED witness 사실의 유효 `ATTEMPT_UNRESOLVED` 링크 1개를 basis로 추가 → `INCONCLUSIVE`, codes `LOAD_BEARING_UNGRADED` |
| T-A37 | **무근거 하향(우선순위 3)**: 유효 basis 링크 0인 (i) CONFIRMED(전 링크 `INFERRED`·`AGENT_PROPOSED`·미발급), (ii) REFUTED(클래스 채널 존재, 전 링크 미등급), (iii) UNOBSERVABLE(G0b 유효·`confirmed_meaning=unobservable`, `NO_CHANNEL_AT_SINK`가 `INFERRED` sink 사실 — 전 링크 미등급), (iv) CONFIRMED(전 링크 미해석 또는 결속 실패), (v) CONFIRMED + Critique REJECT·전 링크 미등급, (vi) UNOBSERVABLE(G0b 유효·`confirmed_meaning≠unobservable`(클래스 채널 존재), 전 링크 미등급) | (i)·(ii)·(iv)·(v)·(vi): **`INCONCLUSIVE` 미발급**, 판정 없음 `BOUNDARY_FAILURE` / `NO_GROUNDED_BASIS`, 실패 코드 전부 경계 기록에 보존, loop signal 미산출. (iii): 우선순위 2(GB (b)) → **`UNOBSERVABLE` 발급**(경계상태 아님), `host_basis_refs` = 그 CLASS_POLICY 레코드, loop signal `escalate`, codes에 `LOAD_BEARING_UNGRADED`, `JUDGE_BASIS_INVALID` → `NEEDS_REVIEW`, verdict 집계에 포함. 대조: (i)·(ii)·(iv)·(v)·(vi) 각각에 유효 등급 링크 1개 추가 → `INCONCLUSIVE`(하향), (iii)에 추가해도 `UNOBSERVABLE`. 대조: CLASS_POLICY 레코드 무효(부재·변조)인 (iii) 변형은 `CLASS_POLICY_UNRESOLVED`(T-A36). 대조: T-A8(iii)(class-policy 근거 유효 REFUTED, 전 링크 미해석)은 우선순위 2로 `UNOBSERVABLE` 유지 |
| T-A36 | 호스트 CLASS_POLICY 레코드 (i) 부재, (ii) 등록 후 content 변조, (iii) 카탈로그 digest가 sealed run pin과 불일치, (iv) judge가 `AGENT_INPUT` class-policy 모양 dict 제시 — judge verdict 4종 각각, 특히 REFUTED | (i)~(iii) 판정 없음 `BOUNDARY_FAILURE` / `CLASS_POLICY_UNRESOLVED`, `UNOBSERVABLE` 발급 0. (iv)는 저장소 `AGENT_INPUT`이라 G0b 입력이 되지 않음(호스트 레코드로만 판정) |

### Part B (`tests/memory/`)

| ID | 시나리오 | 기대 |
| --- | --- | --- |
| T-B1 | dev 대상 번들 → fake Consolidator가 PITFALL_ADD 1건 | `READY_FOR_REVIEW`, 격리 위치에만 파일, 권위 파일 바이트 불변 |
| T-B2 | `heldout_frozen`/`heldout_reserved`/미등록 대상 번들 | `WIKI:TARGET_NOT_DEV` 또는 `TARGET_UNRESOLVED`, Consolidator 호출 0(spy) |
| T-B3 | 제안 텍스트에 대상 slug·별칭·저장소 경로·후보 id 포함 | `WIKI:NOT_GENERAL` |
| T-B4 | RECIPE_PATCH가 `expected_sink`/`confirmed_meaning`/`static_discovery` 변경 시도 | `WIKI:CLASS_AUTHORITY` |
| T-B5 | idiom에 `;` 또는 `"` 포함 | `WIKI:RECIPE_INVALID`(④ `RECIPE_IDIOM_UNSAFE` 보존) |
| T-B6 | ADD_SANITIZER: (i) 직결 FP 없음, (ii) 직결 FP 있음·sanitizer 심볼이 dev TP flow에 존재, (iii) 직결 FP 있음·TP 0·`delta_candidates=0`, (iv) 무관 FP 인용 | `EVIDENCE_UNLINKED` / `REGRESSION_FAILED` / `READY_FOR_REVIEW` + `NARROWING_REQUIRES_EVIDENCE` / `EVIDENCE_UNLINKED` |
| T-B7 | TERMINAL 유닛 lesson link | `WIKI:TERMINAL_UNIT` |
| T-B8 | 권위 PITFALLS와 동일 문장 / 스냅샷 digest 불일치 | `DUPLICATE` / `STALE` |
| T-B9 | Consolidator가 비JSON·스키마 외 키·`provenance="confirmed"` 반환 | `CONSOLIDATOR_FAILED` 또는 `SCHEMA`, 권위 무변경 |
| T-B10 | applier: 승인된 PITFALL_ADD 적용 | 섹션 끝에 다음 번호·앵커로 추가, 기존 항목 바이트 불변, 빌더 `--check` green |
| T-B11 | applier: 승인된 RECIPE_PATCH 적용 | ④ loader 로드·compile 결정론(I5) 통과, 다른 recipe 바이트 불변 |
| T-B12 | 정적: self_evolution 모듈이 권위 경로에 쓰는 코드 0, ④ loader가 `wiki-proposals/`를 읽는 경로 0, Consolidator·번들러·게이트 모듈의 applier import·호출 0, applier가 도구 레지스트리에 없음 | 통과 |
| T-B13 | 상한 초과(기본 5) 제안 | 앞 5개만 처리, `CAP_EXCEEDED` 개수 기록 |
| T-B14 | 일반성 lint·오염 검사 상수 자체가 target-neutral(기존 isolation 테스트 확장) | 통과 |
| T-B15 | held-out run을 dev slug로 재표기(manifest slug=dev, origin·tree digest=held-out) / 같은 tree digest의 별칭 slug | `TARGET_NOT_DEV`(origin 해석 우선) |
| T-B16 | `ever_heldout` 대상이 dev로 이동: (i) 이동 전 sealed run, (ii) 이동 후 run이지만 계보에 이동 전 채점·라벨 포함, (iii) 이동 후 새 계보만, (iv) (iii) 학습 후 그 대상을 다시 `heldout_frozen`으로 지정하는 분할 행 추가, (v) (iv) 없이 그 대상으로 held-out manifest 작성·launcher 실행 | `TARGET_NOT_DEV` / `TARGET_NOT_DEV` / 허용 / `PARTITION_DEV_REENTRY`(모든 번들·held-out 평가 중단) / `HELDOUT:TARGET_EVER_DEV`, corpus 제공 0 |
| T-B17 | 계보에 held-out 조상 run 또는 `derived_from` held-out 대상 / 계보 항목 해석 불가 | `TARGET_NOT_DEV` / `LINEAGE_UNRESOLVED` |
| T-B18 | 분할 이력 과거 행 수정 | `PARTITION_HISTORY_REWRITTEN`, 번들 0 |
| T-B19 | 권위 레지스트리에 held-out 유닛 존재, PITFALLS에 held-out 출처 항목 존재 | Wiki 뷰에 held-out 유닛 id·필드·해당 PITFALLS 항목 0, 모델 입력 직렬화에 held-out 식별자 0 |
| T-B20 | 모델 입력(번들·뷰·`source_runs`) 어디든 held-out slug·run_id·라벨 digest 주입 | `INPUT_CONTAMINATED`, 호출 0 |
| T-B21 | REMOVE_IDIOM: fixture 회귀 `lost_tp=1` / `lost_tp=0, removed_fp=1` 직결 | `REGRESSION_FAILED` / `READY_FOR_REVIEW` + flag |
| T-B22 | ADD_SINK_IDIOM / NEW_RECIPE: 직결 FN 회복 / 회복 0 / `new_unlabelled` 과다 | `READY_FOR_REVIEW` / `REGRESSION_FAILED` / `READY_FOR_REVIEW` + `PRECISION_RISK` |
| T-B23 | 필수 회귀 지표 `NOT_MEASURED`(dev CPG 산출물·라벨 부재) | `HELD`, 지표는 `NOT_MEASURED`(0 아님) |
| T-B24 | NEW_RECIPE가 `dispatch`·`expected_sink` 비null·`confirmed_meaning≠unobservable`·sanitizer 포함 | `RECIPE_INVALID` 또는 `CLASS_AUTHORITY` |
| T-B25 | 승격 검증: PR diff에 applier 출력 외 hunk 추가 / 게이트 후 proposal 교체 / base 변경 / 승인 후 head 변경 | `PROMOTION_MISMATCH` / `PROMOTION_MISMATCH` / `STALE` / `PROMOTION_MISMATCH` |
| T-B26 | applier 직접 호출: `gate_result_hash`·`base_authority_digest` 불일치 | 쓰기 0, 오류 |
| T-B27 | held-out manifest: (i) 첫 `CORPUS_ACCESSED`/`RUN_STARTED` 기록 뒤(평가 실행·결과 열람 후 seal 직전)에 커밋된 manifest, (ii) manifest commit이 run `launch_commit`의 조상 아님·run에 `heldout_manifest_ref` 없음, (iii) 커밋된 manifest 없이 launcher 실행, (iv) manifest 커밋 후 필드 변경, (v) `RESULTS_DISCLOSED` 이후 재사용, (vi) disclosure 기록 과거 행 수정, (vii) manifest commit → 접근 → 실행 순서 정상 | (i)(ii) `HELDOUT:NOT_PREREGISTERED`, 결과 `exploratory` / (iii) corpus 제공 0 / (iv) 거부 / (v) `exploratory` 강제 / (vi) `HELDOUT:DISCLOSURE_LOG_REWRITTEN`, 그 manifest 측정 전부 `exploratory` / (vii) 사전등록 인정 |
| T-B28 | `ever_dev` 전파: dev 이력이 있는 대상과 (i) 같은 `tree_digest`의 별칭 slug, (ii) 같은 origin, (iii) `derived_from` 파생본(2단계 전이 포함)을 held-out으로 신규 등록 / 해당 대상에 manifest 작성; (iv) `ever_dev` 플래그를 `false`로 수기 변경 | (i)~(iii) `PARTITION_DEV_REENTRY` / `HELDOUT:TARGET_EVER_DEV`; (iv) 이력 재계산 불일치 `PARTITION_HISTORY_REWRITTEN` |

## 10. 완료 기준

1. 이 명세의 독립 Codex 재리뷰 Critical/High = 0(r4 재리뷰로 확인). §11 DECISION이 owner-RESOLVED 또는 명시적 DEFERRED(r2에서 충족, r3·r4 유지).
2. 구현 계획 작성 후 T-A1~A37, T-B1~B28 green, 영향 영역(②·①·④·⑤·Stage II 레거시) 회귀 green, 전체 스위트는 알려진 사전 실패 외 신규 실패 0.
3. 정적 경계 테스트(T-A17, T-B12, T-B14) green — 문서가 아니라 테스트로 권위 분리를 강제.
4. `git diff --check`, `python3 scripts/build_structure_docs.py --check`, `python3 scripts/build_experiment_registry.py --check` 통과.
5. 구조 문서(`docs/structure/src/modules/` 05·09: judge 확정 흐름·사실 저장소 결속, 08: Wiki 제안 격리·held-out 식별·승격 결속 경계) 반영(구현 단계, 코디네이터 Task).
6. 리빙문서 2종 delta는 work item 제안대로 코디네이터가 반영. `PITFALLS.md` 정합(§11 D-4)은 코디네이터 소유.
7. 라이브 측정(활성 라벨 전환 근거)은 별도 실험 유닛(PLANNED 행 선등록)으로, dev 대상 탐색 측정과 §5.10 manifest 기반 동결 held-out
   측정을 분리. 이 단위의 완료는 라이브 측정을 요구하지 않는다.
8. 승격 경로(applier 쓰기) 활성화는 §5.8-3의 브랜치 보호·owner 필수 리뷰가 저장소에 적용된 뒤에만. 그 전까지 제안 생성·게이트·
   `HELD`/`READY_FOR_REVIEW`까지만 동작한다.

## 11. DECISION (owner-RESOLVED / DEFERRED)

2026-11-14 코디네이터 결정 반영. RESOLVED 항목은 이 명세의 계약이며, 바꾸려면 amendment가 필요하다.

| ID | 질문 | 상태 | 결정 |
| --- | --- | --- | --- |
| D-1 | judge `CONFIRMED`에 ① `Provenance.CONFIRMED` stamp를 줄 것인가 | **owner-RESOLVED** | **아니오.** verdict 축과 provenance 등급 축 분리, ① 불변(`CONFIRMED` capability는 ② 전용) |
| D-2 | 오라클 `DISAGREES` 시 처리 | **owner-RESOLVED** | verdict 불변 + `NEEDS_REVIEW`(judge가 권위) |
| D-3 | 계측 가능 클래스에서 오라클 corroboration 기본 on? | **owner-RESOLVED** | **off**(DORMANT) |
| D-4 | PITFALLS 확정-1·4·5, 정적발견-3, 증거등급-1·2, 역할분할-3의 "오라클만 확정/Evaluation advisory" 서술 정합 | **코디네이터 소유** | 기존 번호·앵커 유지, 본문 "(② DORMANT 경로 한정, 활성 권위는 확정-7)" 주석 + 확정-7 신설(judge 권위·구조화 그래프 근거·게이트 하향만)을 코디네이터가 반영. 이 명세·work item 소유권 밖 |
| D-5 | Consolidator 모델·effort | **owner-RESOLVED** | judge와 다른 상위 모델 1개, 잠정 `gpt-5.6-sol@high`. 실험 유닛 `model_roles`에 고정 |
| D-6 | 제안 격리 위치·분할 파일 위치 | **owner-RESOLVED** | `docs/development/wiki-proposals/`, `docs/development/analysis-targets/target-partition.json`(held-out manifest는 같은 디렉터리 `heldout-manifests/`) |
| D-7 | 승격 교훈을 런타임 prompt에 주입(retrieval)? | **owner-RESOLVED** | **이 단위 제외.** 런타임 효과는 ④ recipe 경유만 |
| D-8 | Wiki 제안의 provenance 표현 | **owner-RESOLVED** | ① enum 값 `agent_proposed`를 라벨로 재사용, `ProvenanceStampV1` 아님, 발급자 `consolidator`는 ① 밖 |
| D-9 | run당 제안 상한, PITFALLS 섹션 신설 | **owner-RESOLVED** | 상한 5, 섹션 신설 불가 |
| D-10 | 활성 라벨 V2 → `JudgedFinalVerdictV1` 전환 | **DEFERRED (코디네이터 소유)** | 이 단위는 계약 + opt-in 경로까지만. 활성화는 구현·리뷰 완료 + dev 탐색 측정 + §5.10 사전등록 manifest 기반 동결 held-out 측정 1회 이상 후 owner 별도 결정(§1.4-4/5 서술 변경 동반) |
| D-11 | Agent-led Verification Authority Realignment(§1.4-5, `DEFAULT_INACTIVE`)와 관계 | **owner-RESOLVED** | 이 단위를 그 계약의 "Host는 의미 판정 안 함" 원칙을 계승하는 후속 활성 후보로 기록, 그 work item은 불변 |

## 12. Co-RedTeam(arXiv:2602.02164) 대비

| 요소 | Co-RedTeam | OpenCheck |
| --- | --- | --- |
| 반성 단계 | 완료 plan·실행 trace·evaluation feedback에서 LLM이 기억 합성 | **차용**: Consolidator가 `TrajectoryBundleV1`에서 교훈 정제 |
| 기억 기질 | 3계층 memory(pattern/strategy/technical action) + ChromaDB embedding 검색 | **교체**: LLM Wiki = ④ recipes(pattern) + PITFALLS(strategy/false lead) + 실험 레지스트리(계보·결과). 벡터 DB 없음 |
| 쓰기 권한 | 합성 결과를 바로 저장·재사용 | **추가**: `agent_proposed` 격리 + 결정론 게이트·dev 회귀 + owner 승인 머지(diff 결속) 전 비권위 |
| 일반화 | 명시 규율 없음 | **추가**: origin·계보 기반 dev 학습, held-out 동결·역류 금지·사전등록 manifest, 일반성 lint, `exploratory_only` |
| technical action(명령·스크립트) 기억 | 저장·재사용 | **제외**: 모델 생성 명령 재사용 금지(§1.4-2, standalone 매핑 §4.6) |
| 확정 | Evaluation agent 판단 | judge 판단 + 구조화 그래프 근거 결속 게이트(§6.3) + 선택 오라클 신호 |

## Amendment — 2026-11-14: Part A 구현 반영 (fact-record 결속 강화)

Part A 구현·독립 Codex 리뷰(C/H=0)에서 확정된 계약 정밀화. 기존 §6.2/§6.3와 충돌하지 않는 강화:

- **§6.2/§7 S-A8 결속 앵커 = 호스트 `GraphFactRecordV1`의 불변 `(fact_id, content_hash, issuance_path)`** (stamp 정규 정체성 아님). ① stamp는 `{grade, issued_by}`만 인증하고 사실에 결속되지 않으므로, 등급 결속은 호스트 저장소의 fact 레코드가 소유한다. STAMP_ISSUED는 등록 시 stamp를 그 레코드의 `(fact_id, content_hash)`에 1회 pin하며, 복사·재부착(다른 fact_id/role/candidate/신규 저장소)은 `EVIDENCE_UNBOUND`.
- **§6.3 P1/B-C 경로 강화 (S-A9):** `CONFIRMED` 경로의 `FLOW_EDGE` 사실은 **`PRODUCER_BOUND_ISSUANCE`**(`CPG_PROJECTION`/`GRAFT_PROJECTION`/`DERIVATION_PROJECTION` — `producer_ref`=CPG run digest 등에 결속)로 `OBSERVED` 성립한 것만 경로 링크로 인정한다. `STAMP_ISSUED` stamp는 ① 복사본과 데이터상 구분 불가하므로 경로 `FLOW_EDGE`의 근거가 될 수 없다(`PATH_UNGROUNDED`). STAMP_ISSUED는 SOURCE/SINK/CONTEXT 등 비-경로 역할에서는 §6.2대로 유효하다. 이로써 copy/동일객체를 가짜 간선·신규 저장소에 붙인 CONFIRMED 위조가 구조적으로 불가하다.
- 교차프로세스 경계 위조 방어는 명세대로 ① §8.1 로드맵 잔여다(같은 프로세스 내 copy·재부착·신규저장소 재바인딩은 위 fact-record 앵커로 차단됨).

구현 상태: **Part A `IMPLEMENTED`** (src/opencheck/stage_ii/agent_judgment/, additive·활성 라벨 V2 불변 D-10 DEFERRED, T-A1~A37 + 위조 회귀 green). Part B(self_evolution)는 후속.

## Amendment — 2026-11-14: Part B 구현 반영 (held-out 동결 tamper-evidence 강화)

Part B 구현·독립 Codex 리뷰(C/H=0, held-out 무결성 6라운드)에서 확정된 계약 정밀화. 기존 §5~§7과 충돌하지 않는 fail-closed 강화:

- **§6.7/§5.10 ADVISORY·측정 결속**: `WikiProposalV1`에 호스트 계산 `changed_candidates`(= after △ before 후보 대칭차) 추가. ADVISORY/축소 변경은 `lost_tp==0`(숨긴 TP 0) **그리고** 후보 집합 불변일 때만 `READY_FOR_REVIEW`; `lost_tp>0`이면 `GATE_REJECTED(REGRESSION_FAILED)`, 측정 불가(`NOT_MEASURED`)면 `HELD`. `assess_measurement`는 호출자 제공 목록이 아니라 **저장소 루트 전체**(전 manifest/disclosure)를 입력으로 받는다(root 기반 시그니처).
- **§5.10 사전등록 결속**: run이 preregistered_heldout이려면 `run.impl_revision ∈ manifest pinned arm` ∧ origin/revision/tree digest = `manifest.target` ∧ `experiment_unit_id = manifest.unit` 전부 일치해야 한다. 불일치는 `NOT_PREREGISTERED`(fail-closed).
- **§5.5 dev 뷰 fail-closed**: `_source_is_dev`는 모든 참조가 dev 계보로 **적극 해석될 때만** 통과한다. 미등록·미해석·held-out·출처미상 토큰은 비-dev(Consolidator 입력 제외).
- **§5.9/§5.10 held-out 동결 tamper-evidence(핵심)**: held-out/`ever_dev`·disclosure 선행접근 판정은 **모든 ref(reflog 포함)·모든 경로·모든 커밋**의 블롭을 `--no-replace-objects` + `GIT_NO_REPLACE_OBJECTS=1` + 빈 graft로(즉 git replace/grafts/shallow·env 오버레이를 무력화한 실 object graph에서) 조회하며, `refs/replace`·`info/grafts`·`shallow` 등 object-치환 오버레이가 존재하면 `refs_unresolved=True`(fail-closed). **대상 동일성은 §5.9 identity closure**(key·slug·별칭·origin repo·tree digest·`derived_from`·transitive)로 판정한다. **partition 블롭의 식별은 production 로더(`load_model(TargetPartitionV1)`)가 전체 또는 JSONL 줄을 받아들이는지로만 결정**하고, 로더가 받아들이지 않는 블롭(마커 단순 언급·우연 JSONL·Markdown·손상 비-partition)은 partition이 아니다(거짓양성 없음). disclosure는 어느 ref든 커밋된 버전이 현재 상태에 줄-prefix로 보존돼야 하며(삭제·변조 → `DISCLOSURE_LOG_REWRITTEN`), 관련 경로 dirty면 `heldout_record_uncommitted`로 fail-closed; launcher는 접근 disclosure를 **원자적으로 커밋·검증한 뒤에만** corpus를 내준다.
- **잔여(명시)**: 전체 이력 force-rewrite + reflog expire + gc로 원본 dev 블롭 자체를 제거하는 것은 git-local 한계이며 §5.7 "manifest·disclosure·partition은 사람 커밋으로만 변경" 신뢰경계 + §5.8-3 브랜치 보호로 커버되는 로드맵 잔여다(검출 가능한 삭제·위조·다른 ref·rename·evil-merge·reflog·replace/graft 은닉은 위에서 전부 fail-closed).

구현 상태: **Part B `IMPLEMENTED`** (src/opencheck/memory/, applier `PROMOTION_WRITE_ENABLED=False`로 비활성(§10-8), 격리 제안만, T-B1~B28 + held-out tamper 회귀 green, Codex C/H=0). Agent-Judgment Part A+B 완료.
