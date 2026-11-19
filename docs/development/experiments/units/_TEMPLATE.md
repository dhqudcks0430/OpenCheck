---
# Copy to units/EXP-<next 4-digit id>-<slug>.md before execution (status PLANNED, verdict PLANNED).
# Contract: docs/design/infra/experiment-registry.md
# One line per field. Values: a scalar, null, [a, b] or {key: value}; " # ..." is a comment.
# Before writing: python3 scripts/build_experiment_registry.py query --target <t> --var <v>
# A precedent with the same target and changed_vars is continued through supersedes, not forked.
id: EXP-0000
title: one-line description of what is compared
status: PLANNED              # PLANNED | RUNNING | TERMINAL; TERMINAL units are immutable records
date: 2026-01-01             # registration date
target: vulnpy               # target slug, or [vulnpy, pygoat] for one multi-target run
run_ids: [vulnpy-example-20260101-r1]
impl_revision: 0000000       # exact committed implementation SHA (7-40 hex) fixed before execution
baseline: null               # comparison unit id, or null
changed_vars: [example_variable]   # snake_case identifiers; the precedent-lookup key with target
unchanged: [target commit, model and effort, budgets]
model_roles: {analysis: gpt-5.6-luna@medium, critique: gpt-5.6-luna@medium}
raw_path: results/vulnpy/vulnpy-example-20260101-r1/   # must exist once RUNNING or TERMINAL
spec: null                   # repository path of the governing spec, or null
generalization: exploratory  # exploratory (tuning/dev set) | held-out (frozen, preregistered)
verdict: PLANNED             # PLANNED until terminal; then PASS | FAIL | INCONCLUSIVE | NOT_MEASURED
supersedes: null             # the unit this one continues; superseded_by is derived by the build
lessons: []                  # links to the lessons this experiment produced
---

## 가설

무엇을 기대하는가 (1~2문장).

## 결과

핵심 지표만 (recall/precision/TP/FP 또는 상태). 생성되지 않은 지표는 NOT_MEASURED 또는 INCONCLUSIVE로 쓰고 0으로
쓰지 않는다. 시계열 narrative는 이 유닛의 결과 절과 커밋 메시지에, raw 내용은 `results/`에, 교훈은 `PITFALLS.md`에 둔다.

## 결론

의미와 일반화 범위 (exploratory이면 "일반화 아님"을 명시). 다음 후보 1줄.
