---
id: EXP-0023
title: Re-measure VulnPy trigger/sqli.py after the prompt source became the Cloudflare-style MD knowledge base (harness + playbook)
status: TERMINAL
date: 2026-11-18             # registered retroactively; the run itself was 2026-11-17 23:24
target: vulnpy
run_ids: [sda-pipeline-v1-sqli-e2e-20261117-232435]
impl_revision: 39149a33
baseline: EXP-0022
changed_vars: [agent_centric_pipeline_v1, md_knowledge_base]
unchanged: [VulnPy src/vulnpy/trigger/sqli.py only, injection-sql threat model, max_rounds 0 (no REFINE), one run no re-tuning, same preregistration text]
model_roles: {analysis: gpt-5.6-luna@medium, critique: gpt-5.6-luna@medium}
raw_path: results/vulnpy/sda-pipeline-v1-sqli-e2e-20261117-232435/
spec: docs/design/09-scoring-experiments.md
generalization: exploratory
verdict: INCONCLUSIVE
supersedes: EXP-0022
lessons: []
---

## 가설

사후 등록이다. 프롬프트 원천을 MD 지식 기반(`agents/harness/*.md` + `playbooks/injection.md`, 커밋 6a3d80e9)으로 바꾼 뒤에도 EXP-0022와 같은
사전등록 조건에서 같은 결과(sink 3개 탐지·접지·유지)가 나오는지 다시 잰다.

## 결과

- 후보 3개: `stands`/GROUNDED 2, `inconclusive`/EVIDENCE_REFERENCE_INVALID 1. EXP-0022와 같은 모양.
- pre TP 2 / FP 0 / FN 1 (precision 1.0, recall 0.667), post 동일.
- 이 런은 아직 OBSERVED 등급을 썼다: `by_threshold.HIGH`가 TP 2 (EXP-0022는 HIGH 0). witness-free 계약(05·09) 뒤에는 HIGH가 비어야 한다.
- 호출: Analysis 1, Critique 2. 토큰: Analysis 13,189, Critique 23,178, 합계 36,367. 41.0초.

## 결론

지식 원천 교체가 결과를 바꾸지 않았다(같은 2/0/1). 놓친 1건은 여전히 REFINE 부재 때문이다. 일반화 아님. 다음: REFINE 왕복(①) 뒤
같은 조건으로 `max_rounds` 0 대 N을 사전등록해 비교한다.
