---
id: EXP-0007
title: Held-out PyGoat — CPG substrate vs legacy ast analyzer candidate equivalence (held-out substrate characterization; ast left frozen)
status: TERMINAL
date: 2026-11-14
target: pygoat
run_ids: [heldout-cpg-vs-ast-20261114-r1]
impl_revision: 29b88f6da8bdee0715e7d63dadf5cf7eb4b792ff
baseline: null               # legacy ast python_analyzer (analysis_graph v2 + taint_graph) under the same policy; not a registered unit
changed_vars: [cpg_vs_ast_candidate_equivalence]
unchanged: [pygoat 2aa4cc1 labs/ copy (/var/tmp/oc-pygoat-clean as EXP-0006), Joern 4.0.677 + JDK21, EXP-0006 experiment-local design-4 policy (byte copy), provisional CpgLimitsV1, AnalysisGraphLimitsV1 defaults, ast analyzer code unchanged]
model_roles: {cpg: joern-4.0.677@deterministic, ast: analysis_graph-v2@deterministic}   # no LLM calls
raw_path: results/pygoat/heldout-cpg-vs-ast-20261114-r1/
spec: docs/design/infra/cpg-substrate.md
generalization: held-out
verdict: INCONCLUSIVE
supersedes: null
lessons: [ast deletion gate INCONCLUSIVE — 측정 대상 analysis_graph/taint_graph(약한 그래프 substrate)는 held-out PyGoat에서 후보 0(try/with/for 본문 미분석)이라 vacuous pass, CPG 8. 유능한 production ast(source_review v4/v5/v7)는 미측정. owner 결정(2026-11-14): ast를 삭제하지 않고 frozen 유지, CPG를 go-forward substrate로 사용. source_review의 CPG 이관은 추후 별도 held-out 검증(EXP-0008 후보)]
---

## 가설

held-out PyGoat에서 동일 ④ 정책(EXP-0006 실험-로컬 recipe, 양쪽 같은 `resolve()` 결과)·동일 키 `(CWE, sink path, sink line)`으로
CPG 후보 집합 ⊇ 레거시 ast 분석기 후보 집합이다(ast∖cpg = ∅), 또는 ast∖cpg 모든 항목이 CPG 회귀가 아님을 사유로 입증한다.
양쪽 2회 실행 바이트 동일, LLM 호출 0, 1회 측정(방법론은 `21dfe9a` 고정, PyGoat 결과 보고 수정 금지).

사전등록 방법론·판정 기준:
- ast 후보 = `cpg_ast_baseline` 어댑터의 `STATIC_MAY_FLOW` witness(sink=주석된 호출 인자 줄). `UNRESOLVED`(분석기 자체 `INCOMPLETE`)는 후보 아님, 별도 보고.
  소스 규칙의 callable 단위 과적용 witness(소스 호출부 코드가 regex 불일치)는 `excluded_over_application`으로 제외·보고.
- 정렬 불가(미해결 callee, 분석 범위 밖 호출, 비호출 소스식, starred 형상, 규칙 한도)와 taint_graph(고정 fixture rule pack, CWE 없음)는 전부 기록.
- ast∖cpg 항목별 분류: 자동 `SAME_CALL_SPAN`(같은 CWE·파일, CPG sink 줄이 ast sink 호출 줄 범위 내 = 키 입도 차이) →
  수동 사유 `AST_FALSE_POSITIVE` / `NO_STATIC_ENGINE`(동적 디스패치 등) / `CPG_INTENTIONAL_EXCLUSION`(채택 필터·절단 등 명세된 제외) /
  `CPG_REGRESSION`. **PASS** = ast∖cpg=∅ 또는 `CPG_REGRESSION` 0건. **FAIL** = `CPG_REGRESSION` ≥1(→ ast 삭제 불가).
  **INCONCLUSIVE** = 결정론 실패, CPG 모듈 미채택, 또는 ast 측 절단이 per-file 재실행 후에도 남아 ast 과소계수를 배제 못 함.

## 결과

- impl `29b88f6`·registration `78ff3d8`, `verify_execution_tree` 통과, LLM 호출 0. Analysis admission·pre/post-Critique·candidate/discard/unresolved
  (LLM 단계): NOT_MEASURED(해당 단계 없음). PyGoat 출처 확인: src HEAD `2aa4cc1` 일치, 30 `.py` 바이트 동일.
- got_cpg **8** 키(10 flow, `.` python OK→CPG 30/30, 절단 0) · got_ast **0**(`STATIC_MAY_FLOW` 0, UNRESOLVED-only 0, 과적용 제외 0, ast 절단·오류 0).
- **ast∖cpg = 0 → CPG ⊇ ast**, cpg∖ast 8(CPG 이득), 교집합 0. 결정론: CPG projection 2/2·ast JSON 2/2 바이트 동일.
- ast 공집합 사유(기록): 분석기는 함수 본문의 `Assign/Expr/Return/If/Pass`만 분석 — `try`/`with`/`for` 본문·클래스·모듈 `if` 미분석.
  정책 일치 sink 31곳 = `try:` 내부 9(PyGoat 실 sink 전부, CPG 8키와 일치)·`if __name__` 아래 `app.run` 20·지역 receiver `cursor.execute` 2(callee 미해결).
  taint_graph 0 witness(고정 fixture rule pack, CWE 없음). 시도 0은 대상 읽기 전 gate 로드 실패(재고정), 상세 `RESULTS.md`.

## 결론

사전등록 기준 **PASS**(ast∖cpg=∅, INCONCLUSIVE 조건 없음): held-out PyGoat에서 ④ 정책하 ast 삭제로 잃는 후보는 0이다. 단 ast 측 후보가 0이라
**판별력 없는(vacuous) 통과**이며 "CPG가 유능한 ast 엔진과 동등"을 보이지 않는다. 일반화 범위: held-out 1타깃·④ 실험-로컬 정책 한정.
다음 후보: WI-06 ast 삭제 진행 가능(후보 손실 근거 없음); 판별력 있는 비교가 필요하면 try/with 지원 ast 엔진 또는 다른 held-out 타깃.
