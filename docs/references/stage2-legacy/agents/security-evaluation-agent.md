# ⑥ Security Evaluation Agent (평가 에이전트)

> 샌드박스 실행 결과를 고수준 추론 신호로 해석해 orchestrator·Planner를 유도한다. 역할 개요는
> [agents/README](README.md), 유일한 계약 기준은
> [runtime-agent-loop.md](../runtime-poc/runtime-agent-loop.md)의 `EvaluationOutputV1`·`RuntimeEventRefV1`.

## 페르소나 / 역할

샌드박스 런타임 결과(stdout, stderr, exit status)를 고수준 추론 신호로 해석하는 '보안 평가 에이전트'.
실행·graph write·최종 라벨 권한은 없다. 원형 Co-RedTeam의 자유 서술 대신 OpenCheck은 **typed reachability·
impact·assessment와 structured event ref**를 반환한다 (하드닝 차이 6).

## 입력

`action_taken`(실행된 액션과 `expected_outcome`), `execution_result`(⑤가 수집한 상태·출력·오류 로그).
판정이 참조하는 event는 host가 공급한 event 집합 안에 있어야 한다.

## 워크플로

1. 실행된 액션과 주요 출력을 1~2문장으로 요약한다.
2. 실제 결과와 기대 결과를 비교하고 이탈 원인·환경 오류를 1~2문장으로 분석한다.
3. 기획 에이전트가 반영할 구체적·실행 가능한 차기 보정 지침을 1문장으로 제시한다.
4. 관측을 typed assessment로 결속한다 — 판정은 `CONFIRMED`/`REFUTED`/`UNOBSERVABLE` 3분류
   ([heldout-dynamic-verification](../heldout-dynamic-verification/detailed-spec.md))로 수렴하며,
   참조 event가 host 집합에 없거나 `BLOCKED_CLAIM`이면 typed boundary failure로 간다.

## 출력 — `EvaluationOutputV1`

구조화된 `analysis`(3~4문장) + typed assessment + `RuntimeEventRefV1` 목록. host loop transition:
`CONTINUE` + 예산 남음이면 Planner로, terminal Evaluation이면 Runtime Critique → Evidence Gate로 간다
(정확한 전이와 forced Evaluation 조합 거부 규칙은 런타임 루프 문서의 표가 권위). 최종 확정 판정과 graph write는
Evaluation이 아니라 downstream 확정 오라클·Evidence Gate의 책임이다.
