---
id: EXP-0010
title: PyGoat (Django, held-out) agent-judgment E2E — engine discovers (pysrc2cpg reachableByFlows) → luna screens → luna CONFIRMS (no IAST)
status: TERMINAL
date: 2026-11-15
target: pygoat
run_ids: [pygoat-slice-agentjudge-e2e-20261115-r1]
impl_revision: 1026edb36e8de37f272cb605bc89736f9d121c8c
baseline: null               # sealed r12 PyGoat Stage I raw (results/vulnpy/vulnpy-slice-judged-e2e-20261109-r12/dynamic/r13_pygoat.json) — not a registered unit
changed_vars: [agent_confirmation_no_iast, pygoat_django_target]
unchanged: [PyGoat oc-pygoat-clean source, Joern pysrc2cpg + JDK21, r12 python request-source/sink idiom policy, luna gpt-5.6-luna@medium via codex exec]
model_roles: {screen: gpt-5.6-luna@medium, confirm: gpt-5.6-luna@medium}
raw_path: results/pygoat/pygoat-slice-agentjudge-e2e-20261115-r1/
spec: null
generalization: exploratory
verdict: PASS
supersedes: null
lessons: []
---

## 가설

IAST 없는 agent-judgment 파이프라인(엔진 발굴 → luna 스크리닝 → luna 확정)이 Django 타깃 PyGoat에서도 작동해
발굴→스크리닝→에이전트 확정까지 E2E로 돈다. reasoning-only 확정이라 EXP-0005에서 PyGoat Stage II를 막았던
CSRF/로그인 부팅 장벽을 우회한다.

## Held-out 처리

PyGoat은 held-out 타깃(이미지 `pygoat-heldout`). 본 run은 사용자 명시 승인(2026-11-15)으로 실행하는
**exploratory 파이프라인 검증이며 recall 측정이 아니다** — v7/v8 held-out source-review recall 결과(별도 봉인)를
소비·갱신하지 않는다. 일반화 주장 근거로 쓰지 않는다.

## 결과

- CPG(pysrc2cpg): 30 files / 511 methods. Stage I: **7 발굴 → 7 RETAIN**(r12 PyGoat 7과 일치).
- Stage II agent-confirm: **7 CONFIRMED / 0 UNCERTAIN / 0 REFUTED**, 전부 클래스 정확한 exploit —
  cmdi(`example.com;id`), ImageMath.eval(sandbox-escape 가젯), eval(`__import__('os').system('id')`),
  PyYAML(`!!python/object/apply:os.system`), pickle base64 RCE, XXE(`file:///etc/passwd`), sqli(`' OR '1'='1' --`).
- ground truth 없음(reasoning-only). 토큰 NOT_MEASURED.

## 결론

PASS — agent-judgment 파이프라인이 Django(PyGoat)에서도 E2E로 작동. DVNA(3 CONFIRMED+2 UNCERTAIN)와 달리
7/7 CONFIRMED인데, PyGoat 후보는 전부 클래스 무조건 RCE/injection(pickle=항상 RCE, full PyYAML Loader=항상
python 태그 허용, eval=항상 실행)이라 고신뢰 확정이 방어 가능하다. 유일한 버전 뉘앙스는 ImageMath.eval
("Pillow 8.0.0") 주장 — 과확신 경계. 즉 에이전트가 조건부 클래스엔 유보(DVNA), 무조건 클래스엔 확정(PyGoat)하는
차등 판정을 보였고 이게 confirmation 권한을 에이전트로 옮긴 의도된 거동이다. held-out이나 exploratory 파이프라인
검증이므로 일반화 아님; recall 측정 아님. 런타임 근거 없는 확정의 over-confidence 위험은 구조적으로 잔존.

리빙 문서 영향: 두 리빙 명세의 현재 결론(agent-judgment confirmation center, oracle DORMANT, multi-lang
substrate) 재확인, 내용 변경 없음.
