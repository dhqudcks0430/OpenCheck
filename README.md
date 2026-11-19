# OpenCheck

**고정된 OSS 소스 스냅샷에서 취약점 후보를 찾고, 각 후보를 코드 근거와 함께 제시하는 에이전트 중심 정적 보안 분석기.**

OpenCheck는 저장소에 "안전" 도장을 찍는 도구가 아니다. 정확히 고정한 스냅샷 하나를 놓고 다음 네 질문에 답한다.

1. 어떤 공격 표면과 취약점 가설이 있는가?
2. 각 가설을 어떤 코드 근거가 지지하거나 반박하는가?
3. 분석하지 못했거나 확실하지 않은 영역은 어디인가?
4. 그래서 이 OSS에 어떤 권한(capability)을 허용하거나 거부해야 하는가?

## 파이프라인

```
Stage 1 (정적, 핵심)                                               Stage 2 (동적 확정, 선택·코어 밖)
스냅샷 ─▶ 후보 취약점 + 인용 근거 + 신뢰도 + 커버리지 ─────────▶ 샌드박스 실행으로 진짜인지 최종 판별
```

**판단은 에이전트, 사실 확인은 코드**가 맡는다.

| 종류 | 구성 요소 | 하는 일 |
|---|---|---|
| 🤖 에이전트 | **Analysis** | 코드를 읽고 공격 표면을 찾아 취약점 가설·등급·신뢰도를 제안 (의미적 recon 포함) |
| 🤖 에이전트 | **Critique** | 별도 맥락에서 적대적으로 반박해 후보를 유지·약화·제거 |
| 🤖 에이전트 | **Orchestrator** | Analysis↔Critique 호출 순서와 예산 배분 |
| ⚙️ 코드 | **Evidence Verifier** | 인용한 경로·줄·해시가 스냅샷과 실제로 일치하는지만 확인 |
| ⚙️ 코드 | **State Policy** | 허용된 상태 전이·라운드·예산 강제 |
| ⚙️ 코드 | **Repository Tool Harness** | 파일 접근·탐색 기록, LLM 클린룸, 예산 원장 |

단계는 L0(스냅샷 열거·코드 그래프) → L1(파일×위협모델 커버리지 바닥) → L2(Analysis) → L3(Critique) →
L4(정답 라벨 대조 채점)이다. 에이전트는 도메인별 **위협모델**(탐지 규칙)과 **플레이북**(추론 방법:
injection · authz · config · 금융 로직)을 받아 일한다. 단계별 파일과 구현 상태는
[`ARCHITECTURE.md`](ARCHITECTURE.md)에 있다.

**현재 상태:** Milestone 1(injection 도메인 L0→L4) 구현 중. L0·L1 바닥과 L4 채점, Evidence Verifier,
State Policy는 구현됨. Analysis·Critique·Orchestrator 에이전트는 구현이 진행 중이다. 아무 대상에나 Stage 1을 돌려
Stage 2 인계 파일(`stage1-handoff.json`)을 만드는 실행기가 있다(아래 "실행").

## 모듈과 문서

OpenCheck는 **에이전트 중심 분석기이고 결정론 분석기가 아니다.** 보안 판단(어디를 볼지, 후보·등급·신뢰도, 반박으로 죽일지)은
전부 에이전트가 하고, 코드는 인벤토리·인용 확인·상태 전이·예산·클린룸·커버리지 대조만 맡는다.

파이프라인은 모듈 10개다. 모듈마다 문서가 둘 있다.

- **구조 페이지** [`docs/structure/index.html`](docs/structure/index.html) — 처음 보는 사람용. 모듈이 하는 일, 알고리즘,
  **어떤 실험이 이 구조를 고르게 했는지**, 버린 대안.
- **설계 문서** [`docs/design/`](docs/design/README.md) — 구현 에이전트용. 계약·알고리즘·불변식·테스트·구현 단계.

| 모듈 | 하는 일 |
|---|---|
| 01 수집·인벤토리 | 스냅샷 고정, 모든 파일과 구조적 공격 표면 후보를 인벤토리 (완결성 기준) |
| 02 위협모델 | 유형별 위협모델 데이터 + 추론 방법론 playbook, 공통 harness 1개에 조립 |
| 03 recon·커버리지 | recon 에이전트가 표면·신뢰경계·유형을 판단해 담당 Analysis 배치, 사후 대조로 누락을 드러냄 (`build_floor` 대체) |
| 04 Analysis | 진입점에서 출발해 파일을 건너 sink까지 따라가는 멀티턴 탐색 |
| 05 족적 그래프 | 에이전트가 밟은 자취를 호스트가 보관하는 외부 메모리. 교차 경계 흐름을 잇고 sink→source 역추적으로 오탐을 강등 |
| 06 Critique·왕복 | 결정적 반박이면 kill, 근거 부족이면 Analysis에 보강(REFINE) 요청, 다 쓰면 kill 없이 Stage 2로 |
| 07 오케스트레이션 | Orchestrator·State Policy(전이·라운드·예산)·Evidence Verifier(인용 실재 확인만) |
| 08 예산·클린룸 | 모든 분석 LLM 호출은 strict_room 클린룸 + 토큰 장부 |
| 09 채점·실험 | ScoringV1(정답 라벨 1:1 매칭)과 사전등록 실험 레지스트리 (dev 평가) |
| 10 Stage 2 | 넘겨받은 후보를 샌드박스에서 재현해 최종 판별 (코어 밖, 미구현) |

