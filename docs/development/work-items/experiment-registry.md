# experiment-registry: 실험 유닛 + 생성 인덱스 (Phase 1)

- 상태: `IMPLEMENTED_PENDING_REVIEW` (독립 Codex 리뷰·코디네이터 커밋 대기)
- 위험도: high (거버넌스·convention 변경)
- 상세 설계: [Experiment Registry](../../design/infra/experiment-registry.md)
- 확장 규칙: `AGENTS.md` `## E2E experiment comparison record` 끝의 `### Amendment — 2026-11-12`

## 목표

실험 기록의 원천을 `docs/development/experiments/units/EXP-<id>-<slug>.md`로 옮기고, `registry.json`과 README
생성 블록을 `scripts/build_experiment_registry.py`로 만들며, 계획 전 선례 조회(`query`)와 dedup 규칙을 강제한다.

## 비목표

- 설계 지시서 §10 Control Room 연결, 기존 README 표 전체 백필·재작성, `results/` raw 변경.
- `PITFALLS.md` 생성, `run_heldout.py`/revision gate의 README 의존 전환(후속 WI).
- 의존성: `lessons`↔PITFALLS 앵커 연결·조회(설계 지시서 §5-6)는 Phase 0(`sevengill`의 `PITFALLS.md`) 머지 후 활성화.
  그 전까지 `lessons`는 빈 목록이며 앵커 검사 없음.

## 수용 기준

- `python3 scripts/build_experiment_registry.py --check` exit 0, `validate` exit 0.
- `validate`가 고의 불량 유닛을 exit 1로 거부하고 build는 아무것도 쓰지 않는다(exit 2).
- `registry.json`·README 블록은 units에서 생성(드리프트 0), README 블록 밖 기존 표는 바이트 보존.
- 대표 유닛 3~5개 TERMINAL 백필; AGENTS.md 변경은 해당 절 끝 amendment 추가로 한정.

## 검증 증거 (2026-11-13, 워크트리 base `c6dc2888`)

- `--check` exit 0; `validate` → `experiment units valid`.
- `pytest tests/scripts/test_build_experiment_registry.py` → 40 passed (Codex 1차 수정 후; jsonschema Draft 2020-12 교차검증 포함, skip 0).
- `pytest tests/scripts` + README 의존 held-out 테스트 3개 파일 → 699 passed, 31 errors; errors는 전부
  `test_heldout_run_entry_sequence.py` fixture의 "needs /var/tmp and the pinned Graft tool"(워크트리에 node_modules 없음),
  이번 변경과 무관한 기존 환경 조건.
- README diff: 1행 뒤 14줄 삽입만. `git diff --check` clean.

## 백필 (요약 수준, TERMINAL)

EXP-0001 VulnPy v7 r8 (INCONCLUSIVE, 원 판정 MIXED) → EXP-0002 VulnPy v8 r9 (PASS, supersedes 0001);
EXP-0003 PyGoat paired held-out v8 vs v7 (FAIL, 원 판정 NOT_IMPROVED); EXP-0004 VulnPy 단일 orchestrator E2E
(INCONCLUSIVE, 원 판정 PARTIAL) → EXP-0005 config-free 3-타깃 (INCONCLUSIVE, 사전등록 없음·사후 백필).
한계: EXP-0005는 기존 표에 행이 없었고 effort 미고정이라 `@unpinned`; `lessons`는 PITFALLS.md 부재로 전부 빈 목록.

## 리뷰 처분

독립 Codex 리뷰 전. 의도적 설계 차이 3건(§5.1: 유도 `superseded_by`, registry 객체 래핑, README 블록 방식)은
리뷰 시 확인 대상.

Codex 리뷰 1차 (2026-11-13) — 처분:
- [High] 백필 테스트의 전체 유닛 수 ≤5 상한 → 수정: 상한 제거, EXP-0001~0005 id 존재 단언으로 교체; 저장소 사본에
  6번째 정상 유닛을 넣어 build/`--check`/validate 통과를 증명하는 회귀 테스트 추가.
- [Medium] 비문자열 id/baseline/supersedes(및 status/verdict)를 dict 키·집합 원소로 사용해 TypeError → 수정: `_key` 가드,
  해당 유닛은 계보·인덱스 제외, validate exit 1·build exit 2. 회귀 테스트 5종(id 목록/맵, supersedes 목록, baseline 맵,
  status 목록) 추가. `pytest tests/scripts/test_build_experiment_registry.py` → 40 passed; `--check` exit 0.
- [Medium 메모] PITFALLS 연결 → 비목표 의존성으로 명시(위), `lessons` 앵커 미기입.

## Living specification 영향 (제안 텍스트 — 코디네이터 반영)

- `docs/Agent_Workflow_통합_명세서.md` 개발 단위 표에 추가: "Experiment Registry — 실험 유닛(원천)과 생성 인덱스
  (`registry.json`, README 블록), 계획 전 선례 조회·dedup. 상태 IMPLEMENTED_PENDING_REVIEW. 상세:
  `docs/specs/experiment-registry/2026-11-12-experiment-registry-design.md`. 위치: 개발 하네스
  (제품 런타임과 독립), 선행 의존 없음; Control Room 연결은 후속."
- `docs/현재_구현_상태.md` 개발 하네스 절에 추가: "실험 registry Phase 1 구현: units 5개(TERMINAL 백필),
  `build_experiment_registry.py` build/--check/validate/query, `schemas/experiment-registry.schema.json` 로드 시 검증,
  테스트 40 passed. 미구현: 기존 표 전체 백필, PITFALLS.md, held-out 하네스의 README 의존 전환, Control Room 연결."
