---
id: EXP-0013
title: Evidence-Graded Verification dev gate on vulnpy — armB vs nograph_k3 vs egv (+egv_nochecks) on one shared discovery
status: TERMINAL
date: 2026-11-15
target: vulnpy
run_ids: [vulnpy-egv-dev-20261115-r1]
impl_revision: 79a254fc2b5b
baseline: EXP-0012
changed_vars: [role_aware_witness, deterministic_checkers_redos_only_authority, k3_self_consistency, shared_discovery_four_arms]
unchanged: [VulnPy trigger scope (15 files), canonical answer-key scorer (recall_all_pos = discovery-inclusive), luna gpt-5.6-luna@medium via codex exec in bwrap clean room, Joern 4.0.677 pysrc2cpg via JoernExecutor]
model_roles: {discovery: gpt-5.6-luna@medium, armb_verify: gpt-5.6-luna@medium, nograph_k3_verify: gpt-5.6-luna@medium, egv_verify: gpt-5.6-luna@medium}
raw_path: results/vulnpy/vulnpy-egv-dev-20261115-r1/
spec: docs/design/infra/egv-harness.md
generalization: exploratory
verdict: PASS
supersedes: null
lessons: ["PITFALLS#측정-3"]
---

## 가설

같은 공유 발굴 위에서 egv(그래프 witness + 결정론 검사기 관찰, ReDoS만 확정 권한, k=3)가 armB(무그래프 k=1)보다 precision을
≥ +0.10 올리고 recall 손실은 ≤ 0.05다(명세 §10 개발 게이트, 데이터셋별 판정). 기여 분해: nograph_k3 − armB(k·컨텍스트),
egv_nochecks − nograph_k3(그래프·검사기 정보), egv − egv_nochecks(판정 규칙).

## Held-out 처리

dev 데이터(target-partition: `dev`). 튜닝 반복 1/3회차. 일반화 주장 없음. 첫 시도(3f3c5e3f)는 discovery 후 CPG 단계에서 상대 경로
버그로 중단됐다. discovery 코드는 수정과 무관하므로 그 discovery(`claims.json`, 62 주장, 13,846 토큰)를 재사용한다.

## 결과

채점: 정식 채점기(`evaluation/Answer_Key_Scoring`, 발굴 포함 recall). 공유 발굴 62 주장(1 묶음). witness: ROLE_FLOW 55 / NO_FLOW 7.
| arm | TP | FP | recall | precision [95% CI] |
| --- | --- | --- | --- | --- |
| armB (k=1) | 28 | 15 | 0.800 | 0.651 [0.502, 0.776] |
| nograph_k3 | 28 | 15 | 0.800 | 0.651 |
| egv | 28 | 2 | 0.800 | 0.933 [0.787, 0.982] |
| egv_nochecks | 28 | 2 | 0.800 | 0.933 |
- paired bootstrap(seed 단위, 2000): Δprecision egv−armB **+0.282 [0.149, 0.421]**, Δrecall 0.0 [−0.081, 0.081].
- 분해: k·컨텍스트(nograph_k3−armB) 0.0; 그래프+검사기 관찰(egv_nochecks−nograph_k3) +0.282; 판정 규칙(egv−egv_nochecks) 0.0
  (CHECKED 2건 = fullmatch 2, LLM도 확정).
- **제거된 FP 13건 전부 ReDoS 1 클러스터**(`NESTED_QUANTIFIER_FORCED_REJECTION`) — 검사기 관찰(“접두 수락 API에서 공격 문자열이
  공격 위치에서 수락됨”)이 결정적. 남은 FP: ReDoS 1, py2 `execfile` 1.
- 토큰: 발굴 13,846 · armB 404,386 · nograph_k3 1,066,494 · egv 1,068,406. 시간: witness 14.6 s, 검사 13.0 s, 검증 100/304/343 s.
- raw: `results/vulnpy/vulnpy-egv-dev-20261115-r1/`(첫 시도는 CPG 상대경로 버그로 중단, 발굴 재사용).

## 결론

PASS(VulnPy 게이트 수치 충족: Δprecision ≥ +0.10, recall 손실 0). 단 효과는 **한 클러스터(ReDoS)** 에서 나왔고, 원인은 데이터 흐름
witness가 아니라 클래스 전용 결정론 관찰(정규식 probe)이다 — witness와 관찰은 같은 프롬프트라 분리 불가(명세 §5-3 한계). VulnPy=dev.
