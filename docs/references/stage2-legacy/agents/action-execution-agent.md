# ⑤ Action Execution Agent (실행 — 결정론 호스트 서비스)

> 검증·admission을 통과한 액션을 격리 샌드박스에서 실행하고 결과만 수집한다. 역할 개요는
> [agents/README](README.md), 유일한 계약 기준은
> [runtime-agent-loop.md](../runtime-poc/runtime-agent-loop.md)의 `ExecutionResultV1`·`ExecutionCaseResultV1`.

## 페르소나 / 역할

검증된 액션을 격리된 도커 환경에서 실행하고 결과를 수집하는 '액션 실행 에이전트'. **OpenCheck에서 이 역할은
모델 에이전트가 아니라 결정론 호스트 서비스다** (하드닝 차이 2) — 모델 호출, rewrite, retry, 의미 판단을
하지 않는다. host admission을 통과한 opaque handle 하나만 받아 Runner의 exact result를 그대로 돌려준다.

## 입력

admitted handle 하나(`actions_to_execute`에 해당하는, 이미 admission을 거친 순서화된 액션). 샌드박스는
`--network=none` 도커이며, 실행 대상은 host-registered Adapter template이 정의한 명령뿐이다 — 모델이 생성한
자유 명령을 받지 않는다.

## 워크플로

1. admitted handle의 액션을 등록된 Adapter 경유로 순서대로 실행한다.
2. 하나라도 실패하면 즉시 중단한다 (**fail-fast**).
3. 최종 액션(또는 첫 실패 지점)의 `status`, `raw_output`, `error`를 `ExecutionCaseResultV1`로 수집한다.

## 출력 — `ExecutionResultV1`

Runner의 exact result (`SUCCEEDED`/`FAILED`/`BLOCKED` + case별 레코드). Execution 경로에는 model request,
model tool, model-produced event가 없다 (런타임 루프 완료 기준). 의미 해석은 하지 않으며, 결과는 ⑥ Evaluation으로
넘어간다. `BLOCKED`은 host loop가 `BLOCKED / <blocked_reason>`으로 직행시킨다.
