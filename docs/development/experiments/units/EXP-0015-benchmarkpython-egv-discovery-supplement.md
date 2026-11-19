---
id: EXP-0015
title: EGV discovery supplement on BenchmarkPython — D0 batch vs D0p small batches vs D1 graph-scope vs D2 union (verification fixed to armB k=1)
status: TERMINAL
date: 2026-11-15
target: benchmarkpython
run_ids: [benchmarkpython-egv-disc-20261115-r1]
impl_revision: cdd83a1a6cb5
baseline: EXP-0014
changed_vars: [discovery_batch_size, graph_scoped_discovery, discovery_union]
unchanged: [BenchmarkPython f1291485, armB verifier prompt and k=1, luna gpt-5.6-luna@medium via codex exec in bwrap clean room, Joern 4.0.677 via JoernExecutor, bench_dev scorer]
model_roles: {discovery: gpt-5.6-luna@medium, armb_verify: gpt-5.6-luna@medium}
raw_path: results/benchmarkpython/benchmarkpython-egv-disc-20261115-r1/
spec: docs/design/infra/egv-harness.md
generalization: exploratory
verdict: FAIL
supersedes: null
lessons: ["PITFALLS#측정-5", "PITFALLS#역할분할-5"]
---

## 가설

EXP-0014의 발굴 recall 상한(참 63 중 19 미주장, 75/140 파일 주장 0)은 그래프가 없어서가 아니라 묶음 크기 때문일 수 있다. D0p(≤3 파일·≤12,000 B
묶음)가 이를 대부분 회복하면 그래프 범위 발굴(D1)·합집합(D2)의 추가 이득은 작다. 사전등록 게이트(명세 amendment "discovery supplement"):
`SUPPLEMENT_PASS` ⇔ D1 또는 D2 중 한 모드가 검증 후 recall − D0p ≥ +0.05 **그리고** F1 ≥ D0p F1. D0p − D0(묶음 효과)도 보고.

## Held-out 처리

dev(target-partition `benchmarkpython-f129148`). 2차 층화 표본: 시드 `egv-disc-20261115`, 범주당 10, 1차 표본과 서로소 → **136 케이스**
(참 57 / 안전 79; sqli는 전체 16 중 1차가 10을 써 6만 남음; 12,000 B 초과 파일 0). helpers/는 실행 목록에만 포함, 채점 목록에는 제외.
실행 순서: D0 발굴 1회 → D1 발굴 1회 → D0p 발굴 1회 → D2 = `--union-from` D0·D1 저장 주장(추가 발굴 0) → 각 armB 검증 → `bench_dev gate`.
튜닝 반복 없음.

## 결과

채점: `bench_dev gate`(채점 목록 136 = 참 57 / 안전 79, helpers 제외). 검증은 모든 모드 armB k=1.

| 모드 | 발굴 호출 / 토큰 | 주장 | 발굴 recall (전체 / taint / 비흐름) | TP | FP | precision | recall | F1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| D0 batch (40 KB) | 7 / 145,329 | 49 | 0.579 / 0.541 / 0.650 | 27 | 5 | 0.844 | 0.474 | 0.607 |
| D0p small (≤3 파일·≤12 KB) | 47 / 382,631 | 67 | 0.789 / 0.919 / 0.550 | 41 | 10 | 0.804 | 0.719 | 0.759 |
| D1 graph_scope | 48 / 358,946 | 74 | 0.825 / 0.973 / 0.550 | 42 | 9 | 0.824 | 0.737 | 0.778 |
| D2 = D0 ∪ D1 (`--union-from`, 발굴 0) | 0 | 95 | 0.877 / 1.000 / 0.650 | 43 | 9 | 0.827 | 0.754 | 0.789 |

- paired bootstrap(테스트 파일 단위): **D0p−D0 recall +0.246 [0.111, 0.385]**, precision −0.040 [−0.149, 0.067];
  D1−D0p recall +0.018 [−0.091, 0.128]; D2−D0p recall +0.035 [−0.049, 0.123], precision +0.023 [−0.050, 0.093].
- taint 클래스: 검증 후 recall D0 0.541 → D0p 0.865 → D1 0.892 → D2 0.946. 비흐름(securecookie·trustbound·hash·weakrand)은 모든 모드 0.35–0.45.
- 범위 함수: 425 메서드 중 293(69%), 타임아웃·오류 0, scope 쿼리 20.4 s. 검증 토큰 armB: D0 300,755 · D0p 418,039 · D1 468,039 · D2 555,726.
- 게이트: `SUPPLEMENT_FAIL` — D1(+0.018)·D2(+0.035) 모두 recall +0.05 미달(F1 조건은 둘 다 충족).
- raw: `results/benchmarkpython/benchmarkpython-egv-disc-20261115-r1/`(`gate.json`, 모드별 `d0/ d0p/ d1/ d2/`).

## 결론

FAIL(사전등록 게이트). EXP-0014의 발굴 누락은 **대부분 묶음 크기 때문**이었다: 묶음만 줄여도(D0p) 검증 후 recall이 0.474 → 0.719(+0.246,
CI가 0을 배제), taint 발굴 recall 0.541 → 0.919. 그래프 범위 발굴은 그 위에 +0.018~+0.035만 더했고 CI가 0을 포함한다. 이 타깃은 단일 파일·소형
케이스라 그래프가 범위를 거의 좁히지 못했다(메서드 69%가 범위 함수) — 컨텍스트 관리의 이득이 드러날 조건(컨텍스트를 넘는 대형·교차 파일 코드)이
아니다. 비흐름 클래스는 흐름 기반 범위로는 원천적으로 돕지 못한다. dev, exploratory, 튜닝 0회.
