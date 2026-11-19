# Agent Workflow 통합 설계·구현 명세서

> **파이프라인 리셋(2026-11-17) 이후 이 문서는 옛 제품을 서술하며 stale하다.** 삭제·유지 내역과 재구축 대상은
> [development/PIPELINE_RESET.md](development/PIPELINE_RESET.md). 새 설계(도메인 agent + 담당별 위협모델 + 동적 확정) 구조가
> 생기면 재작성한다. 실험 기록(EXP 유닛·PITFALLS·registry)은 유지된다.
> 2026-11-17 저장소 정리로 옛 제품 문서가 삭제되어, 이 문서에서 그 문서들을 가리키던 링크는 텍스트로만 남겼다
> (원문은 백업 브랜치 `feat/working-security-graph-phase0`).
> 새 설계: 모듈 10개의 [설계 문서](design/README.md)(모듈마다 계약·알고리즘·구현 단계)와 [구조 문서](structure/index.html)
> (모듈별 설명·구조 선택 근거). OpenCheck는 에이전트 중심 분석기이며 결정론 분석기가 아니다. 완료된 단계: ① Critique↔Analysis
> REFINE 왕복(06·07) → ② 족적 스키마·요약(05) → ③ 멀티턴 analyze(04·01-T1·08 읽기 뷰·06·07 루프 결속, `21a3d017`).
> 남은 구현의 유일한 일정은 [결정사항 §2.4](OpenCheck_OSS_분석_파이프라인_결정사항.md)(에이전트가 탐색·판단·처분, 코드는 형식만) 재설계의
> [README](design/README.md) "구현 단계와 리뷰 게이트": S1-00(단계 ③ 경로 기준 과금 런) → 단일 구현 단위 S1(러너·도구·스키마·파이프라인·하네스 설치)
> → 사전등록 dev 실험이다(옛 단계 ④ `build_floor` 대체와 장부 통합 08 T4·T5는 S1이 대신한다). 03–08 설계와 하네스 문안은 다시 썼고 독립 리뷰
> 게이트 1을 통과했다(최소 호스트, 결정사항 §2.4). Stage 2(10)는 S1 뒤다.

이 문서는 전체 architecture 요약, 개발 단위 index와 개발 순서의 기준이다. 권위는 다음처럼 나뉜다.

| 대상 | 권위 위치 |
| --- | --- |
| 설명: 모듈, 알고리즘, 구조 선택 근거 실험, 경계 | [구조 문서](structure/index.html) |
| 계약: 필드, 코드, 한도, 오류, 테스트, 구현 단계 | [`docs/design/`](design/README.md)의 모듈별 설계 문서 (인프라는 `design/infra/`) |
| Stage I 기준 계약 | Stage I baseline contract |
| 구현 사실과 최신 검증 | [현재 구현 상태](현재_구현_상태.md) |
| 시간순 서술 | 커밋 메시지·실험 유닛·work item(2026-11-15부터). 그 이전은 동결 기록 checkpoint log와 living document 이력 |

## 1. 문서 지위와 전체 설계

| 항목 | 값 |
| --- | --- |
| 문서 권한 | architecture 요약, 개발 단위 관계와 개발 순서의 기준 |
| 시스템 경계 | 기존 OpenCheck와 연결하지 않는 독립 시스템 |
| 현재 제품 경로 | Static Repository Analysis Product: 인증된 전체 Graft recon, 선택 보안 FLOW, 실제 Analysis/Critique, finding report 저장과 독립 재생 |
| 현재 제품의 제외 범위 | 공개 HTTP API, 기존 I10/default 권한, 대상 실행 |
| 기준 패키지 | `src/opencheck/stage_i/`, `src/opencheck/static_analysis/` |
| Stage I 완료 기준 | I-10 구현·offline 검증 뒤 I-10 구조로 확장한 I-8의 별도 승인 live `GO`와 Stage I 전체 검증 통과 |

읽는 순서는 [구조 문서](structure/index.html), 이 문서, [현재 구현 상태](현재_구현_상태.md),
archive 색인, 이력 파일이다. 전체 안내는 [`문서 읽기 안내`](README.md)에 있다.

Living-document 갱신 의무는 [`AGENTS.md`](../AGENTS.md)의 Living specification rule이 정한다. 이 문서는 현재 상태만 담고,
날짜별 구현·검증 서술은 커밋 메시지·실험 유닛·work item에, 교훈과 정정은 `PITFALLS.md`에 둔다(checkpoint log는 2026-11-15부터 동결).

Read-only Claude review는 `AGENTS.md`의 standing authorization 범위에서 계획·설계·diff 검토에 사용할 수
있다. 해당 검토는 active task가 completion gate로 정한 경우에만 필수이며, Claude에는 repository write나
외부 운영 권한이 없다. Codex가 파일 작성, 사실 검증, 구현, 테스트와 finding disposition을 소유한다.
`$opencheck-cross-model-workflow start|resume|review`는 사용자가 명시적으로 호출할 때만 적용하는 별도 opt-in
workflow다. 상세 계약은
[`manual cross-model workflow 설계`](development/process/2026-08-09-opencheck-cross-model-workflow-design.md)가
정의한다.

### 1.1 목표

