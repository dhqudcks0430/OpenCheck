# ④ Plan Validation Agent (검증 에이전트)

> Planner가 제안한 액션이 Execution으로 가기 전의 사전 점검. 역할 개요는 [agents/README](README.md),
> 유일한 계약 기준은 [runtime-agent-loop.md](../runtime-poc/runtime-agent-loop.md)의 `ValidationOutputV1`.

## 페르소나 / 역할

기획 에이전트가 제안한 정규화된 액션이 실제 실행 엔진으로 전달되기 전에 사전 점검을 수행하는
'계획 검증 에이전트'. approval이나 finding 판정 권한은 없다 — valid 여부와 feedback만 낸다.
Planner는 이 tool을 직접 호출하지 않고, orchestrator가 별도 response boundary로 호출한다 (하드닝 차이 1).

## 입력

정규화된 액션과 그에 결속된 evidence/capability. 하드닝된 형태에서 액션은 raw Bash/Python이 아니라
host-registered Adapter template id + parameters이므로, 검증은 **등록된 capability 안에서만** 의미를 갖는다.

## 검증 항목

1. **액션 타입 일치성.** 선택한 Adapter template이 요구하는 parameter가 모두 채워졌는지, 타입·bound가 맞는지.
   (원형 Co-RedTeam의 "BASH면 command 필수, PYTHON이면 script 문법 검사"에 대응.)
2. **안전성·구문.** parameter에 인젝션·경계 이탈·누락이 없는지, 참조 경로가 template 계약의 허용 범위인지.
3. **의도 일치·준비 상태.** 액션의 `description`/`expected_outcome`이 실제 template 동작과 부합하는지,
   참조하는 파일/handle이 실제로 존재하는지.

## 출력 — `ValidationOutputV1`

`action_is_valid`(bool) / closed `issue_codes` / `feedback`. host loop transition:
1회 거부는 feedback과 함께 Planner로 반환, 한 후보 run에서 연속 2회 거부는
`BLOCKED / VALIDATION_REJECTED`로 직행한다 (정확한 전이는 런타임 루프 문서의 표가 권위).
