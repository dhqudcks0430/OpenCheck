# Co-RedTeam → 독립 Agent Workflow 매핑

## 1. 적용 원칙

독립 시스템은 Co-RedTeam의 역할 분리, evidence-grounded discovery와 실행 피드백 loop를
참고한다. 그러나 논문의 모든 Agent를 처음부터 상시 실행 계층으로 만들지 않는다.
현재 필요한 판단만 Agent 역할로 두고, 정규화·정책·상태 전이는 결정론적 코드가
소유한다.

원문 근거는 [`원문_프로세스_추출.md`](./원문_프로세스_추출.md)와 로컬 PDF를 따른다.
현재 architecture의 최종 결정은
[`Agent_Workflow_통합_명세서.md`](../../Agent_Workflow_통합_명세서.md)가
소유한다.

## 2. 역할 매핑

| Co-RedTeam 원문 | 독립 시스템 | 결정 |
| --- | --- | --- |
| Orchestrator | `StageIPipeline` | scope, budget, artifact와 상태 전이를 결정론적으로 조정 |
| Analysis Agent | `stage_i.analysis` | bounded Pass A/B/C와 code evidence 생성 |
| Critique Agent | `stage_i.critic` | 공격적 anchor를 받지 않고 evidence를 중립 재검증 |
| curated vulnerability | `HypothesisNormalizer` | “확정 취약점” 대신 반증 가능한 가설로 결정론적 정규화 |
| Planner | 보존된 Stage II harness | 여러 검증 전략의 선택이 필요할 때만 runtime 설계 |
| Validation Agent | deterministic policy validation 우선 | LLM 의견과 실행 권한을 분리 |
| Execution Agent | deterministic isolated Worker 후보 | model tool binding 금지 |
| Evaluation Agent | Evidence Review/Report에 통합 가능 | 서술과 권위 있는 evidence 판정을 분리 |
| layered memory | 선택적 Curator 후처리 | 검증된 artifact만 승인 후 저장·재사용 |

Proposal은 현재 typed artifact를 만드는 정규화 함수다. Planner·Validation·Execution·
Evaluation·Memory harness는 논문 추적성을 위해 보존하지만 Stage I Python runtime이나
API에는 연결하지 않는다.

## 3. 그대로 유지하는 원문 원칙

- Analysis와 Critic의 반복 refinement
- source, guard, sink와 execution context를 잇는 code-level evidence chain
- action의 타입, 의도, 기대 결과와 실제 결과 비교
- 실패하면 중단하고 결과를 다음 계획에 반영하는 closed loop
- Pattern, Strategy, Technical Action을 구분하는 memory 개념

## 4. 의도적으로 바꾼 부분

### 4.1 Discovery 우선

논문의 전체 Stage I·II를 순서대로 구현하지 않는다. 먼저 다음 한 흐름에서 실제 분석
품질을 검증한다.

```text
Immutable Snapshot
→ Repository Recon
→ AuditScope 하나
→ scoped Analysis
→ isolated Critic
→ evidence-backed result
```

이 결과가 충분할 때에만 reproduction, execution 또는 memory를 다음 수직 슬라이스로
추가한다.

### 4.2 Proposal을 가설로 제한

Critic이 승인해도 결과를 취약점으로 확정하지 않는다. immutable target, finding과
evidence hash에 연결된 `RiskHypothesis`를 만들고 반증 조건을 보존한다.

### 4.3 Exploit을 bounded reproduction으로 변환

원문의 free command/script와 PoC 중심 모델은 다음 제약을 갖는 검증으로 바꾼다.

- catalog에 등록된 probe만 선택
- target, scope, template와 artifact hash에 결합
- network, process, 시간과 출력 예산을 host가 강제
- 실패, partial과 coverage gap을 `INCONCLUSIVE`로 보존
- live 또는 제3자 target을 기본적으로 제외

### 4.4 Validation과 실행 권한 분리

Validation Agent가 `action_is_valid=true`를 반환해도 실행 권한이 생기지 않는다. 향후
실행은 deterministic policy와 human approval이 발급한 hash-bound
`ExecutionGrant`를 Worker가 다시 확인해야 한다.

### 4.5 Evaluation과 증거 판정 분리

LLM은 직전 실행을 설명하고 다음 시도를 제안할 수 있다. 성공 여부, provenance,
coverage, truncation과 spoof 가능성은 host-authoritative Evidence Review가 판정한다.

### 4.6 Memory를 핵심 파이프라인 밖으로 이동

검증되지 않은 finding, prompt 또는 technical action을 자동 재사용하지 않는다.
memory 후보는 approval, scope, expiry와 poisoning 검사를 거친 검증 artifact를
참조해야 한다.

## 5. Refinement 정책

- Discovery refinement 기본값: 2회
- 설정 가능한 절대 상한: 3회
- 같은 evidence gap이 해소되지 않으면 terminal `INCONCLUSIVE`
- 원문의 장기 exploitation loop를 초기 Lab에 그대로 적용하지 않음

상한은 비용 절감만을 위한 것이 아니다. 근거 없는 prompt 연쇄가 취약점 확신으로
변하는 것을 막는 안전 경계다.

## 6. 현재 구현과 보류

현재 구현된 사실은 [`현재_구현_상태.md`](../../현재_구현_상태.md)에만 기록한다.
옛 논문 역할 문서(`agents/*.md`)는 2026-11-17 저장소 정리에서 삭제되었으며 백업 브랜치
`feat/working-security-graph-phase0`에 남아 있다. 현재 역할 정의는 `ARCHITECTURE.md` §2가 기준이다.

다음 항목은 현재 architecture의 필수 선행 단계가 아니다.

- model 기반 Planner·Validator·Evaluator
- isolated action Worker와 실제 target reproduction
- approval UI와 signed grant
- Long-Term Memory retrieval
- 운영 배포와 multi-tenant 기능

각 항목은 이전 수직 슬라이스의 측정 결과가 필요성을 입증한 뒤 별도 계획으로 추가한다.

## 7. 장기 검증 불변조건

- finding은 code location과 evidence ID로 역추적할 수 있어야 한다.
- Critic은 evidence 부족 finding을 승인할 수 없어야 한다.
- raw model action은 catalog와 policy mapping 없이 Worker에 도달할 수 없어야 한다.
- validation 의견만으로 execution 호출이 발생해서는 안 된다.
- 실행 실패, timeout과 partial 수집은 “관찰되지 않음”을 “안전함”으로 바꾸지 않아야 한다.
- 자연어 Evaluation은 authoritative evidence 판정을 대체하지 않아야 한다.
