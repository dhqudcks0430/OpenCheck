---
id: EXP-0001
title: VulnPy source-review profile v7 (s2s paths, forwarding gate, closed classes, parallel waves) — r8
status: TERMINAL
date: 2026-11-06
target: vulnpy
run_ids: [vulnpy-static-source-review-v7-luna-medium-20261106-r1]
impl_revision: 7b56a8dab79072df2cd552590782c552741d4aa0
baseline: null
changed_vars: [source_to_sink_paths_arg_flows, forwarding_gate, closed_vulnerability_classes, parallel_sessions_waves]
unchanged: [VulnPy b81885e5, rebound V2 base request, Phase 0 21 gaps 34 batches, evidence loop E_max 3, Codex CLI 0.166.0]
model_roles: {graph_expansion: gpt-5.6-luna@medium, analysis: gpt-5.6-luna@medium, critique: gpt-5.6-luna@medium}
raw_path: results/vulnpy/vulnpy-static-source-review-v7-luna-medium-20261106-r1/
spec: null  # was docs/superpowers/specs/platform/2026-11-03-static-repository-analysis-product-design.md (removed 2026-11-17; backup branch feat/working-security-graph-phase0)
generalization: exploratory
verdict: INCONCLUSIVE
supersedes: null
lessons: []
---

## 가설

Host가 만든 source→sink 경로(ARG_FLOWS), forwarding gate, 닫힌 CWE 클래스와 병렬 wave가 r7(v6 profile) 대비
retained recall과 precision을 함께 올린다.

## 결과

- SUCCEEDED 34/34 batches, failed 0, waves 1 (stop NO_NEW_VERIFIED_EDGE), calls 89.
- mapped final retained_union recall 38/48 = 0.792, precision 38/52 = 0.731, explicit FP 14, unscorable 3.
- 기준선 r7(유닛 미백필): retained recall 28/48 = 0.583, precision 28/37 = 0.757.
- 기존 표의 terminal 판정은 `MIXED` (recall 상승, precision 하락) — 단일 방향 개선이 아니므로 verdict INCONCLUSIVE.

## 결론

recall은 크게 올랐지만 precision이 내려가 가설의 "함께 개선"은 성립하지 않았다. VulnPy는 튜닝 집합이므로
일반화 아님. 후속은 v8 profile(EXP-0002).
