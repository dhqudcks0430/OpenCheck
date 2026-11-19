---
id: EXP-0017
title: Q2 graph-coverage kill test — does Joern connect attacker entry points to the CVE function across files on real code (RepoPairBench dev, no LLM)
status: TERMINAL
date: 2026-11-16
target: repopairbench-dev
run_ids: [rpb-dev-graph-coverage-20261116-r1]
impl_revision: 1246c8a3
baseline: EXP-0016
changed_vars: [real_cve_corpus, graph_crossfile_coverage, generic_entry_source_rules]
unchanged: [Joern 4.0.677 pysrc2cpg via JoernExecutor (network-isolated), no LLM calls, RepoPairBench DREA @f858c49a labels, dev partition only]
model_roles: {graph: joern-4.0.677@static}
raw_path: results/repopairbench/rpb-dev-graph-coverage-20261116-r1/
spec: docs/design/infra/egv-harness.md
generalization: exploratory
verdict: FAIL
supersedes: null
lessons: ["PITFALLS#측정-7", "PITFALLS#측정-8"]
---

## 가설

Q2(그래프가 좁힌 cross-file 컨텍스트가 LLM 탐색을 돕는가)의 필요조건은 "실제 CVE 코드에서 그래프가 공격자 입력 지점부터 취약 함수까지 파일을 넘는
흐름을 이어 준다"이다. EXP-0013–0016은 LLM이 코드를 읽으면 그래프 이득이 작다는 쪽이었고, dev 19쌍 점검에서 흐름형은 9쌍뿐이며 대부분 싱크가 라벨
함수 안에 있었다. 필요조건이 성립하지 않으면(XFLOW ≤ ⌊0.25n⌋) Q2 투자를 멈춘다.

## 설계

계약: 상세명세 `## Amendment — 2026-11-16: Q2 graph-coverage kill test on real CVE code`. 이전 설계(자가저작 합성 블라인드 파일럿)는 실행 전 폐기 —
인공 예산(dev-a 전체 2,889토큰, 5% = 144토큰 ≈ grep 1회), 그래프 최선 조건(정적 콜 강제), 제품과 다른 암 때문에 결정 질문을 검증하지 못했다.
- **대상**: dev 중 고정 흐름형 CWE 목록의 쌍(현재 9쌍/8 프로젝트) `-v` 스냅샷, 커밋만 받아 `/var/tmp/oc-rpb-dev/`.
- **측정**: source 규칙 W1/W2/C1 → 라벨 함수 파라미터 + 수정 줄 호출 인자로 `reachableByFlows`; XFLOW/LOCAL(self)/CG_ONLY/NONE/ERROR 분류,
  source 계열별·쌍별 보고. LLM 없음.

## 사전등록 게이트

**KILL(→FAIL)** ⇔ XFLOW ≤ ⌊0.25n⌋ → Q2 투자 중단, LLM-first. **GO(→PASS)** ⇔ XFLOW ≥ ⌈0.65n⌉ → 실데이터 탐색 실험에 투자(필요조건일 뿐, 가치 증명
아님). 그 외 또는 ERROR > n/3 → INCONCLUSIVE. 규칙 변경·재실행 튜닝 0회.

## Held-out 처리

dev만. RepoPairBench held-out 24 프로젝트는 jsonl에서 저장소 필드로만 거르고 내용은 출력·저장하지 않는다. djangoat·dvpwa·DVGA 비접근.

## 결과

9쌍 전부 측정(ERROR 0, CPG 빌드 11–53 s, 질의 9–16 s). 실행 하니스는 `1246c8a3`의 파일과 sha256 일치(실행 전 고정, 커밋은 실행 직후;
1차 시도는 쌍 처리 전 `PYTHONPATH` 오류로 중단). raw: `results/repopairbench/rpb-dev-graph-coverage-20261116-r1/coverage.json`.
- **XFLOW 2**: scout(CWE-116, 다른 파일 Flask 라우트 W2 → 라벨 함수, 흐름 4) · ParlAI config(CWE-502, CLI 인자 C1이 2–3 파일 거쳐 도달, 흐름 24).
- **LOCAL 2**: lms(CWE-79, 라벨 함수 자체가 `@whitelist` 진입점) · lightning(CWE-94, 함수 안에서 환경변수 읽음) — source가 라벨 함수 안(자족형).
- **CG_ONLY 4**: horilla(601)·octoprint(79)는 source가 라벨 함수 안(호출 그래프 깊이 0)인데 데이터흐름 미연결, kohya(22, 깊이 1)·pymatgen(77, 깊이 5)은
  호출 경로는 있으나 데이터흐름 단절. **NONE 1**: ParlAI blueprint(502).
- 게이트: n=9, XFLOW 2 ≤ ⌊0.25·9⌋=2 → **KILL**. 경계값이다(1건 더면 INCONCLUSIVE).

## 결론

**FAIL(KILL, 사전등록).** 실제 CVE 흐름형 9쌍에서 Joern이 공격자 입력→취약 함수의 파일을 넘는 흐름을 이은 것은 2쌍뿐이다. 나머지는 source가
취약 함수 안에 있는 자족형(4: lms·lightning·horilla·octoprint)이거나, 호출 경로는 있어도 데이터흐름이 끊겼다(2: kohya·pymatgen) — 즉 그래프가 줄
cross-file 컨텍스트가 필요 없거나 제공되지 않는다. Q2 투자(실데이터 LLM 탐색 실험) 중단, LLM-first. 한정: DREA는 수정이 한 함수에 있는 CVE를
고른 데이터셋이라 자족형 쪽으로 치우칠 수 있고, n=9·경계값·일반 source 규칙(GUI 미포함)의 한계가 있다. dev·exploratory, 튜닝 0회.