- 승인된 immutable source snapshot만 분석한다.
- 전체 코드베이스를 model context에 넣지 않고 실제 공격 표면별 얇은 scope를 선택한다.
- 저장소 구조와 보안 수정 이력을 read-only 도구로 먼저 색인한다.
- 공격자, 피해자, 신뢰 경계, 보호 자산과 보안 불변조건을 scope마다 명시한다.
- 공격자 통제 입력에서 민감한 sink까지 호출 chain, 변환과 guard를 코드 위치로 연결한다.
- 공격적 Analysis와 중립 Critic을 격리해 탐색률과 오탐 억제를 함께 확보한다.
- 확인할 수 없는 경로를 안전하다고 단정하지 않고 `INCONCLUSIVE`로 남긴다.
- 승인 finding을 확인·반증 조건이 있는 `RiskHypothesis`로 정규화한다.
- 실행 결과를 검토한 뒤 다음 scope 또는 다음 Stage를 재계획한다.

### 1.2 비목표

- Stage I에서 취약점 재현 성공이나 시스템 안전을 최종 선언하지 않는다.
- live target, 제3자 서비스, package install script와 임의 network를 실행하지 않는다.
- model이 생성한 Bash, Python, command와 payload를 실행하지 않는다.
- 범용 interprocedural dataflow, 모든 언어와 monorepo 전체 지원을 선행 구현하지 않는다.
- 전체 Git log, 저장소 전체 코드 또는 과거 Agent 대화를 model에 전달하지 않는다.
- Long-Term Memory, Planner, Validator와 Executor를 Stage I 전에 만들지 않는다.
- 상태 변경 UI, SSO와 multi-tenant 운영 기능을 분석 품질보다 먼저 구현하지 않는다. 사용자가
  승인한 개인 관리자용 read-only Stage I Control Room은 실행 authority를 갖지 않는 관측
  계층으로 먼저 구현할 수 있다.

### 1.3 현재 경계와 모듈

핵심 모듈은 열 개다. 설명(알고리즘·구조 선택 근거)은 각 HTML 모듈이, 계약은 각 설계 문서가 소유한다. 상태 값은
[`modules.json`](structure/src/modules.json)과 같다. `SPECIFIED`는 설계만 있고 구현이 없다는 뜻이고, `PARTIAL`은 비고에 적힌
부분만 구현됐다는 뜻이다. `OUT_OF_CORE`는 코어 밖 선택 확장이다.

| 모듈 | 구조 | 계약 | 상태 |
| --- | --- | --- | --- |
| 대상 수집과 구조 인벤토리 (L0) | [01-intake-inventory](structure/modules/01-intake-inventory.html) | [설계 문서](design/01-intake-inventory.md) | `PARTIAL`: RepoInventoryV1·RepoMapV1·Joern projection(도구 실패=gap), 스냅샷 고정(pin_snapshot 1회 읽기·건너뛴 사유·UNDECODABLE·디코드 규칙 하나) 구현. 남음(S1-01): 파서 줄 대응표 parser_line_map(defs 좌표 M4), provenance 재조정, recon digest용 구조 표면 인벤토리 |
| 담당별 위협모델과 유형별 playbook | [02-threat-models](structure/modules/02-threat-models.html) | [설계 문서](design/02-threat-models.md) | `PARTIAL`: v2 스키마·로더·injection 모델, witness-free 정렬(INFERRED 상한), harness 로더 구현. 남음(S1-02): 로더 역할 다섯·load_playbook·필수 절 ## Recon cues, 엣지·등급 단일 규약 문구, render_threat_model_section, 역할 모듈의 harness 본문 다섯 개를 고치지 않고 설치(TOOLS 블록·압축 문단 바이트 동일 검사). authz·config·logic 위협모델은 S1 밖 |
| recon 에이전트와 사후 커버리지 대조 | [03-recon-coverage](structure/modules/03-recon-coverage.html) | [설계 문서](design/03-recon-coverage.md) | `SPECIFIED`: 설계: recon 세션(lookup·plan, 형식·참조 검사, 세션 안 거부, 턴 상한 없음), 언어 일치 배치, 커버리지 목록(의무·영수증·대조표 없음). 코드는 아직 정규식 build_floor로 배치. 구현과 옛 코드 삭제는 S1-03 |
| Analysis 에이전트: 멀티턴 탐색 (L2) | [04-analysis-agent](structure/modules/04-analysis-agent.html) | [설계 문서](design/04-analysis-agent.md) | `PARTIAL`: 단계 ③ 코드: 호스트 창·스텝/무진전 카운터·역추적 턴이 있는 run_analysis_loop와 resume_refine. 목표(결정사항 §2.4 최소 호스트): run_session 위의 lookup/emit/done 세션과 REFINE answer/unresolved/concede, 구조·인용만 보는 후보 검사 — S1-04에서 구현하고 옛 루프를 지운다 |
| 족적 그래프: 외부 작업 메모리 | [05-footprint-graph](structure/modules/05-footprint-graph.html) | [설계 문서](design/05-footprint-graph.md) | `PARTIAL`: core/footprint.py 구현(스키마·상태 연산·캡 요약·후보 투영·병합·역추적 기록). 목표: 빈 시작 그래프의 에이전트 기록, 넘칠 때만 압축하는 요약, 공유 AFTER COMPACTION 문단. S1-08b가 시드·투영·병합·옛 역추적 타입을 지운다(graph_version·link 멤버십 없음) |
| Critique와 Analysis 왕복 (L3) | [06-critique-refine](structure/modules/06-critique-refine.html) | [설계 문서](design/06-critique-refine.md) | `PARTIAL`: 단계 ③ 코드: READ SCOPE 묶음 Critique, 호스트 강등(_suppress_defect·normalize_critique), 루프 재개 REFINE. 목표: 후보마다 라운드를 넘어 이어지는 도구 세션, sink→source 역추적은 하네스 방법론, 판정 스키마·인용 검사는 세션 안 거부, REFINE answer/unresolved/concede와 UNANSWERED — S1-06 |
| Orchestrator·State Policy·Evidence Verifier | [07-orchestration](structure/modules/07-orchestration.html) | [설계 문서](design/07-orchestration.md) | `PARTIAL`: 단계 ③ 코드: 결정론 전이표 decide_next와 coverage-first 호스트 구동, 경계 사건 정지, Verifier. 목표(결정사항 §2.4 최소 호스트): decide/close_run 에이전트, 형식·참조 검사, 처분 규칙은 하네스 문장(kill은 그 반박의 철회 뒤, 검토된 버전만 전달), 런 기록 하나와 정지 처리기 하나 — S1-07 |
| 예산 장부와 클린룸 경계 | [08-budget-clean-room](structure/modules/08-budget-clean-room.html) | [설계 문서](design/08-budget-clean-room.md) | `PARTIAL`: strict_room 클린룸·경계 신호·과금 읽기 뷰(호스트 창 렌더, 런 전체 노출) 구현. 목표: 도구 다섯 개와 lookup 형식, defs 좌표 변환(M4), 세션별 노출(S1-08a), run_session과 호출 전 추정의 런 상한(예약·적합 증명 없음, S1-08b). strict_room.py는 바뀌지 않음 |
| 채점과 실험 (L4) | [09-scoring-experiments](structure/modules/09-scoring-experiments.html) | [설계 문서](design/09-scoring-experiments.md) | `PARTIAL`: ScoringV1·처분 집합·rank tier 지표·두 보고 모양 구현. S1-09: pre arm = 버전 1, post arm = 처분한 버전의 등급(weaken이면 한 단계 낮춤), 보고에 run_status·커버리지 목록·처분 이유·phase별 예산(모르면 null)·세션 끝 집계, 진입점 게이트 재작성. 그 뒤 사전등록 dev 실험(VulnPy) |
| Stage 2: 동적 확정 | [10-stage2-dynamic](structure/modules/10-stage2-dynamic.html) | [설계 문서](design/10-stage2-dynamic.md) | `OUT_OF_CORE`: 인계 파일 v1 생성 구현(전달 여부는 내부 run_status로 정하고 경계 위반이면 빈 인계와 설명 note — v1 wire에는 런 상태 칸이 없다). 실행 경계 계약 미정, 런타임 미구현. 인계 v2(S1-09): run_status 칸, 처분한 버전의 신원·에이전트 등급·이유·Critique 판정·인용 사슬(link)·관문 필드(채점용 밴드·tier 없음), COMPLETED가 아니면 빈 인계 |

