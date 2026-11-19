---
id: EXP-0012
title: VulnPy LLM-only (no graph) E2E — control arm vs EXP-0011; LLM reads source to map attack surface then verify source→sink, identical pipeline shape minus the CPG
status: TERMINAL
date: 2026-11-15
target: vulnpy
run_ids: [vulnpy-llm-only-nograph-e2e-20261115-r1]
impl_revision: 1026edb36e8de37f272cb605bc89736f9d121c8c
baseline: EXP-0011           # Arm A (CPG-LLM traversal); this is Arm B (no graph), identical except CPG removed
changed_vars: [no_cpg_source_read_only]
unchanged: [VulnPy trigger-module source scope (14 files), 2-phase pipeline shape, luna gpt-5.6-luna@medium, prompt wording (graph-traversal -> source-read only), VulnPy v3 answer key scoring]
model_roles: {attack_surface_map: gpt-5.6-luna@medium, source_sink_confirm: gpt-5.6-luna@medium}
raw_path: results/vulnpy/vulnpy-llm-only-nograph-e2e-20261115-r1/
spec: null
generalization: exploratory
verdict: INCONCLUSIVE
supersedes: null
lessons: ["PITFALLS#측정-1", "PITFALLS#측정-3"]
---

## 가설

대조 실험: 화이트박스(소스 가용)에서 CPG를 제거하고 LLM이 소스를 직접 읽어 ①공격표면 매핑 ②source→sink 검증을 해도,
그래프 기반 Arm A(EXP-0011)와 recall·precision이 동등하다면 이 규모에선 그래프가 중복임을 뜻한다. 반대로 Arm B의
FP가 높거나 cross-file/reachability를 놓치면 그래프가 화이트박스에서도 값을 한다. 독립변수는 CPG 사용 여부
하나뿐이며, 타깃·모델·파이프라인 모양·프롬프트 문구·채점 답지는 Arm A와 고정한다(프롬프트는 "그래프 순회(q.sh)"를
"소스 읽기"로만 치환). Phase 1은 각 arm의 자체 발굴을 비교(recall), Phase 2는 동일 64 trigger 라우트를 양쪽이
검증(순수 precision 비교).

## 결과

채점: 정식 채점기 `evaluation/Answer_Key_Scoring/scorer.py`(seed disposition 기준).
- Phase 1 발굴(소스 직접 읽기): 62 라우트, **POS seed 35/35 커버**, NEG 24 커버 — Arm A(98)와 같은 발굴 커버리지.
- Phase 2(Arm A와 동일한 64 trigger 라우트): CONFIRMED 46 / REFUTED 16 / UNCERTAIN 2, 무응답 0.
- 답지 대비: TP 32, FP 13, TN 11, FN(ref/unc/miss) 2/1/0. **recall 0.914 [0.776, 0.970]**, **precision 0.711
  [0.566, 0.823]**. FP 13 중 12가 ReDoS(같은 PATTERN 1개), 1이 py2 전용 `execfile` — FP 클러스터 2.
- SSRF 고정 목적지 반례 8/8 정확히 기각(답지 rationale과 같은 이유: host가 `TRUSTED_HOST`로 고정).
- vs Arm A(EXP-0011): recall +0.085, precision −0.142(단 Arm A는 NEG 8 무응답). 토큰·시간 NOT_MEASURED.

## 결론

INCONCLUSIVE. "그래프 없이도 동등하면 이 규모에선 그래프가 중복" 가설에 대해: 무그래프 arm이 recall은 높고(0.914),
precision 차이는 사실상 ReDoS 한 클러스터와 Arm A의 무응답으로 설명된다 — 그래프의 정밀도 기여는 이 데이터로 입증되지
않았다. 이전 해석("Arm B가 SSRF를 0.99로 조작 REFUTE")은 채점 버그였다: `score_headtohead.py`가
`counter.ssrf.fixed-destination.url`을 `url`로 쪼개 반례 8개를 참 seed로 셌다(PITFALLS#측정-1). 실제로 Arm B의 REFUTE는
정답이다. NEG가 패턴 2개뿐이라 FP 통제 비교의 통계적 힘은 약하다(PITFALLS#측정-3). VulnPy=dev set, exploratory.

리빙 문서 영향: 없음(현재 결론 문장만 checkpoint-log/본 유닛에 기록).
