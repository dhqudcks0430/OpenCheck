---
id: EXP-0019
title: E2 baseline feasibility — does the current product Stage I (source-review v8, unchanged) accept real 1-20 MB repositories (offline preflight, RepoPairBench dev 19 snapshots, no LLM)
status: TERMINAL
date: 2026-11-16
target: repopairbench-dev
run_ids: [rpb-dev-v8-baseline-preflight-20261116-r1]
impl_revision: 3ba79b2a
baseline: EXP-0018
changed_vars: [current_pipeline_baseline_feasibility]
unchanged: [source-review v8 product code unchanged (smoke prepare steps), pinned Graft 0.21.1, no LLM/provider/Docker, DREA @f858c49a, dev partition only, same 19 snapshots as EXP-0018]
model_roles: {graph: graft-0.21.1@static}
raw_path: results/repopairbench/rpb-dev-v8-baseline-preflight-20261116-r1/
spec: null  # was docs/superpowers/specs/platform/pull-context-pipeline/detailed-spec.md (removed 2026-11-17; backup branch feat/working-security-graph-phase0)
generalization: exploratory
verdict: NOT_MEASURED
supersedes: null
lessons: ["PITFALLS#측정-10"]
---

## 가설

E2(브랜치 대 메인 Stage I 비교)의 기준 암은 메인의 현재 제품 Stage I(source-review v8)을 **수정 없이** 실행해야 한다(명세 amendment
"evaluation order"). 그런데 v8은 VulnPy·PyGoat(소형)에서만 실행됐고 그래프 상한(≤4 MB, ≤100k 노드, ≤200k 엣지)이 있다. 실제 1–20 MB 저장소에서
오프라인 preflight(intake + Graft 그래프 + v8 배치 계획)가 통과하는지부터 잰다. 통과하지 못하면 E2 기준 암 자체가 성립하지 않는다.

## 설계

- 대상: EXP-0018과 같은 RepoPairBench dev 19쌍의 취약(`-v`) 스냅샷 checkout(수정 커밋의 부모).
- 실행: `scripts/run_source_review_v8_smoke.py`의 `prepare()` 세 단계(target intake → all-surfaces preflight → v8 preflight, `--max-concurrent-sessions 4`)를
  합성 대상 대신 실제 checkout으로 그대로 실행. provider·자격증명·Docker 없음. 실패는 닫힌 코드(또는 예외 타입명)만 기록.
- 기록: 성공 여부·실패 코드, 계획 배치 수(`rule_only_batches_admitted`), gap 수, site kind, 소요 시간. 예상 토큰 = 배치 × EXP-0002 배치당 토큰
  (약 197k) — 판정에 쓰지 않는 기술 통계.

## 사전등록 게이트

**BASELINE_FEASIBLE(→PASS)** ⇔ preflight 성공 ≥ ⌈2·19/3⌉ = 13 → E2에서 메인 기준 암을 성공 쌍에 대해 실행(비용 상한은 E2 사전등록에서 고정).
**BASELINE_INFEASIBLE(→FAIL)** ⇔ 성공 ≤ ⌊19/3⌋ = 6 → 현재 제품 Stage I은 실제 1–20 MB 저장소를 수정 없이 처리하지 못한다(그 자체가 교체 판단의
결정적 사실; 브랜치는 메인과의 동일 조건 비교 대신 독자 성능으로 평가). 그 외 INCONCLUSIVE. 규칙 변경·재실행 튜닝 0회.

## Held-out 처리

dev만. RepoPairBench held-out 24 프로젝트·djangoat·dvpwa·DVGA 비접근.

## 결과

19쌍 전부 `PREFLIGHT_FAILED`, 코드 **`STATIC_INTAKE:SHALLOW_REPOSITORY`**(각 0.0 s). 하니스 `3ba79b2a`. raw:
`results/repopairbench/rpb-dev-v8-baseline-preflight-20261116-r1/v8_preflight.json`. 게이트 산식은 성공 0/19 ≤ 6이지만, 실패는 전부 **실험 준비 결함**
(EXP-0017용으로 `git fetch --depth 2`로 받은 얕은 checkout)을 product intake가 거부한 것이다. Graft 그래프·크기 상한·배치 계획에는 도달하지 않았다.

## 결론

**NOT_MEASURED.** 가설(현재 Stage I이 실제 1–20 MB 저장소를 수정 없이 처리하는가)은 측정되지 않았다 — 산식상 FAIL을 판정으로 쓰지 않는다. 입력 준비를
고친 후속 유닛(EXP-0020: 스냅샷 내용을 단일 커밋 저장소로 재구성하고 tree id가 원본 부모 커밋과 같음을 검증)이 같은 게이트로 다시 잰다.
