# 모듈 설계 문서 (contract authority)

OpenCheck 파이프라인은 번호가 붙은 모듈 10개로 나뉜다. 모듈마다 같은 ID로 문서 두 개가 있다.

| 문서 | 위치 | 독자 | 담는 것 |
|---|---|---|---|
| **설계 문서** | `docs/design/NN-<slug>.md` | 구현 에이전트 | 계약·알고리즘·불변식·오류·테스트·구현 단계. 이 문서만 받고 구현할 수 있어야 한다 |
| **구조 페이지** | `docs/structure/` (원본 `docs/structure/src/NN-<slug>.html`) | 프로젝트 밖 사람 | 무엇을 하는지, 알고리즘, 어떤 실험·결정이 이 구조를 낳았는지, 버린 대안, 현재 상태 |

방향 권위는 [결정사항](../OpenCheck_OSS_분석_파이프라인_결정사항.md), 현재 상태 권위는
[현재 구현 상태](../현재_구현_상태.md)다. 규칙 전문은 [AGENTS.md](../../AGENTS.md)의
"Module design documents and structure documents"와 "Module design document rule"이다.

## 핵심 원칙 — 에이전트 중심, 결정론 아님

OpenCheck는 **에이전트 중심** 보안 분석 도구이고 **결정론 분석기가 아니다**. 보안 판단(어디를 볼지, 무엇이 후보인지,
등급·신뢰도, 반박으로 죽일지)은 전부 에이전트(recon · Analysis · Critique · Orchestrator)가 한다. 누가 무엇을 정하는지는
[결정사항 §2.4](../OpenCheck_OSS_분석_파이프라인_결정사항.md#24-에이전트가-탐색판단처분을-정하고-코드는-형식만-본다-소유자-결정-2026-11-19)가 권위다:
어떤 영역을 볼지는 recon, 어디서 무엇을 읽을지와 언제 멈출지는 Analysis(Critique의 반박을 더 반박할 수 없다고 판단할 때), sink→source 역추적은 Critique,
처리 순서와 최종 처분은 Orchestration이 정한다. 보안 판단을 결정론 코드로 옮기는 설계(결정론 등급기, 결정론 기각 검증기, "그래프가 FP를 정한다")는
계약 밖이다. 최종 TP/FP 확정은 Stage 2 동적 확정의 몫이다.

**호스트는 최소로 둔다(§2.4 마지막 항목).** 신뢰도는 하네스로 올린다. 호스트 코드는 다음 여섯 가지뿐이다.

1. **세션 러너**(08): strict_room 호출, `lookup` 호스트 도구 실행, 세션 누적(넘칠 때만 압축), 최종 응답의 형식 검사.
2. **호스트 도구 다섯 개**(08): 고정 스냅샷 위의 `ls`·`grep`·`read`·`defs`·`refs`(이어 받기 커서, `defs` 좌표 M4 포함).
3. **역할별 출력 스키마와 인용 참조 검사**(각 역할 모듈 + 07 `verify_citations`): 형식·참조·인용만 본다. 어기면 같은 세션에 거부 항목 하나가 돌아가고
   에이전트가 고친다. 호스트는 항목을 고치거나 버리거나 강등하지 않는다.
4. **파이프라인**(07): recon → Orchestration 루프(단위별 Analysis, 후보별 Critique ↔ REFINE 교환, 처분) → 런 닫기 → 커버리지 목록 → 보고·인계.
5. **클린룸**(08): `strict_room.py` 그대로, 경계 사건은 런 구동기 한 곳에서 런을 멈춘다.
6. **런 토큰 상한 하나**(08): 호출 전 추정으로 검사하고, 거부되면 런이 `BUDGET_EXHAUSTED`로 멈춘다. 멈춤의 판단이 아니라 비용 안전장치다.

그래프 버전·연결 멤버십, 예약, 합법성·처분 전제 표, 영수증·대조표, 압축 크기 증명, 세션별 턴·허용량 상한, 옛 경로를 살리는 단계별 이전은 두지 않는다.
후보의 source→sink 연결은 에이전트가 낸 인용 사슬이고, 코드는 그 구조와 인용만 확인한다.

## 모듈

| ID | 모듈 | 주요 코드 (S1 목표) | 상태 |
|---|---|---|---|
| [01](01-intake-inventory.md) | 대상 수집과 구조 인벤토리 (L0) | `core/repo_map.py`(+ `parser_line_map`), `core/surface_inventory.py`(신규, recon digest 재료), `graph/joern_projection.py`, `graph/repo_graph.py`, `graph/cpg/` | PARTIAL |
| [02](02-threat-models.md) | 담당별 위협모델과 유형별 playbook | `threat_models/`, `playbooks/`, `threat_models/knowledge.py`, `agents/harness/*.md`(설치) | PARTIAL |
| [03](03-recon-coverage.md) | recon 에이전트와 커버리지 목록 | `agents/recon.py`·`agents/harness/recon.md`(신규), `core/dispatch.py`(`place_units`), `core/reconcile.py`(`coverage_list`) | SPECIFIED |
| [04](04-analysis-agent.md) | Analysis 에이전트: 도구로 탐색하는 세션 (L2) | `agents/analysis.py`, `agents/harness/analysis.md`·`refine.md`, `core/discovery.py` | PARTIAL |
| [05](05-footprint-graph.md) | 족적 기록과 세션 기억 | `core/footprint.py`, 세션 기억(08 러너 안) | PARTIAL |
| [06](06-critique-refine.md) | Critique와 Analysis 왕복 (L3) | `agents/critique.py`, `agents/refine.py`, `agents/harness/critique.md` | PARTIAL |
| [07](07-orchestration.md) | Orchestration 에이전트 · 파이프라인 · Evidence Verifier | `agents/orchestrator.py`(런 구동기 + Orchestration 에이전트), `agents/harness/orchestration.md`(신규), `core/state_policy.py`, `core/evidence_verifier.py` | PARTIAL |
| [08](08-budget-clean-room.md) | 호스트 읽기 도구·세션 러너·런 상한·클린룸 | `core/metered_view.py`, `core/ledger.py`, `agents/session.py`(신규), `evaluation/harnesses/egv/strict_room.py`(변경 없음) | PARTIAL |
| [09](09-scoring-experiments.md) | 채점과 실험 (L4) | `evaluation/scoring/static_domain/` | PARTIAL |
| [10](10-stage2-dynamic.md) | Stage 2: 동적 확정 (코어 밖) | 없음 (`evaluation/scoring/static_domain/stage1_run.py`가 인계 파일 생성) | OUT_OF_CORE |

코드 경로는 `src/opencheck/` 기준이다(`evaluation/`은 저장소 루트 기준). 상태는 지금 코드 기준이다: 단계 ①~③(`21a3d017`)이 구현됐고, 결정사항 §2.4의
최소 호스트 설계는 구현 단위 S1(아래)로 설계만 있다.

## 인프라 설계 (파이프라인 모듈 아님)

| 문서 | 내용 |
|---|---|
| [infra/cpg-substrate.md](infra/cpg-substrate.md) | Joern CPG 기질 (01·04가 선택 도구로 씀) |
| [infra/provenance.md](infra/provenance.md) | 근거 출처 enum (`graph/schema/provenance.py`) |
| [infra/experiment-registry.md](infra/experiment-registry.md) | 실험 유닛 + 생성 인덱스 |
| [infra/self-evolution.md](infra/self-evolution.md) | LLM-Wiki 자기진화 메모리 (`memory/`) |
| [infra/egv-harness.md](infra/egv-harness.md) | Evidence-Graded Verification 실험 하네스 (08 클린룸의 원천) |

## 설계 문서 템플릿

모든 `NN-<slug>.md`는 아래 절을 이 순서로 가진다. 해당 없는 절은 "해당 없음 — 이유"로 쓴다(빈 절 금지).

1. **목적과 책임** — 한 문단. 이 모듈이 판단하는 것(에이전트)과 집행하는 것(호스트)을 구분한다.
2. **범위** — 포함 / 제외.
3. **현재 상태와 목표 간극** — 구현된 것(파일·함수), 남은 것, 대체·삭제 대상.
4. **입력·출력 계약** — 타입 이름, 필드, 허용 값, 한도, 코드 위치. 다른 모듈과 공유하는 타입·어휘는 소유 모듈에서만 정의하고 나머지는 링크한다.
   import 순환 때문에 코드 위치가 소유 모듈 밖이면 아래 표에 소유와 코드 위치를 따로 적는다. 재export는 정의가 아니다. 다른 모듈이 같은
   값 집합을 쓰면 로컬 리터럴로 다시 적지 않고 import한다. 이름이 같은 다른 타입(예: `scoring.CandidateV1`)은 늘 접두어로 구분한다.
5. **알고리즘과 데이터 흐름** — 단계별. 에이전트 판단 단계와 호스트 집행 단계를 표시한다.
6. **보안 불변식**
7. **오류 처리** — 실패 유형별 동작(fail-closed / 보존 / typed gap).
8. **다른 모듈과의 인터페이스** — 의존하는 모듈, 제공하는 것.
9. **테스트 시나리오** — 오프라인(가짜 LLM)으로 검증 가능한 것과 실 LLM이 필요한 것을 구분.
10. **구현 단계** — 에이전트에게 맡길 단위마다 Target / Change / Constraints / Ownership / Observable acceptance.
11. **완료 기준**
12. **결정 기록** — 결정, 근거(실험 유닛·kill-test·PITFALLS 링크), 버린 대안. 한 결정당 몇 줄. 날짜별 서술 금지.

`## Amendment` 절을 쓰지 않는다. 바뀐 계약은 해당 절의 문장을 제자리에서 고친다.

## 공유 타입의 소유 모듈

| 타입·어휘 | 소유 | 코드 |
|---|---|---|
| `PinnedSnapshot`, `RepoInventoryV1`, 디코드·줄 규칙 `decode_served`, 파서 줄 대응표 `parser_line_map`(M4), `RepoMapV1`, `SurfaceInventoryV1`(recon digest 재료) | 01 | `core/repo_map.py`, `core/surface_inventory.py` |
| 위협모델 v2, playbook(필수 절 `## Recon cues`), `CLAIM_MUST_CITE`/`CLAIM_CEILING`, 엣지·등급 단일 규약(HA5), 공유 문장(유형별 방법 문장, 언어 기록 문장), `render_threat_model_section`, 로더 `load_harness(role)`(`recon`·`analysis`·`refine`·`critique`·`orchestration`)·`load_playbook`, harness 파일 설치 | 02 | `threat_models/`, `threat_models/knowledge.py`, `agents/harness/` |
| recon 턴(`lookup`·`plan`), `ReconPlanV1`(`ReconUnitV1`·`NotPlacedV1` …), `check_recon_plan`, `SurfaceUnitV1`·`place_units`, `CoverageListV1`·`coverage_list` | 03 | `agents/recon.py`, `core/dispatch.py`, `core/reconcile.py` |
| `CandidateV1`(유일한 버전 payload = 받아들인 `EmitCandidateV1` 필드 + `id`, `link` — 에이전트가 고른 순서 있는 노드·엣지, `gate`)와 투영 `candidate_view`, `CandidateGateV1`, `EdgeProvenance`, `ClaimedGrade`, Analysis 턴(`lookup`·`emit`·`done`, REFINE 모드 `lookup`·`answer`·`unresolved`·`concede`), Analysis 세션 결과 | 04 | `core/discovery.py`, `agents/analysis.py` |
| 족적 기록(`FootprintNodeV1`/`FootprintEdgeV1`/`FootprintGraphV1`, 상태 연산, `parse_node_id`, `summarize`), 압축 요약 규칙, 공유 `## AFTER COMPACTION` 문단 | 05 | `core/footprint.py` |
| Critique 턴(`lookup`·`verdict`), 판정 어휘 `CritiqueVerdict`의 의미, 판정 스키마·인용 규칙, 역추적 기록, `CritiqueFindingV1`, `RefineRequestV1`·`RefineOutcomeV1`·`point` 어휘, `run_refine` | 06 | `agents/critique.py`, `agents/refine.py` (`CritiqueVerdict` 코드 위치만 `core/state_policy.py`) |
| `TerminalDisposition`(유일한 정의, 값 불변), `RunStatus`, `CallPhase`·`PhasedLlm`, Orchestration 턴(`decide`·`close_run`)과 액션(`analyze`·`critique`·`refine`·`dispose`), 런 보기, 런 기록, 정지 처리기, `CitationV1`·`verify_citations` | 07 | `core/state_policy.py`, `agents/orchestrator.py`, `core/evidence_verifier.py`, `PhasedLlm`만 `evaluation/scoring/static_domain/pipeline.py` |
| 호스트 도구 다섯 개와 이어 받기, `lookup` wire·결과 렌더, 증거 키(`path:`·`dir:`·`line:<n>:<path>`)와 세션별 노출 장부, 세션 id 철자(`recon`·`a-<unit_id>`·`c-<candidate_id>`·`orch`), 인용의 참조 계약 "보인 구간"(줄의 앞 `LINE_TEXT_MAX`자), 공유 TOOLS 지시문 블록(인용 규칙 포함, 유일한 문장), 세션 러너 `run_session`·`SessionV1`·거부 항목, `RunBudget`과 그 값 출처(상수 `MODEL_CONTEXT_TOKENS`·`REPLY_RESERVE_TOKENS`), strict_room 호출 계약, 경계 신호 `CleanRoomBreach`·`breach_of` | 08 | `core/metered_view.py`, `core/ledger.py`, `agents/session.py`, `evaluation/harnesses/egv/strict_room.py`, `CleanRoomBreach`만 `agents/prompt_common.py`, `breach_of`만 `pipeline.py` |
| `ScoringV1`(`scoring.CandidateV1` — 04의 `CandidateV1`과 다른 타입), 순위 키 `rank_key`·`rank_tier`(dev 채점 전용 — 제품 산출물에 싣지 않는다), retained 분류 상수, 두 `report.json` 계약 | 09 | `evaluation/scoring/static_domain/scoring.py` |
| `stage1-handoff.json` (`opencheck.stage1-handoff.v1`, S1부터 v2) | 10 | `evaluation/scoring/static_domain/stage1_run.py` |

## harness 파일

harness는 역할마다 하나이고 그 역할을 소유한 모듈의 "하네스" 절이 **설치할 파일 본문 전체**를 담는다(고치지 않고 그대로 설치한다). 02가 공통 규약과 로더,
08이 공유 TOOLS 블록, 05가 공유 `## AFTER COMPACTION` 문단을 소유한다. 설치는 S1-02가 한다.

| 파일 | 역할 | 본문 위치 |
|---|---|---|
| `agents/harness/recon.md`(신규) | recon: 진입 표면·신뢰 경계·sink를 도구로 찾아 분석 단위를 자른다 | [03 §4.4](03-recon-coverage.md) |
| `agents/harness/analysis.md` | Analysis: 불변식 먼저, 입력에서 sink까지 추적하고 인용 사슬로 후보를 낸다 | [04 §4.7](04-analysis-agent.md) |
| `agents/harness/refine.md` | 같은 Analysis 세션의 REFINE 모드: 반박에 답하거나, 정할 수 없는 의존을 남기거나, 철회한다 | [04 §4.8](04-analysis-agent.md) |
| `agents/harness/critique.md` | Critique: sink→source 역추적과 독립 반박 | [06 §4.5](06-critique-refine.md) |
| `agents/harness/orchestration.md`(신규) | Orchestration: 우선순위·Critique와 REFINE 요청·처분·런 닫기 | [07 §4.6](07-orchestration.md) |

## 구현 단위와 리뷰 게이트

**완료된 단계.** 단계 ①(06+07 Critique↔Analysis REFINE 루프), ②(05 족적 스키마·요약), ③(04 멀티턴 루프, `21a3d017`)이 구현됐다. 각 설계 문서의 §3이 그
코드와 목표의 간극, 재사용·변경·삭제 지도를 적는다.

**구현 단위 S1 — 하나뿐인 일정.** 결정사항 §2.4의 최소 호스트 설계 전체를 한 단위로 구현하고 한 번에 머지한다. Task를 여러 작업자에게 나눠 맡겨도 머지는
한 번이고, 옛 경로를 살려 두는 중간 상태는 없다: 단계 ③의 실행 경로와 그 테스트·진입점 고정값은 S1 안에서 지우고 새 경로 기준으로 다시 쓴다. Task 명세
(Target / Change / Constraints / Ownership / Observable acceptance)는 각 모듈 §10에 있다. 아래 순서는 의존 순서이고, 한 Task가 쓰는 남의 타입은 그 앞 Task가
둔 것뿐이다.

| 순서 | Task | 문서 | 내용 |
|---|---|---|---|
| 0 | S1-00 | [09 §10](09-scoring-experiments.md) | 기준 실측: S1이 단계 ③ 경로를 지우기 전에 `21a3d017`로 VulnPy `sqli.py` 과금 런 하나(사전등록 유닛, 소유자 확인 뒤 실행, 소유자 결정 Q36) |
| 1 | S1-01 | [01 §10](01-intake-inventory.md) | `parser_line_map`(M4), 구조 표면 인벤토리(recon digest 재료) |
| 2 | S1-08a | [08 §10](08-budget-clean-room.md) | 호스트 도구 다섯 개, `lookup` wire·JSONL 렌더, 세션별 노출 키 |
| 3 | S1-08b | [08 §10](08-budget-clean-room.md), [05 §10](05-footprint-graph.md) | `run_session`, `RunBudget`, 넘칠 때만 압축, 족적 기록 정리(시드·투영·병합·옛 역추적 타입 삭제) |
| 4 | S1-02 | [02 §10](02-threat-models.md) | 로더 역할 다섯·`load_playbook`·`## Recon cues`·`render_threat_model_section`, harness 파일 다섯 개 설치 |
| 5 | S1-03 | [03 §10](03-recon-coverage.md) | recon 에이전트, `check_recon_plan`, `place_units`, `coverage_list`. `build_floor`·`WorkUnitV1`·`reconcile_floor` 삭제 |
| 6 | S1-04 | [04 §10](04-analysis-agent.md) | Analysis 탐색·REFINE 모드 세션, 후보 조립. `run_analysis_loop`·호스트 창·카운터·강제 역추적 턴 삭제 |
| 7 | S1-06 | [06 §10](06-critique-refine.md) | Critique 세션, REFINE 교환. READ SCOPE 렌더·`normalize_critique`·`resume_refine` 삭제 |
| 8 | S1-07 | [07 §10](07-orchestration.md) | Orchestration 에이전트, 런 구동기, 처분, 정지 처리기, 런 기록. `decide_next` 삭제 |
| 9 | S1-09 | [09 §10](09-scoring-experiments.md), [10 §10](10-stage2-dynamic.md) | 보고·인계 v2, 채점 arm, 진입점 게이트 `tests/evaluation/test_entrypoints.py`를 새 경로 기준으로 다시 씀 |
| 10 | EXP | [09 §10](09-scoring-experiments.md) | 사전등록 dev 실험(VulnPy dev만). S1 머지 전에는 돌리지 않는다 |

**리뷰 게이트.** (1) 이 최소 호스트 설계 전체의 독립 리뷰 — 통과 전에는 S1 코드를 쓰지 않는다. (2) S1 diff의 독립 리뷰 — 머지 전. 리뷰 프롬프트는 AGENTS.md의
핵심 원칙과 "Review focus" 절을 그대로 앞에 싣고 harness 절(각 역할의 방법론·설치할 본문)을 먼저 본다. 코드 지적은 계약 대비 정확성 결함(충돌, 잃어버린 후보,
깨진 호스트 의무, 클린룸 위반)만이다. S1 머지 전에 실 LLM 측정은 하지 않는다. S1 뒤의 첫 실 LLM 런은 사전등록 실험 유닛(EXP)으로만 돈다.
