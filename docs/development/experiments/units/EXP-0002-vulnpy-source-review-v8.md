---
id: EXP-0002
title: VulnPy source-review profile v8 (Critique trigger standard, ENTRY_RETURN, input points along path) — r9
status: TERMINAL
date: 2026-11-06
target: vulnpy
run_ids: [vulnpy-static-source-review-v8-luna-medium-20261106-r1]
impl_revision: f88400ee30c402ebadfdc1cd1461041e782a4351
baseline: EXP-0001
changed_vars: [critique_trigger_standard, entry_return_operation_kind, input_points_along_path]
unchanged: [VulnPy b81885e5, r8 base request rebound, Phase 0 21 gaps 34 batches, forwarding gate, closed classes, waves max 3, Codex CLI 0.166.0]
model_roles: {graph_expansion: gpt-5.6-luna@medium, analysis: gpt-5.6-luna@medium, critique: gpt-5.6-luna@medium, evidence_analysis: gpt-5.6-luna@medium, evidence_critique: gpt-5.6-luna@medium}
raw_path: results/vulnpy/vulnpy-static-source-review-v8-luna-medium-20261106-r1/
spec: null  # was docs/superpowers/specs/platform/2026-11-03-static-repository-analysis-product-design.md (removed 2026-11-17; backup branch feat/working-security-graph-phase0)
generalization: exploratory
verdict: PASS
supersedes: EXP-0001
lessons: []
---

## 가설

RETAIN마다 trigger {basis, input, effect}를 요구하고, entry RETURN을 ENTRY_RETURN으로 분리하고, 경로를 따라
input point를 주면 r8 대비 recall과 precision이 모두 오른다.

## 결과

- SUCCEEDED 34/34 batches, failed 0/blocked 0, waves 1, calls 92, wall time 14.8 min.
- mapped final retained_union 63 candidates: TP 39 / EXPLICIT_FP 14 / UNSCORABLE 6.
- recall 39/48 = 0.8125 (r8 0.792), precision 39/53 = 0.736 (r8 0.731).
- tokens total in 6602498 / out 113401; waves 2-3 NOT_MEASURED (실행되지 않음).

## 결론

VulnPy에서 recall·precision 모두 소폭 개선(PASS). VulnPy는 튜닝 집합이므로 일반화 아님 — held-out 검증은
EXP-0003에서 이 이득이 전이되지 않았음을 보였다.
