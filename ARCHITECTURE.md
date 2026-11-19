# OpenCheck 아키텍처 (agent-centric, 2026-11-17)

> **읽는 순서**: 이 파일(지도) → 권위 문서 `docs/OpenCheck_OSS_분석_파이프라인_결정사항.md`(방향 기준, agent-centric)
> → 모듈별 상세 설계 `docs/design/README.md`(모듈 10개, 문서마다 계약·알고리즘·구현 단계), 설명은 `docs/structure/`.
> 구조 HTML: `docs/structure/index.html`(모듈별 1페이지).

## 1. 큰 그림 — 2 Stage
```
Stage 1 (정적, 에이전트)                         Stage 2 (동적 확정, 코어 밖)
타깃 repo ─▶ 후보 취약점 + 근거(cited_loci) + 신뢰도 ─▶ 샌드박스 실행으로 "진짜냐" 최종 판별
```
Stage 1 = 발견(후보). Stage 2 = FP 최종 판별. 환각이 남아도 Stage 2가 거른다.
Stage 2는 코어 밖 선택 확장이며 실행 계약은 미정이다. 반복 확정 루프의 네 에이전트
(Planner·Validation·Execution·Evaluation) 역할 설명은
[docs/references/stage2-legacy/agents/](docs/references/stage2-legacy/agents/README.md).

## 2. 역할 분리 — 에이전트가 "판단", 코드가 "접지"
| 종류 | 이름 | 하는 일 |
|---|---|---|
| 🤖 에이전트 | **Analysis** | 코드 읽고 취약점 가설 제안 + 등급·신뢰도 판단 (의미적 recon 포함) |
| 🤖 에이전트 | **Critique** | 별도 context에서 적대적 반박 → 유지/약화/제거 |
| 🤖 에이전트 | **Orchestrator** | Analysis↔Critique 호출 순서·예산 배분만 |
| ⚙️ 코드 | **Evidence Verifier** | 인용 path·line·hash가 스냅샷과 **일치하는지만** 확인 (reachability·등급·kill 안 함) |
| ⚙️ 코드 | **State Policy** | 허용 전이·round·budget 강제 (plain Python, LangGraph 아님) |
| ⚙️ 코드 | **Repository Tool Harness** | 파일 접근·탐색 기록 (클린룸·ledger) |

## 3. 단계별 흐름과 파일 매핑 (L0 → L4)

경로는 `src/opencheck/` 기준이다.

| 단계 | 책임 | 파일 | 상태 |
|---|---|---|---|
| **L0** 수집·열거 | 완전 인벤토리(모든 파일: source/manifest/비-source 텍스트/binary/vendor). `served`=크기/바이너리만, `provenance`(first_party/vendor/generated)는 별개 축 — cl. 11a | `core/repo_map.py`, `graph/cpg/discovery.py` | ✅ |
| **L0** CPG 그래프(context) | Joern projection → RepoMap; Joern 실패=typed gap(`project_graph_or_gap`→파일도구로 계속), fail-closed는 스냅샷/접근경계(SNAPSHOT_CHANGED)만 — cl. 11b | `graph/joern_projection.py`, `graph/repo_graph.py`, `graph/cpg/` | ✅ |
| **L1a** 커버리지 바닥 | (파일×위협모델) 의무 집합 | `core/dispatch.py` | ✅ |
| **L1** 호스트 바닥 조정 | 의무별 disposition 마감 | `core/reconcile.py` | ✅ |
| **L1** State Policy | 전이·budget 강제 (REFINE 루프, 코드) | `core/state_policy.py` | ✅ |
| **L1** Orchestrator | 호출·예산 (에이전트) | `agents/orchestrator.py` | 🟡 결정론 루프 (배치·budget 배분·동결·접지·REFINE·Critique 구동, 전이=`decide_next`만, 후보별 terminal record 전수·FloorOutcomeV1; analyze/critique/verify 주입; LLM 우선순위 판단·실 strict_room 연결 미구현) |
| **L2** Analysis | 후보 제안 + 등급 (에이전트) | `agents/analysis.py`, `agents/harness/analysis.md` | 🟡 스캐폴딩 (프롬프트 조립·fail-closed 파싱·주입 LlmFn; 실 strict_room 연결 미구현) |
| **(L2)** Evidence Verifier | 인용 접지 (코드) | `core/evidence_verifier.py` | ✅ (인용 실재 검증만, reachability/grade/kill 아님) |
| **L3** Critique | 적대적 반박 (에이전트) | `agents/critique.py`, `agents/harness/critique.md` | 🟡 스캐폴딩 (프롬프트 조립·fail-closed=RETAIN 파싱·§7 suppress 구조 결속→미충족 시 unresolved·주입 LlmFn; 실 strict_room 연결 미구현) |
| **L4** Scoring | 라벨 대조·ablation (dev 평가) | `evaluation/scoring/static_domain/scoring.py` | ✅ |

