---
id: EXP-0018
title: Pull-context E1 map coverage — does entry-point-first reading order put the CVE function's file in the early reading prefix (RepoPairBench dev 19 pairs, no LLM)
status: TERMINAL
date: 2026-11-16
target: repopairbench-dev
run_ids: [rpb-dev-e1-map-coverage-20261116-r1]
impl_revision: e07fc96e
baseline: EXP-0017
changed_vars: [entry_first_reading_order, exhaustive_file_partition]
unchanged: [Joern 4.0.677 pysrc2cpg via JoernExecutor (network-isolated), no LLM calls (D3 bridging excluded), DREA @f858c49a labels, dev partition only, non-test .py files only (scope.is_test_file)]
model_roles: {graph: joern-4.0.677@static}
raw_path: results/repopairbench/rpb-dev-e1-map-coverage-20261116-r1/
spec: null  # was docs/superpowers/specs/platform/pull-context-pipeline/detailed-spec.md (removed 2026-11-17; backup branch feat/working-security-graph-phase0)
generalization: exploratory
verdict: INCONCLUSIVE
supersedes: null
lessons: ["PITFALLS#측정-9"]
---

## 가설

Pull-context 설계 L1(전수 분할 + 진입점 우선 읽기 순서)이 의미가 있으려면, 진입점에서 호출 그래프로 가까운 파일부터 읽을 때 CVE 함수가 든 파일이
무작위 순서보다 훨씬 일찍 읽혀야 한다. 아니면 L1을 빼고 기존처럼 전체를 작은 묶음으로 읽는다(설계 §10 E1). LLM 없는 측정이다.

## 설계

- **대상**: RepoPairBench dev **19쌍 전부**(흐름·비흐름)의 취약(`-v`) 스냅샷, 라벨 = DREA `vuln_data.file_path`(held-out 줄은 저장소 필드로만 거름).
- **진입점(일반 규칙)**: W1 `request` 접근자 호출 보유 메서드 · W2 {route, get, post, put, patch, delete, api_route, websocket} 호출 데코레이터·`whitelist`
  · C1 `parse_args`/`parse_known_args`/`getenv`/`input`/`sys.argv`/`os.environ` 보유 메서드 · G1 {click, change, submit, upload, select, input,
  release, blur, load} 호출의 첫 위치 인자·`fn=` 함수. 대상 토큰 없음.
- **거리·일정**: Joern 앱 호출 엣지 BFS(D = 15, F 상한 없음), 파일 거리 = 그 파일 메서드의 최소 거리(미도달 = DISCONNECTED). 파일을 (거리, 경로) 순
  정렬, 토큰 = ⌈바이트/4⌉, 라벨 노출 위치 = (앞 파일 토큰 + 라벨 파일 토큰)/전체 비테스트 토큰.
- **지표**: coverage@p(p ∈ {0.10, 0.25, 0.50}) vs 균등 무작위 파일 순열 2,000회(시드 18) 기대값, 분할 크기 보고.

## 사전등록 게이트

Δ25 = coverage@0.25 − random@0.25. **KEEP_L1(→PASS)** ⇔ Δ25 ≥ +0.20 ∧ coverage@0.50 ≥ 0.70. **DROP_L1(→FAIL)** ⇔ Δ25 ≤ +0.05 →
L1을 빼고 전체 D0p 읽기로 설계 단순화. 그 외 INCONCLUSIVE. CPG 실패·라벨 파일 부재는 ERROR(미커버로 계산), ERROR > 19/3이면 INCONCLUSIVE.
규칙·D·진입점 규칙·정렬 규칙 변경과 재실행 튜닝 0회. n = 19라 비율 추정은 거칠다 — 투자 스크리닝이다.

## Held-out 처리

dev만. RepoPairBench held-out 24 프로젝트·djangoat·dvpwa·DVGA 비접근.

## 결과

19쌍 전부 측정(ERROR 0, Joern 합계 527 s), 하니스 `e07fc96e`. raw: `results/repopairbench/rpb-dev-e1-map-coverage-20261116-r1/map_coverage.json`.
- **coverage@0.10 / 0.25 / 0.50 = 0.000 / 0.474 / 0.632**, 무작위 기준 0.081 / 0.228 / 0.484 → Δ25 = **+0.246**(유지 기준 +0.20 충족),
  coverage@0.50 = 0.632(유지 기준 0.70 미달).
- 라벨 파일이 진입점에서 도달 14/19(그중 11쌍은 라벨 파일 자체가 진입점 규칙 메서드를 가진 거리 0), **미도달 5/19**(pdm·lms CWE-425·ParlAI ×2·
  piccolo — 진입점 규칙이 없는 라이브러리·ORM·설정 코드)는 일정 끝(노출 0.68–0.89)에 읽힌다.
- 진입점 도달 영역이 비테스트 토큰의 **중앙값 66%**(43–96%)라 범위 축소가 약하다. 거리 0 그룹이 커서 그 안은 경로 순 정렬에 맡겨지고, 그 결과
  coverage@0.10이 무작위보다 낮다(0.000 < 0.081). 도달 쌍의 노출 중앙값 0.217.

## 결론

**INCONCLUSIVE(사전등록).** 진입점 우선 순서는 도달 가능한 라벨을 무작위보다 앞으로 당기지만(Δ25 +0.25), 도달 영역이 코드 대부분이고 라벨의
26%가 진입점에서 도달하지 않아 50% 지점 커버리지가 기준에 못 미친다. L1 유지·제거는 owner 결정으로 넘긴다. 한정: n=19, DREA 편향, 일반 진입점 규칙,
D3 보강 제외. dev·exploratory, 튜닝 0회.
