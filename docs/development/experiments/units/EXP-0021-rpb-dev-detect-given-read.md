---
id: EXP-0021
title: Detection given exposure — does unchanged D0p discovery flag the labelled CVE function when it reads that file, and less so after the fix (RepoPairBench dev 19 pairs)
status: TERMINAL
date: 2026-11-16
target: repopairbench-dev
run_ids: [rpb-dev-detect-given-read-20261116-r1]
impl_revision: 8eb84440
baseline: EXP-0018
changed_vars: [detection_given_exposure, fix_discrimination]
unchanged: [D0p discovery prompt and batching (discover.py, <=3 files / <=12,000 B), luna gpt-5.6-luna@medium, strict_room.strict_llm, DREA @f858c49a labels, dev partition only, same 19 pairs as EXP-0018]
model_roles: {discovery: gpt-5.6-luna@medium}
raw_path: results/repopairbench/rpb-dev-detect-given-read-20261116-r1/
spec: null  # was docs/superpowers/specs/platform/pull-context-pipeline/detailed-spec.md (removed 2026-11-17; backup branch feat/working-security-graph-phase0)
generalization: exploratory
verdict: INCONCLUSIVE
supersedes: null
lessons: ["PITFALLS#측정-12"]
---

## 가설

EXP-0020으로 메인 그대로와의 비교가 불가능해져 브랜치는 독자 성능으로 평가한다. 그런데 dev 19쌍에서 읽기 순서(L1) 효과는 검정력이 없다:
E1의 순서 이득은 약 4.6쌍이고 탐지율이 100%여도 5:0 정확 검정 p ≈ 0.06이다. 그래서 먼저 **필요조건**을 잰다 — LLM 발굴(D0p, L2와 같은 방식)이
CVE 함수가 든 파일을 **읽었을 때** 그 함수를 짚는가, 수정본에서는 덜 짚는가. 이것이 낮으면 병목은 읽기 순서가 아니라 탐지 자체다.

## 설계

- 쌍·버전(`v` = 수정 커밋의 부모, `f` = 수정 커밋)마다 라벨 파일 하나만 든 임시 저장소에 대해 `discover.discover`(D0p 그대로, no-hints 프롬프트)를
  strict room으로 **독립 3회** 호출. 호출 내 재시도 1회는 기존 계약 그대로.
- 적중 = claim 줄이 그 버전 파일에서 찾은 라벨 함수 범위(DREA `code_before`/`code_after` 첫 줄 일치) 안. 버전 탐지 = 3회 중 ≥2회 적중.
- 라벨 파일만 단독으로 보이므로 다른 파일과 섞인 묶음보다 **낙관적 상한**이다. 대상 코드는 실행하지 않는다. 토큰·실패 배치 기록.
- 실행 기록: 1차 시도(하니스 `18fc818b`)는 4번째 쌍에서 프롬프트 argv 길이 한도로 중단(3쌍 6버전 모두 비적중 관측) → strict room이 stdin으로
  프롬프트를 넘기도록 고친 하니스로 규칙 변경 없이 19쌍 전체 재실행.

## 사전등록 게이트

v = 취약본 탐지 쌍 수, f = 수정본에서도 탐지된 쌍 수. **DETECTABLE(→PASS)** ⇔ v ≥ 10/19 ∧ v − f ≥ 5 → 발굴은 실제 CVE를 읽으면 짚고 수정을
어느 정도 구분한다; 다음은 더 큰 dev 코퍼스에서의 읽기 순서·조사(L3) 효과. **NOT_DETECTABLE(→FAIL)** ⇔ v ≤ 4/19 → 실제 CVE에서 병목은 읽기
순서가 아니라 탐지다; 다음은 L3 조사가 탐지를 올리는지. 그 외 INCONCLUSIVE. 범위를 못 찾은 버전은 비탐지로 센다. 재실행 튜닝 0회.

## Held-out 처리

dev만. DREA jsonl은 dev id로만 매칭하고 held-out 줄은 저장·출력하지 않는다. djangoat·dvpwa·DVGA 비접근.

## 결과

19쌍 × 2버전 × 3표 완료(오류 0, 약 2.48M 토큰), 하니스 `8eb84440`. raw: `results/repopairbench/rpb-dev-detect-given-read-20261116-r1/detect_given_read.json`.
- 취약본 탐지 **v = 7/19**, 수정본에서도 탐지 **f = 5**, 수정 구분(v ∧ ¬f) **3**(horilla CWE-601·octoprint CWE-79·lightning CWE-94).
- **흐름형 9쌍**: v 6, f 3, 구분 3. **비흐름형 10쌍**(인증·인가·로직): v **1**(octoprint CWE-307, 수정본도 탐지), 구분 **0**.
- 수정본에서도 같은 함수를 짚음: pymatgen·octoprint CWE-307·kohya_ss·ParlAI config(4쌍 모두 v·f 3/3), pdm은 수정본에서만 탐지.

## 결론

**INCONCLUSIVE(사전등록: v 7 ∈ (4, 10)).** 파일을 단독으로 읽어도(낙관적 상한) D0p 발굴은 비흐름형 CVE를 거의 짚지 못하고(1/10), 흐름형은 짚더라도
절반은 수정본도 똑같이 짚는다(구분 3/9). 즉 실제 CVE에서 Stage I의 병목은 읽기 순서·그래프가 아니라 **비흐름형 탐지**와 **수정 전후 판별**이다 —
판별은 정적 판정이 아니라 Stage II 실행 증거의 몫이라는 역할분할-5와 일치한다. 한정: n=19, 단일 파일 노출, DREA 편향, 3표 다수결. dev·exploratory.
