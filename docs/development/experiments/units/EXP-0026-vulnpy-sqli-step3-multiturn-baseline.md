---
id: EXP-0026
title: Baseline before S1 — the step-③ code-constrained multi-turn loop with REFINE (max_rounds 2) on VulnPy trigger/sqli.py
status: TERMINAL
date: 2026-11-19
target: vulnpy
run_ids: [sda-pipeline-v1-refine-r2-sqli-e2e-20261119-s100]
impl_revision: c0543474      # code identical to 21a3d017 (later commits are docs only)
baseline: EXP-0023
changed_vars: [step3_multiturn_loop, refine_rounds_2]
unchanged: [VulnPy src/vulnpy/trigger/sqli.py only, injection-sql threat model, committed harness and playbook, the 3 hand labels, gpt-5.6-luna medium via strict_room, Analysis-call budget 50, one run no re-tuning]
model_roles: {analysis: gpt-5.6-luna@medium, critique: gpt-5.6-luna@medium, refine: gpt-5.6-luna@medium}
raw_path: results/vulnpy/sda-pipeline-v1-refine-r2-sqli-e2e-20261119-s100/
spec: docs/design/09-scoring-experiments.md
generalization: exploratory
verdict: INCONCLUSIVE
supersedes: EXP-0023
lessons: []
---

## 가설

사전등록(소유자 결정 Q36, S1-00). S1이 단계 ③ 경로를 지우기 전에 그 경로 — 호스트가 창·스텝·무진전 카운터·강제 역추적을 정하는
멀티턴 Analysis 루프 + Critique + REFINE(`--max-rounds 2`) — 를 같은 대상에서 한 번 재서 S1(에이전트 자율, 최소 호스트)과 비교할
기준을 만든다. 기대: EXP-0023의 놓친 1건(접지 실패 후 REFINE 부재)이 REFINE으로 회복되어 recall이 0.667보다 높아질 수 있다.
실행: `python3 evaluation/scoring/static_domain/e2e_vulnpy_sqli.py --max-rounds 2 --prereg-unit EXP-0026
--run-id sda-pipeline-v1-refine-r2-sqli-e2e-20261119-s100`. 지표: pre/post Critique recall·precision(라벨 3개), `run_status`,
phase별 호출·토큰, REFINE 라운드 요약, 벽시계. 중지 조건: 한 번 돌리고 채점한다. 실망스러운 숫자로 다시 돌리지 않는다.
완료되지 않은 런이면 verdict `NOT_MEASURED`.

## 결과

- `run_status` COMPLETED, 130.9초. 후보 2개 모두 `stands`/GROUNDED, Critique `stand`, 역추적 `REACHES`(execute 37행, executemany 48행).
- pre TP 2 / FP 0 / FN 1 (precision 1.0, recall 0.667), post 동일 — EXP-0023과 같은 숫자. REFINE 호출 0(라운드를 쓸 후보가 없었다).
- 놓친 1건(executescript, 57·59행)은 **탐지 누락**이다. EXP-0023처럼 접지 실패가 아니다: Analysis 9번째 턴이 57·59행 노드를 다른 노드와 함께
  `SETTLE reason=covered`("Relevant source-to-sink flows were already emitted")로 닫았다. 매 턴 요약만 보는 루프에서 이미 낸 흐름을
  혼동한 것으로 보인다(관찰 1회, 원인 단정 아님).
- 호출: Analysis 9(탐색·역추적·닫기 턴), Critique 2. 토큰: Analysis 124,238, Critique 25,958, 합계 150,196(EXP-0023 36,367의 약 4.1배).
  호출당 약 13–14k 토큰.
- 첫 실행 시도는 `PYTHONPATH` 미설정으로 모델 호출 0회에서 import 오류로 끝났다. README 방식(`PYTHONPATH=src:.`)으로 같은 조건을 그대로 실행했다(재조정 아님).

## 결론

단계 ③의 코드 제약 루프는 REFINE r2를 켜도 recall을 올리지 못했고 비용은 약 4배였다. 놓친 sink는 에이전트가 읽고도 요약 기반 상태에서
닫아 버린 경우다. dev 한 파일이므로 일반화 아님. 다음: S1(에이전트 자율, 세션 기억 누적) 뒤 같은 조건의 사전등록 dev 실험을 이 유닛에 잇는다.