Stage I API runtime과 Static Repository Analysis는 별개 경로다. 공개 API가 생성하는 `stage-i-default-v1` run은 단일 scope
흐름을 사용하고, I-10은 `stage-i-i10-fake-v1` offline profile로 구현됐지만 기본 HTTP/live profile로 활성화되지 않았다.
Static Repository Analysis는 제품 라이브러리와 `python -m opencheck.static_analysis run|verify`로 실행하며 공개 HTTP API에
연결되지 않는다.

### 1.4 Authority invariants

각 항목의 상세 계약은 링크된 문서에 있다.

1. 분석은 승인된 immutable snapshot에서만 수행한다. live target, 제3자 서비스, package install script와 임의 network를
   Stage I에서 실행하지 않는다 (§1.2).
2. model output은 상태, policy와 scope를 직접 변경하지 못하고, model이 생성한 Bash, Python, command와 payload를 실행하지 않는다.
3. 어떤 수단을 선택하더라도 model의 주장만으로 취약점을 확정하지 않는다. 확인할 수 없는 경로는 안전하다고 단정하지 않고
   `INCONCLUSIVE`로 남긴다.
4. 현재 default runtime은 Stage I Host의 semantic evidence qualification과 Host veto/demotion, Graph의 Host/Adapter assurance
   기반 eligibility, Stage II의 registered Adapter-only execution과 Host evidence-floor/verdict 결합을 계속 사용한다.
5. Agent-led sibling 경로의 계약은 `APPROVED`이고 구현은 `D2_R6_INCONCLUSIVE_MAPPING_LIMIT / DEFAULT_INACTIVE`다. 이 경로에서
   Host는 reference·integrity·policy·budget·authority만 확인하고 reachability, exploitability, impact, guard 효과, evidence
   strength나 final verdict를 판정하지 않는다 (work item).
6. Graph는 discovery와 검증된 evidence를 표현하지만 취약점 semantic 판정, admission decision 또는 capability authority를
   소유하지 않는다 (Security Evidence Graph Core).
7. OpenCheck는 보편적 `SAFE` 또는 `TRUSTED` 판정을 발급하지 않는다
   (OSS Admission·Capability Broker).
8. Control Room은 read-only 관측 계층이며 Stage I 품질 판정이나 Stage II 실행 권한을 갖지 않는다
   (Stage I Control Room).
9. 대상 실행은 Stage II의 격리 경계 안에서만 일어나고, 기본 활성화는 닫혀 있다
   ([Stage II Runtime PoC](references/stage2-legacy/runtime-poc/README.md)).
10. VulnPy는 탐색적 개발 집합이다. 일반화는 동결·사전 등록된 held-out 대상에서만 판단한다
    ([실험 기록](development/experiments/README.md)).

## 2. 개발 단위 index

이 표는 등록된 개발 단위와 상세 명세·계획의 색인이다. 구현 상태 값은 등록 시점의 코드이며 실행 상태의 세부는 각 work item과
[registry](development/registry.md)에 있다. 고위험 개발 단위와 새 독립 개발 단위의 상세 명세 의무는 [`AGENTS.md`](../AGENTS.md)가
정한다. archive로 옮긴 문서는 이 표에 없고 archive 색인에 있다.