### ✅ drift 제거 완료 (옛 결정론 설계 → 에이전트로 대체)
- ✅ `grader.py`(결정론 witness→등급), `reject_validator.py`(결정론 sanitizer kill), `taint_adapter.py`(결정론 grade 도출), `critique.py`(결정론 전이·신뢰도표) **전부 제거됨**.
- L4 `scoring.py`의 Critique ablation은 **agent-centric disposition 어휘**(stands/weakened/suppressed/stands_conservative/inconclusive; clause 9)로 재조정됨 — suppressed=kill(post 제외), inconclusive=abstention(양 arm 제외).

## 4. 디렉터리 구조
```
src/opencheck/
  SKILL.md         지식 베이스 안내 (에이전트·하네스·플레이북 구성)
  agents/          🤖 analysis.py, critique.py, orchestrator.py(결정론 루프), prompt_common.py, harness/{analysis,critique}.md
  core/            ⚙️ 접지: repo_map, dispatch, reconcile, discovery, evidence_verifier, state_policy, cwe_view1003
  graph/           코드 그래프 = 에이전트의 맥락·도구: joern_projection, repo_graph
    cpg/           Joern CPG 실행·투영 (네트워크 격리, 파싱만)
    schema/        근거 출처(provenance) enum·발급 권한 (leaf)
  threat_models/   도메인별 위협모델 (recipe v1, threat-model v2 로더) + data/
  playbooks/       취약점 유형별 추론법 MD (injection, broken-access-control, insecure-config, business-logic) + v2 yaml 초안
  memory/          LLM-Wiki 자기진화 (궤적 → 교훈 제안, 권한 경로 쓰기는 applier만)
  contracts/       공통 계약 (StrictModel, 정규 해시)
evaluation/
  scoring/         static_domain (L4 채점), answer_key (VulnPy 정답지 채점기)
  harnesses/       egv (strict_room 클린룸·discover·witness·bridge), crossfile (budget 원장 등)
tests/             src 구조와 같은 배치 (+ arch/, evaluation/, scripts/)
```
CoRedteam-CTF의 `agents/ core/ templates/ memory/` 구성을 따랐다 (`templates/builtin` ↔ `playbooks/`).

## 5. 핵심 불변식
1. 접지 ≠ 채점 (하네스는 인용 실재만, 등급·판정은 에이전트)
2. 보수적 Critique (약한 근거로 진짜 후보 못 지움)
3. 바닥 축소 금지 + 의무 조용히 사라짐 금지
4. no 타깃토큰 · strict_room 클린룸 · held-out 매니페스트+확인 · 모든 repo 조각 ledger 과금
5. 측정 전수 보존 (실패·기각도 평가 코호트에 포함)

---
*이 문서는 현재 구현 상태를 요약한 지도입니다. 계약의 최종 권위는 §3의 detailed-spec과 결정사항 문서입니다.*
