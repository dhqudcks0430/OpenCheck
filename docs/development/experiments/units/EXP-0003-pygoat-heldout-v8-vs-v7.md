---
id: EXP-0003
title: PyGoat paired held-out source-review v8 vs v7 (generalization of the VulnPy r9 gain)
status: TERMINAL
date: 2026-11-06
target: pygoat
run_ids: [pygoat-static-source-review-v7-luna-medium-h1, pygoat-static-source-review-v8-luna-medium-h1]
impl_revision: 439842b5b9e1786cc4c739ca7e167a177b32810e
baseline: null
changed_vars: [critique_trigger_standard, entry_return_operation_kind, input_points_along_path]
unchanged: [PyGoat 2aa4cc14 whole repository, shared reviewed label set 5ed0283d, v7 arm run first, no target-specific rule or prompt]
model_roles: {graph_expansion: gpt-5.6-luna@medium, analysis: gpt-5.6-luna@medium, critique: gpt-5.6-luna@medium, evidence_analysis: gpt-5.6-luna@medium}
raw_path: results/pygoat/pygoat-static-source-review-v8-vs-v7-luna-medium-h1/
spec: null  # was docs/superpowers/specs/platform/2026-11-03-static-repository-analysis-product-design.md (removed 2026-11-17; backup branch feat/working-security-graph-phase0)
generalization: held-out
verdict: FAIL
supersedes: null
lessons: []
---

## 가설

VulnPy r9(EXP-0002)의 v8 규칙 이득이 동결된 held-out PyGoat에서도 v7 대비 recall/precision 개선으로 전이된다.
두 arm은 같은 하네스 revision I(439842b5)에서 실행되고 v8 arm은 product revision P(f88400ee)의 profile이다.

## 결과

- 두 arm 모두 INCOMPLETE run (46/47 batches SUCCEEDED, 1 NO_PROGRESS, 0 failed).
- 공통 분모 paired recall 13/19 = 0.684 (두 arm 동일), explicit-counterexample precision 1.0 (두 arm 동일).
- v7 arm 단독: mapped final recall 14/20 = 0.70; 라벨 27건 중 7건 NOT_MEASURED (분모 밖).
- 기존 표의 terminal 판정 `NOT_IMPROVED` → verdict FAIL. target-intrinsic hint 존재는 두 arm 공통 오염 한계.

## 결론

VulnPy r9 이득은 held-out으로 전이되지 않았다. 이 실행 이후 PyGoat는 이후 profile에 대해 exploratory로만
쓴다(동결 held-out 자격 소진). 일반화 주장은 새 동결 held-out 타깃에서만 가능.
