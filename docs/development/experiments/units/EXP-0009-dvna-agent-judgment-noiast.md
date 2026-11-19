---
id: EXP-0009
title: DVNA (JS) agent-judgment E2E — engine discovers (jssrc2cpg reachableByFlows) → luna screens → luna CONFIRMS (no IAST / no host-oracle)
status: TERMINAL
date: 2026-11-15
target: dvna
run_ids: [dvna-slice-agentjudge-e2e-20261115-r1]
impl_revision: 1026edb36e8de37f272cb605bc89736f9d121c8c
baseline: null               # sealed r12 DVNA Stage I raw (results/vulnpy/vulnpy-slice-judged-e2e-20261109-r12/dynamic/r13_dvna.json) — not a registered unit
changed_vars: [agent_confirmation_no_iast, javascript_jssrc2cpg]
unchanged: [DVNA oc-dvna-clean source, Joern jssrc2cpg + JDK21, r12 js source/sink idiom policy, luna gpt-5.6-luna@medium via codex exec]
model_roles: {screen: gpt-5.6-luna@medium, confirm: gpt-5.6-luna@medium}
raw_path: results/dvna/dvna-slice-agentjudge-e2e-20261115-r1/
spec: null
generalization: exploratory
verdict: PASS
supersedes: null
lessons: []
---

## 가설

IAST(결정론 host-oracle)를 제거하고 luna 에이전트가 확정 권한을 갖는 파이프라인(엔진 발굴 → luna 스크리닝
RETAIN/DISCARD → luna CONFIRM: exploit 구성 + CONFIRMED/REFUTED/UNCERTAIN)이, Python 전용 IAST shim이 없는
**JS 타깃 DVNA**에서도 언어 변경 없이 작동해 발굴→스크리닝→에이전트 확정까지 E2E로 돈다. 즉 확정 단계의 언어
중립성을 실증한다.

## 결과

- CPG(jssrc2cpg): 3 files / 94 methods. Stage I: **5 발굴 → 5 RETAIN / 0 DISCARD**(r12 DVNA 5와 일치).
- Stage II agent-confirm: **3 CONFIRMED / 2 UNCERTAIN / 0 REFUTED**.
  - CONFIRMED(구체 exploit): CWE-78 `child_process.exec`(`127.0.0.1;id`), CWE-89 raw Sequelize(`' OR '1'='1' --`),
    CWE-601 `res.redirect`(`?url=https://evil.example`).
  - UNCERTAIN: CWE-94 `mathjs.eval`(버전/scope 미확인), CWE-502 `unserialize`(node-serialize 버전 의존).
- 실행 없는 reasoning-only 확정이므로 ground truth(CONFIRMED_BY_INSTRUMENTATION) 없음. 토큰 NOT_MEASURED.

## 결론

PASS — agent-judgment 파이프라인이 언어 변경 없이 JS(DVNA)에서 발굴→스크리닝→에이전트 확정까지 E2E로 돌았다.
오라클 제거의 핵심 trade-off가 실증됨: 에이전트가 명백한 3건을 working exploit과 함께 CONFIRMED하고, 슬라이스에
안 보이는 의존성 버전에 exploit 가능성이 달린 2건을 정직하게 UNCERTAIN으로 유보했다(결정론 "taint=취약"이
과확정할 사례). 구조적 over-confidence 위험은 이번엔 발현 안 됐으나, verdict 뒤에 런타임 근거가 없다는 것이
IAST 제거의 정직한 비용이다. DVNA=dev/튜닝 타깃이라 일반화 아님(exploratory). 다음: held-out PyGoat 동일 적용
(사용자 승인 전제).

리빙 문서 영향: 두 리빙 명세의 현재 결론(agent-judgment이 confirmation center, oracle DORMANT; multi-lang Joern
substrate)은 본 run이 재확인하며 내용 변경 없음. 시계열 상세는 checkpoint-log.