구조 선택의 근거 실험 예: 전체 CPG 순회 발견을 버림(EXP-0017 교차파일 흐름 2/9), 역추적은 삭제 대신 강등
(EXP-0025 하드 코퍼스에서 진짜 후보 오삭제 0/7·오탐 제거 5/7), REFINE 왕복 도입(EXP-0022·0023에서 놓친 1건이 접지 실패 후 종료).
실험 유닛은 [`docs/development/experiments/`](docs/development/experiments/README.md)에 있다.

구현 순서: ① Critique↔Analysis REFINE 왕복 → ② 족적 스키마·요약 → ③ 멀티턴 analyze → ④ `build_floor` 대체.

## 디렉터리

CoRedteam-CTF의 `agents/ · core/ · templates/ · memory/` 구성을 따랐다.

```
src/opencheck/
  agents/          🤖 Analysis · Critique · Orchestrator, harness/ 에이전트별 프롬프트 (+ SKILL.md 지식 베이스 안내)
  core/            ⚙️ 열거·커버리지 바닥·후보 계약·Evidence Verifier·State Policy
  graph/           Joern CPG(cpg/)·RepoMap 투영·근거 출처 enum(schema/) — 에이전트의 맥락·도구
  threat_models/   도메인별 위협모델 + data/
  playbooks/       취약점 유형별 추론법 MD (injection · 접근통제 · 설정 · 비즈니스 로직)
  memory/          LLM-Wiki 자기진화 메모리 (실험 궤적 → 교훈 제안)
  contracts/       공통 계약
evaluation/
  scoring/         L4 채점 (static_domain, Stage 1 실행기 stage1_run.py), VulnPy 정답지 채점기 (answer_key)
  harnesses/       실험 하네스: egv (클린룸·discover·witness), crossfile (예산 원장)
docs/
  OpenCheck_OSS_분석_파이프라인_결정사항.md   방향 권위
  design/NN-<module>.md  design/infra/            모듈별 설계 문서(계약·구현 단계), 인프라 설계
  structure/                                     모듈별 설명 HTML (알고리즘·근거 실험·버린 대안)
  development/                                   work item, 실험 유닛(EXP-0001…), 개발 규칙
  references/                                    Co-RedTeam 참고, Stage 2 참고 자료
tests/                                           src와 같은 배치
schemas/  scripts/  results/(요약만 공개)
.claude/skills/                                  stage1 · stage2 실행 스킬
```

## 실행

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[test]'
.venv/bin/pytest -q                                  # 오프라인 테스트 (Joern·LLM 불필요)
python3 scripts/build_structure_docs.py --check      # 구조 문서 최신 여부
python3 scripts/build_experiment_registry.py --check # 실험 레지스트리 최신 여부
```

Stage 1을 대상 저장소에 돌려 `report.json`과 Stage 2 인계 파일 `stage1-handoff.json`을 쓴다. 인계 파일에는 남은
후보만 들어간다.

```bash
PYTHONPATH=src:. python3 evaluation/scoring/static_domain/stage1_run.py --target <repo> --mode dry   # 과금 없음
PYTHONPATH=src:. python3 evaluation/scoring/static_domain/stage1_run.py --target <repo> --mode real --budget 50
```

Claude Code 스킬 `stage1`·`stage2`(`.claude/skills/`)가 이 실행과 Stage 2 확정 루프를 안내한다. Stage 2는 아직 런타임
코드가 없고, [역할 문서](docs/references/stage2-legacy/agents/README.md)를 따르는 절차다.

실제 Joern이나 분석 LLM이 필요한 테스트는 환경 변수로 opt-in한다(`SDA_JOERN=1`, `EGV_JOERN=1`,
`EGV_CLEANROOM=1` 등). 분석 LLM 호출은 모두 클린룸(`strict_room`)을 거친다.

## 안전 원칙

- 분석 대상 코드는 실행하지 않는다 (Joern은 파싱만, 네트워크 격리).
- 분석 프롬프트에 대상 저장소 고유 토큰을 넣지 않는다. LLM 호출은 도구·사용자 설정·전역 지시를 차단한 클린룸에서만 한다.
- held-out 평가 대상은 사전 등록·매니페스트·소유자 확인 없이는 실행하지 않는다.
- 커버리지 바닥은 줄이지 않고, 의무가 조용히 사라지지 않게 한다. 실패·기각 결과도 모두 측정 기록에 남긴다.

## 문서

[`docs/README.md`](docs/README.md)에 읽는 순서가 있다. 실험 기록은
[`docs/development/experiments/`](docs/development/experiments/README.md), 교훈과 정정은 [`PITFALLS.md`](PITFALLS.md),
작업 규칙은 [`AGENTS.md`](AGENTS.md)에 있다.
