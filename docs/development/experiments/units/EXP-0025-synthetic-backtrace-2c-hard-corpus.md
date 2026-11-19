---
id: EXP-0025
title: Kill-test 2c — real LLM sink→source backtrace on a hard multi-file corpus with a neutral prompt (14 cases)
status: TERMINAL
date: 2026-11-18             # registered retroactively; the run itself was 2026-11-18 03:07
target: synthetic-backtrace
run_ids: [backtrace-2c-killtest-20261118-r1]
impl_revision: fdb557ba
baseline: EXP-0024
changed_vars: [sink_to_source_backtrace, hard_corpus]
unchanged: [gpt-5.6-luna@medium, strict_room clean room, one run no re-tuning]
model_roles: {backtrace: gpt-5.6-luna@medium}
raw_path: results/synthetic-backtrace/backtrace-2c-killtest-20261118-r1/
spec: docs/design/05-footprint-graph.md
generalization: exploratory
verdict: PASS
supersedes: EXP-0024
lessons: []
---

## 가설

사후 등록이다(사전등록은 커밋 efa8632e 메시지에 남아 있다). 교차파일·동적 디스패치·2-hop import·래퍼·저장형 2차·프레임워크 raw()·
allowlist·비위험 인자 함정이 든 하드 코퍼스(sha16 9ace2a3c4c329d39, `docs/design/prototypes/backtrace_2c_corpus.py`)와 분류 기준을 주지
않는 중립 프롬프트에서도 역추적이 TP를 지우지 않고 FP를 걸러내는가.

## 결과

- 14케이스(TP 7 / FP 7), 파싱 실패 0, 오류 0.
- s = 0.714 (5/7), f = 0.0 (0/7), 정확도 12/14.
- 틀린 2건은 모두 보수적(SAFE를 REACHES로 = 유지): c06 래퍼 `as_int(x)=int(x)` 본문을 열지 않음, c14 allowlist 값 집합을 공격자 선택으로 봄.
- 토큰 105,363 (호출당 약 7.5k), 77.3초.

## 결론

어려운 흐름에서도 진짜 후보를 지우지 않았다(f=0) — recall 비용 없이 FP 약 71%를 걸러낸다. 다만 N=14·모델 1개·손으로 만든 코퍼스라
f=0은 "낮음"이지 "0 보장"이 아니다. 그래서 역추적 결과는 삭제가 아니라 강등(downweight)에만 쓴다(05). 래퍼 본문 추적은 playbook·harness
개선 거리(02·04). 일반화 아님.
