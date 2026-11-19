---
id: EXP-0020
title: E2 baseline feasibility r2 — current product Stage I (source-review v8, unchanged) offline preflight on non-shallow, tree-identical rebuilds of the RepoPairBench dev 19 snapshots (no LLM)
status: TERMINAL
date: 2026-11-16
target: repopairbench-dev
run_ids: [rpb-dev-v8-baseline-preflight-20261116-r2]
impl_revision: 5e1fe80d
baseline: EXP-0019
changed_vars: [snapshot_preparation_nonshallow_rebuild]
unchanged: [EXP-0019 hypothesis, gate and harness v8_preflight.py (3ba79b2a content), source-review v8 product code unchanged, pinned Graft 0.21.1, no LLM/provider/Docker, DREA @f858c49a, dev partition only]
model_roles: {graph: graft-0.21.1@static}
raw_path: results/repopairbench/rpb-dev-v8-baseline-preflight-20261116-r2/
spec: null  # was docs/superpowers/specs/platform/pull-context-pipeline/detailed-spec.md (removed 2026-11-17; backup branch feat/working-security-graph-phase0)
generalization: exploratory
verdict: FAIL
supersedes: EXP-0019
lessons: ["PITFALLS#측정-11"]
---

## 가설

EXP-0019와 같다: 현재 제품 Stage I(source-review v8)이 실제 1–20 MB 저장소를 **수정 없이** 오프라인 preflight(intake + Graft 그래프 + v8 배치
계획)까지 처리하는가. EXP-0019는 얕은 checkout이라는 준비 결함으로 NOT_MEASURED였다(PITFALLS#측정-10).

## 설계

- 입력 준비만 바꾼다: 각 `-v` checkout을 `flatten_snapshot.py`로 단일 커밋·비얕은 저장소로 재구성하고, **tree id가 원본 HEAD tree와 같은 것만**
  사용(내용 동일). tree가 다르면 그 쌍은 `PREPARATION_MISMATCH`로 기록하고 실패로 센다.
- 실행·기록·예상 토큰 산식은 EXP-0019와 동일(`v8_preflight.py`, `--max-concurrent-sessions 4`, provider·Docker 없음).
- 사전 smoke: 대상이 아닌 dev-a 합성 앱의 얕은 clone으로 같은 준비·preflight 경로 통과 확인(tree 일치, 배치 4).

## 사전등록 게이트

EXP-0019와 동일. **BASELINE_FEASIBLE(→PASS)** ⇔ 성공 ≥ 13/19 → E2에서 메인 기준 암을 성공 쌍에 실행(비용 상한은 E2 사전등록에서).
**BASELINE_INFEASIBLE(→FAIL)** ⇔ 성공 ≤ 6/19 → 현재 Stage I은 실제 1–20 MB 저장소를 수정 없이 처리하지 못한다. 그 외 INCONCLUSIVE.
실패 코드가 다시 전부 준비 결함이면 FAIL로 쓰지 않고 NOT_MEASURED. 규칙 변경·재실행 튜닝 0회.

## Held-out 처리

dev만. RepoPairBench held-out 24 프로젝트·djangoat·dvpwa·DVGA 비접근.

## 결과

준비: tree 동일 재구성 **11/19**, 불일치 8(lms ×2·octoprint ×5·kohya_ss·lightning — `git archive` export 규칙 등으로 내용이 달라짐; 사전등록대로 실패로
셈. 하니스가 불일치 쌍도 preflight를 돌렸으나 판정에 영향 없음). preflight 성공 **0/19**. 하니스 `5e1fe80d`(preflight 코드 = `3ba79b2a`), 합계
약 1,192 s. raw: `results/repopairbench/rpb-dev-v8-baseline-preflight-20261116-r2/v8_preflight.json`.
- **내용 동일 11쌍 전부 제품 내부 실패**: `STATIC_INTAKE:TREE_ENTRY_UNSUPPORTED` 3(kitty·scout·authentik), `STATIC_INTAKE:TARGET_TOO_LARGE` 1(pymatgen),
  `STATIC:GRAFT_NONZERO_EXIT` 4(ParlAI ×2·Flask-AppBuilder·piccolo), `STATIC:GRAFT_GRAPH_INVALID` 1(horilla), `SOURCE_REVIEW_V4:CALLABLE_ID_UNSUPPORTED/
  UNMAPPED` 2(gpt_academic 438 s·pdm 294 s).
- 불일치 8쌍: `GRAFT_NONZERO_EXIT` 5, `ValidationError` 2, `WORKTREE_MISMATCH` 1.

## 결론

**FAIL(BASELINE_INFEASIBLE, 사전등록).** 현재 제품 Stage I(source-review v8)은 실제 RepoPairBench dev 저장소를 수정 없이 오프라인 preflight조차
통과하지 못했다 — 내용이 원본과 동일한 11쌍에서도 0/11, 실패 지점은 intake 트리 항목·크기 상한·Graft 실행·callable 매핑이다. 따라서 E2를 "메인
그대로 대 브랜치" 동일 조건 비교로 할 수 없고(사전등록 귀결), 브랜치는 독자 성능으로 평가한다. 한정: 실패 원인 분해는 닫힌 코드 기준이며 Graft
비정상 종료의 세부 원인(자원 한도 등)은 진단하지 않았다. dev·exploratory, 튜닝 0회.
