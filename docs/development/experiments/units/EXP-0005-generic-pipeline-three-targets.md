---
id: EXP-0005
title: Config-free generic pipeline on three targets (vulnpy, pygoat, dvna) with zero code change
status: TERMINAL
date: 2026-11-11
target: [vulnpy, pygoat, dvna]
run_ids: [agent-driven-harness-20261111-r1]
impl_revision: fa3a686fd68a51b5c43b2ba2e612b82d1e6403c4
baseline: EXP-0004
changed_vars: [remove_target_hardcoding, config_free_target_input]
unchanged: [docker --network=none single container, pysrc2cpg/jssrc2cpg Joern CPG, first 8 deduplicated candidates per target]
model_roles: {recon: gpt-5.6-luna@unpinned, analysis: gpt-5.6-luna@unpinned, critique: gpt-5.6-luna@unpinned, judge: gpt-5.6-luna@unpinned}
raw_path: results/multi-target/agent-driven-harness-20261111-r1/
spec: null
generalization: exploratory
verdict: INCONCLUSIVE
supersedes: EXP-0004
lessons: []
---

## 가설

입력을 타깃당 `{name, repo, image}`로 줄이고 6개 하드코딩을 에이전트·그래프 유도로 대체해도 이종 타깃 3개에서
코드 변경 없이 E2E가 돌고 동적 확정까지 도달한다. 실행 전 PLANNED 등록은 없었다(사후 백필).

## 결과

- 구조 일반화: recon·plan·언어별 CPG·generic source→sink 발견(39/72/16 후보)·Analysis·Critique 모두 실행.
- 동적 CONFIRMED 0. vulnpy: 선택 후보가 executor에 도달하지 않음 → 동적 지표 NOT_MEASURED.
- pygoat: Django 부팅, 1건 Stage II 도달 후 CSRF 403으로 차단 → Judge INCONCLUSIVE.
- dvna: mysql 필요 멀티컨테이너라 부팅 실패 → static-only 폴백, 동적 지표 NOT_MEASURED.
- model effort는 codex 호출에 고정되지 않아 `@unpinned`로 기록(실제 effort NOT_MEASURED).

## 결론

구조 일반화는 실증됐지만 가설의 동적 확정 부분은 측정되지 않았으므로 INCONCLUSIVE. 세 타깃 모두 튜닝에
쓰였으므로 일반화 아님. 다음 후보: 후보 랭킹(라우트 핸들러 우선) + Critique 보정, executor CSRF/로그인, 멀티컨테이너.
