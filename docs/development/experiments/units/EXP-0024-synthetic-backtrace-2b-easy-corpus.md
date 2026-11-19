---
id: EXP-0024
title: Kill-test 2b — does a real LLM sink→source backtrace separate attacker-reached sinks from safe ones (easy single-file corpus, 16 cases)
status: TERMINAL
date: 2026-11-18             # registered retroactively; the run itself was 2026-11-18 03:03
target: synthetic-backtrace
run_ids: [backtrace-2b-killtest-20261118-r1]
impl_revision: 1d5e7e9d
baseline: null
changed_vars: [sink_to_source_backtrace]
unchanged: [corpus sha16 0229945dcef6727d (docs/design/prototypes/backtrace_2b_corpus.py), strict_room clean room, one run no re-tuning]
model_roles: {backtrace: gpt-5.6-luna@medium}
raw_path: results/synthetic-backtrace/backtrace-2b-killtest-20261118-r1/
spec: docs/design/05-footprint-graph.md
generalization: exploratory
verdict: PASS
supersedes: null
lessons: []
---

## 가설

사후 등록이다(사전등록은 실행 전 대화와 커밋 fdb557ba 메시지에 남아 있다). sink에서 거꾸로 올라가는 역추적이 진짜 공격자 도달(TP)을
지우지 않고(f 낮음) 상수·바운드·int·allowlist 같은 안전한 sink를 걸러내는가(s 높음). 결정론 모델(kill-test 2a)이 필요로 한 실제 s·f를 잰다.

## 결과

- 16케이스(TP 8 / FP 8), 파싱 실패 0, 오류 0.
- s(SAFE | FP) = 1.0 (8/8), f(SAFE | TP) = 0.0 (0/8), 정확도 16/16.
- 토큰 120,608 (호출당 약 7.5k, 대부분 클린룸·harness 고정 부분), 75.5초.

## 결론

역추적이 근본적으로 안 된다는 가설은 기각. 그러나 만점은 코퍼스가 쉽다는 신호다: 전부 단일 파일·교과서 케이스이고 프롬프트가 분류
기준을 거의 알려 준다. 어려운 흐름의 s·f는 EXP-0025에서 잰다. 합성 코퍼스라 일반화 아님.