| 개발 단위 | 구현 상태 | 상세 명세 | 구현 계획 |
| --- | --- | --- | --- |
| Static Repository Analysis Product | source-review v5 구현, v6 최소 측정 경로 구현·VulnPy r7 측정 완료, v7(source-to-sink 경로·forwarding gate·CWE View-1003 닫힌 class·병렬 wave) 구현·VulnPy r8 측정 완료, v8(Critique trigger 기준·`ENTRY_RETURN`·경로상 입력 지점) 구현·VulnPy r9 측정 완료(IMPROVED, 탐색적), PyGoat v8/v7 짝 held-out 측정 완료(NOT_IMPROVED: mapped recall v7 0.70, v8 0.65), 다음 held-out 대상 예약(DVGA, 내용 미열람), 채점 불가 후보 사후 귀속 도구 구현 | 상세 설계 | 구현 계획 |
| Stage II Runtime PoC | `P7B_IMPLEMENTED_REVIEWED` | [상세 설계](references/stage2-legacy/runtime-poc/README.md) | 구현 계획 |
| Held-out Source-review Dynamic Verification | `IN_PROGRESS` (Codex r4 APPROVED). Phase A 어댑터(오프라인) 구현 완료, 실 PyGoat v7 sealed 번들로 end-to-end 검증(52 admitted/13 survivor/39 drop, 13 handoff 영속); 실데이터 버그 2건 수정(replay plan=raw dict 허용, SUCCEEDED-gate는 실 INCOMPLETE run 거부=스펙 판단). Phase B = Stage II web-app 동적검증(B-i loopback). **실 PyGoat 동적검증 first-pass 완료(2026-11-09, 무위험 `--network=none`): 13 survivor → 수동 12 CONFIRMED/1 정적 FP, luna 자율공격 arm 9/13 CONFIRMED(recall 9/12, FP 정확 기각) — 공격주체 비교까지 완료; 정답지 격리 채점(형식 측정)은 future work. VulnPy 대조(4/8)로 **3-verdict 분류(CONFIRMED/REFUTED/UNOBSERVABLE)+방법 적용 조건** 확정(명세 amendment 2026-11-09): blind sink은 정적 충분/모호는 동적/교집합은 IAST. **IAST 계측 경로 구현·실증(2026-11-09): VulnPy blind 4개 → CONFIRMED_BY_INSTRUMENTATION 4/4, Stage II 8/8 런타임 확정; 4번째 verdict 추가**. **다중언어(JS) 전체 파이프라인 E2E 실증(2026-11-09): DVNA(appsecco/dvna) Joern 정적발견 6→luna 소스리뷰 6/6 RETAIN→`--internal`망(egress 0) 격리 동적확인 6/6 CONFIRMED; taint-to-sink 클래스 한정(XSS·IDOR·예측토큰은 범위 밖)**. **AGENT 층 진짜 blind 재측정(2026-11-10): r1의 "blind" 표기는 라벨 노출로 과장이었음을 교정 — 중립 id·메타데이터 제거·개수 비공개·안전 대조군 5개 혼합 재실행 → recall 1.00(6/6)·precision 1.00(6/6, 오탐 0), 룩얼라이크 3개 정확 반려(소표본 한정)**. **held-out PyGoat blind(2026-11-10): 같은 방법을 held-out PyGoat(`2aa4cc14`) 매니페스트에 적용(Stage-I 선별 없이 원시 함수, 안전 형제 9개 혼합) → accuracy 20/20, recall 1.00·precision 1.00(오탐 0); 단 source→sink 내부-함수 injection 부분집합 한정(매니페스트 전체 v7/v8 recall 0.65–0.70은 더 낮음)**. **힌트 제거 교정(2026-11-10): r1엔 PyGoat 소스 교육용 주석/독스트링(취약점 직접 명명)과 프롬프트의 `send_from_directory` 명시가 잔존 → 둘 다 제거한 r2에서 동일 유지(20/20, recall·precision 1.00, FP 0)로 재확인**. **새 held-out Vulpy blind(2026-11-10): 미사용 레포(저자 bad/good 짝)에 순수 SQLi 변별(파라미터화 vs 보간, 주석 제거·경로 비노출·교차함정 3개) → accuracy 10/10, recall·precision 1.00, 교차함정 3/3(단일 클래스·N=10 한정)**. **방법론 교정: 위 blind run들은 슬라이스·프롬프트를 수작업했음 → 실재 단일 파이프라인 `r13_pipeline.py`(Joern 발견→자동 슬라이스→자체 프롬프트)를 Vulpy에 실행: 후보 21, SQLi 축 recall 4/4·precision 4/4·specificity 16/16; raw 15 vuln은 luna 독립 비-SQLi 발견(로깅/authz/쿠키) 포함. 그래프 과발견+에이전트 독립분류가 수작업에선 가려졌음**. **end-to-end 오케스트레이터(처음, 2026-11-10): 조각(그래프 발견/Stage I/handoff/Stage II 4-agent 루프)을 단일 러너(`e2e_orchestrator.py`)로 묶어 전체 파이프라인 한 번에 실행 — GRAPH grounding→Analysis(증거 제안)→Critique(REJECT+정제/PROMOTE)→handoff→Stage II 4-agent(Planner→Validation→Execution `--network=none`→Evaluation+병렬 Oracle). VulnPy 4후보/312s: 7단계 전부 실제 발화, 결정적 층 정확(grounding 필터 1/1, IAST Oracle이 c3 XXE 독립 CONFIRMED_BY_INSTRUMENTATION), Critique가 Analysis 환각 sink 포착(c2). 그러나 halt-CONFIRMED 0/3 — 병목 전부 AGENT 층(Planner 라우트 유도 실패, c3에서 Oracle=CONFIRMED인데 Evaluation agent=FAILED=agent≠evidence 실증). 다음: Planner 라우트 규칙 노출 + 중단 소유권 재검토. raw `results/vulnpy/e2e-orchestrated-20261110-r1/`**. Agent-confirmation; 독립 host oracle 없음 | 상세 설계 | 구현 계획 |
| Working Security Graph | Phase 5A `MEASUREMENT_COMPLETED_HOLD` | 상세 설계 | 구현 계획 |
| Agent-led Verification Authority Realignment | `D2_R6_INCONCLUSIVE_MAPPING_LIMIT / DEFAULT_INACTIVE` | Graph-driven product | work item |
| LLM-1 Model Gateway·OpenAI Adapter | `DONE` | 상세 설계 | 구현 계획 |
| LLM-2 Scope Context·Prompt Packaging | `DONE` | 상세 설계 | 구현 계획 |
| LLM-3 Read-only Evidence Tool Gateway | `DONE` | 상세 설계 | 구현 계획 |
| LLM-4 Minimal Analysis Pass Loop | `MVP_IMPLEMENTED_QUALITY_PENDING` | 상세 설계 | — |
| LLM-4A Analysis Proposal Quality Evaluation | `IMPLEMENTED_OFFLINE_QUALITY_UNMEASURED` | 상세 설계 | 구현 계획 |
| LLM-4B Authorized Live Model Quality Evaluation | `TERRA_QUALITY_REVISE` | 상세 설계 | 구현 계획 |
| LLM-5 Evidence Gate·Critic·Refinement | `NOT_STARTED` | 상세 명세 미작성 | — |
| LLM-6 Stage I Result Correctness | `NOT_STARTED` | 상세 명세 미작성 | — |
| LLM-7 LLM Analysis Quality Gate | `NOT_STARTED` | 상세 명세 미작성 | — |
| Platform-1 Stage I Control Room | `CYCLE_2_VALID_SSE_FINDING_REMEDIATED_VERIFIED_OFFLINE` | 상세 설계 | 구현 계획 |
| Platform-1B Control Room Phase 3 Connection (실험 registry 카탈로그·CPG source→sink 그래프·verdict 대시보드, read-only; Phase 3 = 선행 ①·⑤·registry·Stage II 결합 뒤) | `IMPLEMENTED` (U1–U4; C §10 전체는 PARTIAL, 후속 F1–F7). **F5 done**(2026-11-15): 기존 repository-run 표면 held-out 봉인(owner 선언 target-hash, Stage I Control Room 명세 Amendment). **F1 done**(2026-11-15): Platform-1C 참조 | 상세 설계 | 구현 계획 |
| Platform-1C Control Room Registration Producer (F1; 제품 실행이 CPG view·verdict bundle 파일 + 검증 수령증을 남겨 연관을 `OWNER_ASSERTED`→`RECEIPT_VERIFIED`로; 선행 Phase 3·Stage II product composition·CPG substrate) | `IMPLEMENTED` (2026-11-15; verdict 검증·CPG는 OWNER_ASSERTED 유지·target 문자열은 F6·자동산출/CPG 드라이버 defer) | 상세 설계 | work item 참조 |
| Platform-1D Control Room Judged Verdict View (F2 ①a; Control Room이 AI 판정관 4-label Judged bundle 소비·표시, 전환 스위치 기본 V2; 선행 Phase 3·Agent-Judgment) | `IMPLEMENTED` (2026-11-15; 관측 계층만·V2 불변·sibling으로 agent_judgment 미import. ①b 라이브 활성화·②③④ 측정/전환은 별도) | 상세 설계 | work item 참조 |
| Platform-2 OSS Admission·Capability Broker | `VERIFIED_AWAITING_FINAL_REVIEW` | 상세 설계 | 구현 계획 |
| Platform-3 Security Evidence Graph Core | `IMPLEMENTED_VERIFIED` | 상세 설계 | 구현 계획 |
| Platform-4 Repository Analysis Kernel | `IMPLEMENTED_VERIFIED` | 상세 설계 | 구현 계획 |
| Platform-4A OSS Analysis Lifecycle Contract Migration | `IMPLEMENTED_VERIFIED` | 상세 설계 | 구현 계획 |
| Platform-4B GitHub Repository Pre-download Scanner | `QUALIFICATION_CONTRACT_CORRECTION_LIVE_FAILURE_PROVENANCE_VERIFIED__AUTHENTICATION_REJECTED` | 상세 설계 | 구현 계획 |
| Platform-4B.1 Qualification Multi-Turn Analysis Terminal Reserve | `IMPLEMENTED_VERIFIED_OFFLINE` | 상세 설계 | 구현 계획 |
| Platform-4B.2 Qualification Verification Pipeline Remediation | `IMPLEMENTED_VERIFIED_OFFLINE__PARTIAL_UNRESOLVED_BOUND` | 상세 설계 | 구현 계획 |
| Platform-4B.3 Qualification Candidate Lineage and Staging Diagnostics | `IMPLEMENTED_VERIFIED_OFFLINE` | 상세 설계 | — |
| Platform-4B.4 Qualification Closure Assurance | `TASK_15_FROZEN__REVISION_INTEGRITY_VERIFIED_OFFLINE` | 상세 설계 | — |
| Platform-4B.4C Agent-Native ReDoS Semantic Claim Experiment | `AUTHORIZED_LIVE_EXPERIMENT_READY` | 상세 설계 | 구현 계획 |
| Platform-4B.4D Private Semantic Capability Evaluation Lane | `LIVE_PHASE_A_ZERO_EGRESS_READY__EXECUTION_NOT_AUTHORIZED` | 상세 설계 | 구현 계획 |
| Platform-4B.4E Dual-Track Semantic and Security Evaluation | `PHASE_0_REVIEW_HARDENED__PARALLEL_GATE_READY` | 상세 설계 | — |
| Platform-5 Whole-Repository Repository Tool Harness | `IMPLEMENTED_VERIFIED` | 상세 설계 | 구현 계획 |
| Platform-6 Integrated Analysis Agent | `IMPLEMENTED_VERIFIED_OFFLINE` | 상세 설계 | 구현 계획 |
| Platform-7 LLM Orchestrator·Independent Critique Loop | `IMPLEMENTED_VERIFIED_OFFLINE_ZERO_EGRESS_READY_FOR_REMEASUREMENT` | 상세 설계 | 구현 계획 |
| Platform-8 Evidence Verifier·Mission Stage I Result | `QUALIFICATION_SHADOW_V2_IMPLEMENTED_VERIFIED_OFFLINE__LIVE_NOT_REACHED__PRODUCTION_BLOCKED` | 상세 설계 | — |
| Platform-9 Pinned Analyzer Tool Registry | `SESSION_6_FAILURE_DIAGNOSTIC_LIVE_REJECTED__GLOBAL_PRODUCTION_BLOCKED` | 상세 설계 | 구현 계획 |
| Platform-10 Multi-language Qualification | `NOT_IMPLEMENTED` (roadmap) | 상세 설계 | — |
| Platform-11 Service·MCP·Admission Integration | `NOT_IMPLEMENTED` (roadmap) | 상세 설계 | — |
| Provenance Type System (설계 ①) | `IMPLEMENTED` (PR #11 머지, 독립 Codex C/H=0) | [상세 설계](design/infra/provenance.md) | — |
| WI-01 `src → evaluation` 의존 역전 | `IMPLEMENTED` (PR #9 머지, C/H=0; #2 harmless는 별도 follow-up) | 상세 설계 | — |
| Threat Model Two-Layer (설계 ④ / WI-03) | `IMPLEMENTED` (PR #10 머지, C/H=0) | [상세 설계](design/02-threat-models.md) | — |
| Confirmation Oracle·Stage II 판정 권한 (설계 ②③ / WI-04) | `IMPLEMENTED — DORMANT` (PR #12 머지, C/H=0). **확정 권위는 2026-11-14 owner 재결정으로 agent-judgment 중심으로 이동 → 오라클 경로는 비활성 보관. 역할 분담: FP는 동적 실험(Stage II 실행의 런타임 근거로 agent가 판정)이 관리하고 그래프는 컨텍스트(무엇을 어디까지 보여 줄지)를 관리한다 — 2026-11-15 owner 명확화**(계측 가능 클래스 고보증 신호로 후속 재검토) | [상세 설계](references/stage2-legacy/confirmation-oracle/detailed-spec.md) | — |
| Joern CPG Substrate (설계 ⑤ / WI-10) | `IMPLEMENTED` (PR #13 머지, C/H=0; EXP-0006 실 Joern: DVNA 5/5·PyGoat 7/7·VulnPy 사유부 비동등). CPG 기본 + ast 폴백(dormant) | [상세 설계](design/infra/cpg-substrate.md) | — |
| Agent-Judgment 확정 + Self-Evolution | Part A+B `IMPLEMENTED` (Part A: judge 4-verdict + `GraphFactRecordV1` 등급결속 게이트; Part B: Consolidator→`agent_proposed` Wiki 제안+결정론 게이트+held-out 동결(applier 비활성). additive·활성 라벨 V2 불변 D-10 DEFERRED; ② DORMANT; Codex C/H=0) | [상세 설계](design/infra/self-evolution.md) | — |
| Experiment Registry (개발 하네스, Phase 1) | `IMPLEMENTED` (머지). 후보별 판정 보고는 정식 답지 채점기 `evaluation/scoring/answer_key/scorer.py`로만 채점한다(seed disposition 라벨, 무응답=MISSING; PITFALLS#측정-1~3) | [상세 설계](design/infra/experiment-registry.md) | [work item](development/work-items/experiment-registry.md) |
| Evidence-Graded Verification (평가 하니스, 설계 ②의 측정 단위) | `IMPLEMENTED — dev gate FAIL` (명세 r4·하니스·테스트; EXP-0013 VulnPy PASS(ReDoS 1클러스터), EXP-0014 BenchmarkPython FAIL Δprecision +0.010) → held-out 미실행, 방향 결정은 owner. 의존: 정식 답지 채점기, `target-partition.json`, `JoernExecutor`, `heldout-eval-manifest-v1`. 측정 결과 그래프는 FP 필터가 아니라 컨텍스트 계층으로 정리됨(2026-11-15 owner 명확화); graph-bridged discovery(D3: 반사 동적 디스패치를 LLM이 해소해 inferred-edge candidate 주입) 계약 명시(amendment 2026-11-16), EXP-0016 TERMINAL INCONCLUSIVE(VulnPy dispatch-gated: Stage-II 확증 recall H 1.0≈L 0.941, graph-scope-단독 G 0.824; self-contained라 하이브리드를 LLM-읽기와 분리 불가 → cross-file 코퍼스 필요, PITFALLS#측정-6); EXP-0017 TERMINAL FAIL(KILL): Q2 graph-coverage kill test — RepoPairBench dev 흐름형 9쌍에서 Joern의 cross-file 흐름 2/9(자족형 4, 데이터흐름 단절 2, 미도달 1, PITFALLS#측정-8) → Q2(그래프 컨텍스트로 LLM 탐색 보조) 투자 중단, LLM-first; 자가저작 합성 파일럿 설계는 실행 전 폐기 [amendment 2026-11-16]. 분석 LLM 호출은 strict 클린룸(`strict_room.py`: 도구·user config·전역 AGENTS.md 차단, 이벤트·rollout 감사)으로 — 레거시 룸 감사에서 도구 사용·홈 노출 확인(PITFALLS#측정-7) | [상세 설계](design/infra/egv-harness.md) | [work item](development/work-items/evidence-graded-verification.md) |
| Pull-Context Pipeline (Stage I 조정 계층 재설계) | `SPECIFIED — 미구현` (상세 명세 r5, 독립 리뷰 gpt-6.1-sol high r1–r4 REVISE → r5 APPROVE). 그래프 = 진입점·호출자 인덱스와 읽기 순서, 후보별 장부 안 pull 조사, Critique는 주장 특정적 반박 + 구조 검사일 때만 REJECTED, Stage II·Agent-Judgment·실행 경계는 변경 없이 상속(기존 생존 판정·무결성 영속 → materializer → `Stage2SurvivorHandoffV1`). 보강 엣지·비흐름 후보는 확정 미지원(amendment 필요). 의존: Working Security Graph 영속, Stage II Runtime PoC, Agent-Judgment, EGV D0p/D3, strict room. 순서: E0 실행·수집 가능성 → E1 지도 커버리지 → 구현 → E2·E3 → E4 held-out(HM 매니페스트·owner 확인). EXP-0018(E1) **TERMINAL INCONCLUSIVE**: 진입점 우선 순서 coverage@0.25 0.474 vs 무작위 0.228(Δ +0.246)이나 coverage@0.50 0.632 < 0.70 — 도달 영역 중앙값 66%, 라벨 5/19 미도달(PITFALLS#측정-9) → owner 결정: L1은 읽기 순서로만 유지, 효과는 E2에서 판정. EXP-0020 FAIL: 현재 제품 Stage I(v8)은 실제 dev 저장소 preflight 0/19(내용 동일 0/11, PITFALLS#측정-11) → E2는 메인 그대로와의 동일 조건 비교 대신 브랜치 독자 성능 평가. EXP-0021 INCONCLUSIVE: 라벨 파일을 읽혀도 탐지 7/19(비흐름형 1/10), 수정 구분 3/19 (PITFALLS#측정-12) | 상세 설계 | work item |
| Phase 0 문서 리프레시 (`PITFALLS.md`·README) | `IMPLEMENTED` (docs-only, work item 없음) | `PITFALLS.md`, `README.md` | — |

명세 상태의 등록 당시 서술은 baseline contract Part 2의 §1.12 표에 그대로
있다. LLM-5~7만 상세 명세가 없다.

전체 순서는 Stage I(I-1→I-10), Platform-1 관측 계층, Platform-2 Broker→Platform-3 Graph Core→Platform-4 Kernel→Platform-4A 계약
migration이다. 이후 순서는 Tool Harness → Integrated Analysis → LLM Orchestrator·Independent Critique → Verifier·mission result →
pinned evidence tools → qualification → service·MCP다. Stage II는 Stage I의 frozen candidate에 의존한다. OSS Analysis Lifecycle의 단계별 책임과
선행 Gate는 명세 인덱스가 소유한다.

### 2.1 설계 백로그 개발 단위의 책임과 순서

위 표의 설계 ①~⑤·WI-01·WI-10은 모두 구현·머지됐다(각 전용 브랜치 → PR #9~#13, base `feat/working-security-graph-phase0`, 독립 Codex diff 리뷰 C/H=0). 계약은 각 상세 명세(+구현 반영 amendment)가, 현재 상태는 [현재 구현 상태 §5.8](현재_구현_상태.md)이 소유한다. **단 ② 확정 권위는 2026-11-14 owner 재결정으로 오라클 → agent-judgment 중심(오라클 dormant)으로 이동했고(FP는 동적 실험(Stage II 실행의 런타임 근거로 agent가 판정)이 관리하고 그래프는 컨텍스트(무엇을 어디까지 보여 줄지)를 관리한다 — 2026-11-15 owner 명확화) self-evolution을 포함하는 방향이다.**

| 단위 | 책임 | 순서·의존 |
| --- | --- | --- |
| Provenance Type System (①) | 증거 등급 enum(`OBSERVED/INFERRED/AGENT_PROPOSED/CONFIRMED`)과 등급별 발급 권한·비권한 발급 거부 계약. 노드 kind(`CODE_EVIDENCE`)와 직교하며 흡수하지 않는다 | 선행 없음. 후행: confirmation oracle → Stage II schema |
| WI-01 의존 역전 | `src`가 `evaluation/results/tests`를 import하지 않는 단방향(`evaluation → src`)을 구조 변경과 arch 테스트로 강제. harmless driver 1건은 사용자 결정 전 allowlist | 선행: 없음. 후행: Threat Model(④), Confirmation Oracle(WI-04) |
| Threat Model Two-Layer (④) | per-class recipe ⊂ per-target policy. recipe가 `expected_sink`를 oracle에, source/sink idiom을 Joern 어댑터에 공급하는 순수 컴파일러 | 선행: WI-01. 후행: ②, ⑤, WI-04 |
| Confirmation Oracle (②③) | 최종 확정 판정(`CONFIRMED/REFUTED/INCONCLUSIVE/UNOBSERVABLE`)은 `confirmation_oracle`만 발급. Execution은 LLM 호출 0의 결정적 도구, Evaluation은 oracle 판정을 입력으로 요구하는 advisory | 선행: WI-01, ①; ④의 `expected_sink` 소비. 현재 경로의 `RuntimeFinalVerdictV2`(3 label)는 구현 전까지 유지 |
| Joern CPG Substrate (⑤) | Stage I 정적 substrate를 Joern CPG 기본(Python-ast는 Python 한정 폴백)으로 전환하고 어댑터 1개로 Stage I 계약 형태에 투영 | 선행: ④의 source/sink 정책 공급. WI-06이 `graph/cpg/`로 흡수 예정 |
| Experiment Registry | 실험 유닛(원천)과 생성 인덱스, 계획 전 선례 조회·dedup. 제품 런타임과 독립 | 선행 없음. `lessons`↔`PITFALLS.md` 앵커 연결은 후속 |

구현 착수 전제는 사용자 결정이다: ① B1·B2·B4, ②③ DECISION-⑤⑥, ④ 미해결 3건, WI-01 harmless driver A/B/C, ⑤ U1·U2·U3.

## 3. 개발 원칙

- 위험 등급, living document, 모듈 설계 문서와 worker 권한은 [`AGENTS.md`](../AGENTS.md)가 정한다.
- 문서 배치와 작성 규칙은 [문서 배치와 전환 규칙](development/documentation-policy.md)이 정한다.
- 설계가 바뀌면 같은 변경에서 해당 모듈의 설계 문서(`docs/design/`)와 구조 HTML(`docs/structure/src/`)을 함께 갱신한다.
- 계약은 제자리에서 고친다. `## Amendment` 절을 덧붙이지 않는다.
- 테스트 수는 완료 기준이 아니다. 완료 주장은 fresh 검증 증거를 요구한다.

## 4. Stage I baseline contract

Stage I의 입출력, 역할, 서버 소유 모듈, 계약, Recon, Scope, Prompt, Critic, Pipeline, API, 테스트와 금지사항 본문은
Stage I baseline contract에 있다. 이 문서의 이전 절 번호는
그 문서에서 그대로 유지된다. 단계별 상태와 구현 요약은 [현재 구현 상태 §3](현재_구현_상태.md)에 있다.

- I-1 최소 deterministic 수직 슬라이스: 구현
- I-2 계약·Recon·provenance 강화: 구현
- I-3 Security History: 구현
- I-4 복수 Scope와 ThreatContext: 구현
- I-5 Context·Prompt: 구현
- I-6 Typed Critic refinement: 구현
- I-7 계약 완성과 Stage II handoff gate: 구현
- I-7A 정확성 안정화: 구현·검증
- I-8 통합 품질·비용 리뷰: offline 구현·검증 완료, `READY_FOR_LIVE`
- I-9 API cutover와 구 구조 제거: 구조 완료
- I-10 Bounded Multi-LLM Stage I Runtime: `CRITIC_ONLY_SOL_COMPARISON_AND_PRIVATE_DISPOSITION_OBSERVABILITY_COMPLETE`

## 5. Stage II PoC boundary

Stage II namespace는 Stage I과 독립이다. Stage II 계약은 Stage I schema registry, checked-in Stage I schema bytes와 Stage I
상태 의미를 바꾸지 않는다. 실제 Docker, provider와 product activation은 [Stage II Runtime PoC](references/stage2-legacy/runtime-poc/README.md)의
activation gate 뒤에만 허용되며, 전체 Stage 순서는 이 문서가 소유한다.

## 6. 완료 산출물

- 독립 `opencheck.stage_i` 패키지
- strict Stage I contract
- read-only Repository·Security History Recon
- versioned scope selection과 ThreatContext
- bounded ScopeContextPack
- bounded untrusted history material
- Pass A/B/C PromptAssembler와 ModelAdapter port·FakeModelAdapter·OpenAIModelAdapter·settings factory
- isolated Critic과 typed refinement
- bounded Analysis Recon·LLM Orchestrator·LLM Analysis·LLM Critique target runtime
- grant-bound multi-LLM provider·tool·token·cost enforcement
- supported observation과 rejected finding 분리
- falsifiable RiskHypothesis
- merged coverage·typed run gap이 있는 deterministic StageIResult
- Stage I API
- positive·negative·history·security fixture
- 구 Stage별 runtime과 Stage II 선행 scaffold 제거


구현 상태는 [현재 구현 상태](현재_구현_상태.md)에서 관리한다.

## 7. Archive

- 대체되었거나 구현되지 않은 설계와 계획: archive 색인
- 이후의 시간순 기록: checkpoint log(2026-11-15 동결; 이후는 커밋 메시지·실험 유닛)
- 2026-11-05에 이 문서에서 옮긴 본문: 아래 표

| 이전 절 | 현재 위치 |
| --- | --- |
| §1 도입부, §1.3.1–§1.3.5, §1.12, §19 Amendment, §20 후속 서술 | baseline contract Part 2와 이력 파일 |
| §1.3, §1.4–§1.11, §2, §4–§15, §18–§19 | baseline contract Part 1 |
| §3, r11 terminal status, Graft-first V3 기록 | 이력 파일 |
| §16–§17 | baseline contract Part 1과 이력 파일 |
