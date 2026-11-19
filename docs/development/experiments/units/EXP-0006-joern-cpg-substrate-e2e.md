---
id: EXP-0006
title: Joern CPG substrate adapter (WI-10) E2E — DVNA jssrc2cpg, VulnPy and PyGoat pysrc2cpg vs r12 engine-discovered candidates (T1/T2/T3/T10)
status: TERMINAL
date: 2026-11-13
target: [dvna, vulnpy, pygoat]
run_ids: [cpg-substrate-e2e-20261113-r1]
impl_revision: 2d8134641d8ac31d58ba002b899cbb99b5701d46
baseline: null               # r12 raw engine output (results/vulnpy/vulnpy-slice-judged-e2e-20261109-r12/out_*.json), not a registered unit
changed_vars: [cpg_substrate_adapter]
unchanged: [dvna 9ba473a, vulnpy b81885e, pygoat 2aa4cc1 (labs/ copy as in r12), Joern 4.0.677 + JDK21, r12 source/sink idioms via design-4 policy, provisional CpgLimitsV1]
model_roles: {discovery: joern-4.0.677@deterministic}   # no LLM calls in this run
raw_path: results/multi-target/cpg-substrate-e2e-20261113-r1/
spec: docs/design/infra/cpg-substrate.md
generalization: exploratory
verdict: PASS
supersedes: null
lessons: []
---

## 가설

제품 어댑터(`cpg_substrate`)가 실 Joern으로 DVNA(jssrc2cpg)·VulnPy(pysrc2cpg)를 투영하면 `CpgProjectionV1` 검증을 통과하고,
`CpgStageIViewV1` 후보가 r12 engine-discovered 후보(DVNA 5·VulnPy 14·PyGoat 7)를 누락 없이 포함하며(누락 시 항목별 사유),
같은 입력 2회 투영이 바이트 동일하고 telemetry(wall/RSS/size)가 projection 밖에 기록된다. LLM/provider 호출·recall 판정·튜닝 없음(PyGoat는 코디네이터 승인 2026-11-13,
결정론 substrate 실증만; held-out LLM 평가 산출물 미접근).

## 결과

- Revision `2d813464`, Joern 4.0.677, 네트워크 격리 1, LLM 호출 0. Analysis admission·pre/post-Critique·discard/unresolved: NOT_MEASURED(해당 단계 없음).
- DVNA: `PARTIAL`(12/14, 미니파이 벤더 2개 미파싱)→CPG 채택, 후보 5, r12 엔진 5 대비 누락 0, 2회 바이트 동일.
- PyGoat: `OK` 30/30, 후보 10, r12 엔진 7 대비 누락 0, 6빌드 바이트 동일.
- VulnPy: `OK` 41/41, 후보 0, r12 엔진 14 전부 누락 — 사유 (a) `get_trigger` getattr 디스패치 단절(스펙 §3 알려진 한계),
  (b) r12 handler-param 소스를 ④가 표현 불가. 2회 바이트 동일.
- Telemetry(wall/RSS/CPG): DVNA 25.9s/422MB/308KB, VulnPy 24.8s/426MB/517KB, PyGoat 28.1s/440MB/830KB; projection 밖.
- 사전 실행(PLANNED 중)에서 결함 2건 발견·수정 후 재고정: 동적 호출 오분류, pysrc2cpg 빌드 비결정성에 의한 바이트 차이.

## 결론

가설 성립(VulnPy는 가설이 허용한 항목별 사유부 비동등). 표현 가능한 소스에서 CPG 경로는 r12 엔진 baseline과 동등하고
끝점 수준에서 결정론적이다. 세 타깃 모두 개발/튜닝에 쓰인 타깃이라 일반화 아님. 다음 후보: ④ 파라미터 소스 확장 후 VulnPy T3 재측정.
