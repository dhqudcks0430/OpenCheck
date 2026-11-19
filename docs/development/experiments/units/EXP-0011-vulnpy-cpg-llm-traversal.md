---
id: EXP-0011
title: VulnPy CPG-grounded LLM traversal E2E — LLM maps attack surface from neutral graph projection (mech 1) then drives live CPG queries for parallel source→sink (mech 2), no fixed sink-idiom policy
status: TERMINAL
date: 2026-11-15
target: vulnpy
run_ids: [vulnpy-cpg-llm-traversal-e2e-20261115-r1]
impl_revision: 1026edb36e8de37f272cb605bc89736f9d121c8c
baseline: EXP-0008           # same target/CPG; EXP-0008 = engine reachableByFlows + fixed sink-idiom policy
changed_vars: [llm_cpg_traversal_discovery, dual_mechanism_projection_plus_livequery, no_fixed_sink_policy]
unchanged: [VulnPy CPG from EXP-0008 (pysrc2cpg, full live 95py), Joern + JDK21, luna gpt-5.6-luna@medium via codex exec]
model_roles: {attack_surface_map: gpt-5.6-luna@medium, source_sink_confirm: gpt-5.6-luna@medium}
raw_path: results/vulnpy/vulnpy-cpg-llm-traversal-e2e-20261115-r1/
spec: null
generalization: exploratory
verdict: INCONCLUSIVE
supersedes: null
lessons: ["PITFALLS#측정-2", "PITFALLS#측정-3"]
---

## 가설

CPG를 유지하되 발굴을 고정 sink-idiom 정책(EXP-0008)이 아니라 LLM 순회로 하면, EXP-0008이 좁은 정책 때문에
놓친 클래스(ssrf/hash/rand/redos/xpath/code-injection 등)를 복원해 recall이 크게 오른다. 구성: ①Joern 중립
투영(메서드·params·call 코드, sink 정책 없음)을 luna가 순회해 공격 표면 매핑 → ②표면별로 luna가 `./q.sh`로
라이브 CPG 쿼리를 날려 source→sink를 병렬 심층 검증(CONFIRMED/REFUTED/UNCERTAIN). 정밀도는 ②가 답지의 안전
미끼(counterexamples: do_compile, 안전 redos 패턴, fixed-dest ssrf 등)를 REFUTE해 유지한다.

## Held-out 처리

VulnPy는 dev set. 답지(`results/ground-truth/vulnpy-source-path-v3/manifest.json`)와의 대조는 recall/precision
측정이며 일반화 주장 아님(exploratory). held-out 타깃 아님.

## 결과

채점: 정식 채점기 `evaluation/Answer_Key_Scoring/scorer.py`(seed disposition 기준; POS 35 / NEG 26 / NE 3).
- Phase 1 발굴: 98 라우트(trigger 범위 64), **POS seed 35/35 커버**(발굴 커버리지 1.00), NEG 24 커버.
- Phase 2(64 trigger 라우트): CONFIRMED 35 / REFUTED 9 / UNCERTAIN 8 / **TIMEOUT 10 / NO_JSON 2**(무응답 12/64=19%).
- 답지 대비: TP 29, FP 5, TN 11, FN(ref/unc/miss) 0/2/4. **recall 0.829 [0.673, 0.919]**, **precision 0.853
  [0.699, 0.936]**. NEG 24 중 **8이 무응답(MISSING)** — 기각 11, 확정 5. FP 클러스터 3.
- vs EXP-0008(sink-idiom 14 발굴, 12 확정): TP 12 → 29.
- 토큰·시간 NOT_MEASURED.

## 결론

INCONCLUSIVE. 가설의 recall 부분(LLM 순회 발굴이 고정 sink 정책이 놓친 클래스 복원)은 지지된다 — 발굴 커버리지
35/35, TP 12→29. 그러나 "②가 안전 미끼를 REFUTE해 정밀도 유지" 부분은 확립되지 않았다: NEG 24 중 8은 판정이 아니라
TIMEOUT/NO_JSON이었고, 무응답을 기각으로 셌던 이전 해석이 precision을 부풀렸다(PITFALLS#측정-2). 라이브 순회 비용·지연이
19% 무응답의 원인이다. 후속 witness 파이프라인(결정론 by-name witness)은 has_path가 판별력이 없음을 보였다(precision 0.591
= 기저율). VulnPy=dev set, exploratory. 이전 `score_headtohead.py` 기반 수치는 폐기(PITFALLS#측정-1).

리빙 문서 영향: 없음(현재 결론 문장만 checkpoint-log/본 유닛에 기록).
