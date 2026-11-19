---
id: EXP-0022
title: First billable dev E2E — agent-centric pipeline v1 (no REFINE) with real gpt-5.6-luna on VulnPy trigger/sqli.py
status: TERMINAL
date: 2026-11-18             # registered retroactively; the run itself was 2026-11-17 21:35
target: vulnpy
run_ids: [sda-pipeline-v1-sqli-e2e-20261117-213512]
impl_revision: 9287f57d
baseline: null
changed_vars: [agent_centric_pipeline_v1]
unchanged: [VulnPy src/vulnpy/trigger/sqli.py only, injection-sql threat model, max_rounds 0 (no REFINE), one run no re-tuning]
model_roles: {analysis: gpt-5.6-luna@medium, critique: gpt-5.6-luna@medium}
raw_path: results/vulnpy/sda-pipeline-v1-sqli-e2e-20261117-213512/
spec: docs/design/09-scoring-experiments.md
generalization: exploratory
verdict: INCONCLUSIVE
supersedes: null
lessons: []
---

## 가설

사후 등록이다. 사전등록 문구는 실행 당시 `evaluation/scoring/static_domain/e2e_vulnpy_sqli.py` docstring에 고정되어 있었고 report.json의
`preregistration`에 그대로 남아 있다: v1 파이프라인(REFINE 없음)이 strict_room 클린룸의 gpt-5.6-luna로 sqli.py의 CWE-89 sink 3개
(execute / executemany / executescript)를 찾고, 인용을 접지하고, Critique가 세 후보를 유지한다.

## 결과

- 후보 3개: `stands`/GROUNDED 2, `inconclusive`/EVIDENCE_REFERENCE_INVALID 1 (REFINE이 없어 접지 실패가 그대로 종료).
- pre(Analysis 직후) TP 2 / FP 0 / FN 1, precision 1.0, recall 0.667. post(Critique 뒤) TP 2 / FP 0 / FN 1.
- 호출: Analysis 1, Critique 2. 토큰: Analysis 13,264, Critique 23,284, 합계 36,548. 45.9초.

## 결론

파이프라인이 실 과금 경로로 끝까지 돌고, 놓친 1건은 탐지 실패가 아니라 접지 실패 후 REFINE 부재로 종료된 것이다. 이것이 Critique·접지 뒤
REFINE 왕복(06·07, 구현 순서 ①)의 동기다. 파일 1개·라벨 3개라 일반화 아님. 다음: EXP-0023(MD 지식 기반 재측정).
