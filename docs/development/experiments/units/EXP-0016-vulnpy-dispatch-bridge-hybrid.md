---
id: EXP-0016
title: VulnPy dispatch-bridged hybrid — graph⊕LLM (reflective-dispatch edge resolution) vs LLM-alone (matched D0p) vs graph-alone on the dispatch-gated cross-file subset
status: TERMINAL
date: 2026-11-16
target: vulnpy
run_ids: [vulnpy-dispatch-bridge-hybrid-20261116-r1]
impl_revision: b7bf5a1b2074
baseline: EXP-0013
changed_vars: [llm_dispatch_edge_resolution, graph_bridged_reachability, hybrid_vs_matched_llm_and_graph]
unchanged: [VulnPy b81885e full live source, Joern 4.0.677 via JoernExecutor, luna gpt-5.6-luna@medium via codex exec in bwrap, D0p discovery batches (≤3 files / ≤12,000 B) for every discovery arm, VulnPy v3 answer key + Stage-II IAST scoring]
model_roles: {discovery: gpt-5.6-luna@medium, dispatch_resolution: gpt-5.6-luna@medium, judge: gpt-5.6-luna@medium}
raw_path: results/vulnpy/vulnpy-dispatch-bridge-hybrid-20261116-r1/
spec: docs/design/infra/egv-harness.md
generalization: exploratory
verdict: INCONCLUSIVE
supersedes: null
lessons: ["PITFALLS#측정-6"]
---

## 가설

Hybrid(graph `reachableByFlows` + LLM이 반사-디스패치 엣지 해소 + 재-reachability)가, **반사 디스패치로 끊긴 cross-file source→sink
체인**에서 graph-alone(구조적 0)과 LLM-alone(동일 D0p 묶음) **둘 다**를 이긴다. 역할분할-5: 그래프=recall·coverage 지표, FP=Stage-II 동적.
VulnPy 디스패치-게이트 subset이 작아(위험 싱크 do_* ≈8–12) 값 게이트는 INCONCLUSIVE일 수 있고, 그 자체가 cross-file 코퍼스 승격 신호다.
컴포넌트 선행근거는 이번 세션 **진단 PoC**(실험 아님): `results/diagnostics/vulnpy-reflection-hybrid-poc-20261116-r1/`.

## 설계

**Subset**: graph-alone에서 end-to-end 0이 되는 request→do_* 체인 중 위험 싱크 보유분. |subset| raw 보고, 작으면 검정력 부족 명시.
**암(한 런·동일 CPG·동일 D0p)**: G=graph-alone(브리지 없음, subset 0 예상) · L=LLM-alone 무그래프 D0p(측정-5 대조군) ·
H=hybrid(미해소 동적 콜 감지→그래프가 후보 bound→LLM 해소[inferred=candidate만]→재-reachability→좁힌 슬라이스서 판정).
세 암 생존자 **→ Stage-II IAST**; NEG 반례(오염 도달하나 안전)를 Stage-II까지 전달(측정-4).
**지표**: Stage-II 확증된 recall 암별(주지표) · 디스패치 해소율 · neg_flagged(측정-3, MISSING≠기각 측정-2). 역할분할-5: 그래프 암은
recall만, FP는 Stage-II. **사전등록 게이트** — M(메커니즘): dispatch-gated가 동적 실재 + H가 ⌈0.7⌉↑ 복원 + Stage-II 확증.
V(가치): **H−L ≥ +0.20**, CI 0 배제. INCONCLUSIVE 사전수용: CI 0 포함/L이 H와 동률 → VulnPy 검정력 부족 → cross-file 코퍼스 승격.
측정-5: L은 H와 동일 D0p. Seam vs LLMxCPG/IRIS/JITVul: novelty = "그래프가 끊김만 넘겨 LLM 해소→재-reachability→Stage-II가 엣지 확증".
스펙: EGV 상세명세 `## Amendment — graph-bridged discovery`로 포크 없이 확장.

## 결과

subset 39 POS / 18 NEG. 발굴 sink-recall: **G 0.641(25/39) · L 0.846(33/39) · H 0.923(36/39)**. Stage-II IAST: flow-class 23 route
구동 → **17 CONFIRMED**(request→sink 동적 실재). recall_confirmed(17 중): **G 0.824(14) · L 0.941(16) · H 1.000(17)**. 놓침: G는
{sqlite3_executemany, sqlite3_executescript, urlopen_str}, L은 {urlopen_str}, H는 없음. neg_flagged 16/18 세 암 동일(정적 FP, 암-무관,
대부분 ReDoS). 정적 e2e metric(source.file≠sink.file) = **0, 세 암 전부** — 발굴 claim이 source를 로컬 함수로 귀속해 cross-file 체인을
표현 못 함(메서드 아닌 metric 한계). 런 2070s. raw: `results/vulnpy/vulnpy-dispatch-bridge-hybrid-20261116-r1/arm_recall.json`.
하네스는 working-tree(`evaluation/EXP0016_Dispatch_Bridge/`, `evaluation/Evidence_Graded_Verification/bridge*.{py,sc}`), 미커밋.

- **V-게이트 미충족**: H−L = +0.059(17/17 vs 16/17, 단 urlopen_str 1건), n=17 → CI 0 포함. 하이브리드가 LLM-단독을 유의하게 못 이김.
- **M-게이트(메커니즘) 지지**: dispatch-gated do_*는 동적으로 실재(17 확증)하고, graph-scope-단독(G)이 **가장 약함**(0.824), 하이브리드가
  전부 복원(1.0). bridge는 G의 갭(2 sqli + urlopen_str)을 메움.

## 결론

**INCONCLUSIVE(사전수용).** bridge는 graph-scope-단독을 이기지만(+3), **LLM-읽기(L)는 거의 동률**(+1, 유의하지 않음). 원인은 사전등록대로:
VulnPy do_*가 self-contained(param→sink)라 L이 소스만 읽어도 찾고, Stage-II는 route 구동으로 "싱크 찾음"을 확증할 뿐 bridge의 고유
능력(cross-file request→sink 체인 성립)을 **분리 보상하지 못함**(측정-6). 즉 이 코퍼스로는 (c)를 판정 불가. H의 recall 우위도 claim
115(vs L 70)로 발굴 패스가 많은 탓이 섞임. 다음: **source와 sink가 실제로 파일을 넘는 cross-file whole-app 코퍼스(독립 라벨)로 승격** —
거기서만 "탐색하는 LLM vs 그래프"가 분리된다. dev·exploratory·일반화 아님·튜닝 0회.
