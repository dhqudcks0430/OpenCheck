---
id: EXP-0014
title: Evidence-Graded Verification dev gate on benchmarkpython — armB vs nograph_k3 vs egv (+egv_nochecks) on one shared discovery
status: TERMINAL
date: 2026-11-15
target: benchmarkpython
run_ids: [benchmarkpython-egv-dev-20261115-r1]
impl_revision: 79a254fc2b5b
baseline: null
changed_vars: [role_aware_witness, deterministic_checkers_redos_only_authority, k3_self_consistency, shared_discovery_four_arms]
unchanged: [OWASP BenchmarkPython f1291485 stratified sample (140 cases, seed egv-dev-20261115) + helpers/, file-level scorer bench_dev, luna gpt-5.6-luna@medium via codex exec in bwrap clean room, Joern 4.0.677 pysrc2cpg via JoernExecutor]
model_roles: {discovery: gpt-5.6-luna@medium, armb_verify: gpt-5.6-luna@medium, nograph_k3_verify: gpt-5.6-luna@medium, egv_verify: gpt-5.6-luna@medium}
raw_path: results/benchmarkpython/benchmarkpython-egv-dev-20261115-r1/
spec: docs/design/infra/egv-harness.md
generalization: exploratory
verdict: FAIL
supersedes: null
lessons: ["PITFALLS#측정-3"]
---

## 가설

같은 공유 발굴 위에서 egv(그래프 witness + 결정론 검사기 관찰, ReDoS만 확정 권한, k=3)가 armB(무그래프 k=1)보다 precision을
≥ +0.10 올리고 recall 손실은 ≤ 0.05다(명세 §10 개발 게이트, 데이터셋별 판정). 기여 분해: nograph_k3 − armB(k·컨텍스트),
egv_nochecks − nograph_k3(그래프·검사기 정보), egv − egv_nochecks(판정 규칙).

## Held-out 처리

dev 데이터(target-partition: `dev`). 튜닝 반복 1/3회차. 일반화 주장 없음.

## 결과

채점: `bench_dev` 파일 단위(140 케이스: 참 63 / 안전 77). 공유 발굴 7 묶음, 65 주장(버림 bad_source 15). witness: ROLE_FLOW 33 /
NO_FLOW 16 / SOURCE_UNRESOLVED 13(PARAM 소스) / SINK_UNRESOLVED 3. 검사기 판정 0(ReDoS 범주 없음).
| arm | TP | FP | FN | TN | precision [95% CI] | recall [95% CI] |
| --- | --- | --- | --- | --- | --- | --- |
| armB (k=1) | 39 | 9 | 24 | 68 | 0.812 [0.681, 0.898] | 0.619 [0.496, 0.729] |
| nograph_k3 | 38 | 7 | 25 | 70 | 0.844 [0.712, 0.923] | 0.603 [0.480, 0.715] |
| egv | 37 | 8 | 26 | 69 | 0.822 [0.687, 0.907] | 0.587 [0.464, 0.700] |
| egv_nochecks | 37 | 8 | 26 | 69 | 0.822 | 0.587 |
- paired bootstrap(테스트 파일 단위, 2000): Δprecision egv−armB **+0.010 [−0.073, 0.091]**, Δrecall −0.032 [−0.113, 0.046];
  nograph_k3−armB +0.032 / −0.016; egv_nochecks−nograph_k3(= witness만) −0.022 / −0.016.
- 발굴이 병목: 참 63 중 19는 해당 CWE 주장 자체가 없음(recall 상한 0.70); 안전 77 중 20에 주장.
- 토큰: 발굴 142,843 · armB 394,325 · nograph_k3 1,133,438 · egv 1,187,201. 시간: 발굴 396 s, witness 17.6 s, 검증 126/353/373 s.
- raw: `results/benchmarkpython/benchmarkpython-egv-dev-20261115-r1/`.

## 결론

FAIL — 명세 §10 중단 기준(Δprecision < +0.10) 충족. sanitizer·안전 lookalike가 풍부한 세트에서 그래프 witness는 precision을 올리지
못했다(witness만의 기여 −0.022). 따라서 egv는 held-out에 올리지 않는다(명세 §10). 튜닝 반복 0/3 사용. VulnPy의 이득(EXP-0013)은
클래스 전용 결정론 관찰에서 왔고 데이터 흐름 witness 일반의 효과가 아니다.
