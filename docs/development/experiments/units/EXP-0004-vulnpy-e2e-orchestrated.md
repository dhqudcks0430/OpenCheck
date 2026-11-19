---
id: EXP-0004
title: VulnPy full pipeline in one orchestrator (GRAPH grounding → Analysis → Critique → Stage II loop)
status: TERMINAL
date: 2026-11-10
target: vulnpy
run_ids: [vulnpy-e2e-orchestrated-20261110-r1]
impl_revision: 2c2587abb35602bcf1c421a8c9095833f22d9d35
baseline: null
changed_vars: [single_orchestrator_full_pipeline]
unchanged: [VulnPy b81885e, docker image ocvulnpy:b81885e --network=none, IAST shim evaluation/three_layer_poc/iast, 4 candidates]
model_roles: {planner: gpt-5.6-luna@medium, evaluation: gpt-5.6-luna@medium, analysis: gpt-5.6-luna@medium, critique: gpt-5.6-luna@medium}
raw_path: results/vulnpy/e2e-orchestrated-20261110-r1/
spec: null
generalization: exploratory
verdict: INCONCLUSIVE
supersedes: null
lessons: []
---

## 가설

결정론 grounding → agent Analysis → agent Critique → handoff → Stage II 4-agent 루프를 한 실행에 연결하면
실행 가능한 후보(sqli/xss/xxe)가 CONFIRMED로 종료된다.

## 결과

- 7개 stage 모두 처음으로 end-to-end 실행; grounding filter 1/1, IAST Oracle이 c3 XXE를 독립 CONFIRMED.
- Critique 1차 3/3 reject, c2의 hallucinated sink를 잡음.
- halt-CONFIRMED 0/3 — Planner 라우트 유도 실패(c1 3× BLOCKED), c3에서 Evaluation agent FAILED vs Oracle CONFIRMED.
- 기존 표의 terminal 판정 `PARTIAL / E2E_PLUMBING_PASS_AGENT_LAYER_BOTTLENECK` → verdict INCONCLUSIVE.
- 같은 raw 디렉터리의 v2-v6 후속 변형은 이 유닛에 포함되지 않는다(요약은 기존 표 행).

## 결론

배관은 통과, 병목은 agent 계층. agent 소유 halt는 blind/unobservable 클래스를 확정하지 못하므로 확정 권한은
결정론 Oracle에 둔다. VulnPy 전용이므로 일반화 아님; 후속은 config-free generic 파이프라인(EXP-0005).
