# 위험도별 검증과 리뷰 규칙

[AGENTS.md](../../AGENTS.md)의 상세 규칙이다. 해당 작업을 수행할 때 함께 따른다.

## 위험도별 개발 절차

새 작업인지보다 실제 영향, 호환성, 복구 난이도로 분류한다. 새 component라는 이유만으로 자동으로
high risk가 되지 않는다. 영향이 불확실하면 먼저 조사하고, 중대한 불확실성이 남으면 높은 절차를
적용한다. 진행 중 범위가 커지면 재분류한다. 같은 component에 low/medium 변경이 연속해서 누적되면
다음 변경 전에 누적 영향과 rollback을 다시 평가한다. 세 번째 연속 변경부터는 자동 high 판정 대신
high 기준 해당 여부를 명시적으로 기록한다.

### Low risk

판단 기준:

- 영향이 작고 쉽게 되돌릴 수 있다.
- public 계약, security/authority, schema 또는 persistent data 동작을 바꾸지 않는다.

필수 절차:

- 관련 최소 검증
- `git diff --check`
- 실제 설명이 바뀐 문서만 갱신

별도 계획, work item 또는 외부 review는 기본적으로 필요하지 않다.

### Medium risk

판단 기준:

- 영향 범위를 제한할 수 있는 사용자 기능이나 runtime 동작 변경
- wire/schema/hash projection과 persistent identity를 바꾸지 않는 호환 가능한 계약 확장

필수 절차:

- 기존 component 계획에 범위, 완료 기준과 검증 방법 반영
- 의미 있는 focused regression test
- 최종 통합 diff의 Claude Sonnet 5.5 review
- 관련 lint, typecheck, build 또는 integration 검증

중요한 migration이나 독립 security boundary가 있으면 구현 전 계획 review도 수행한다. 작은 task마다
외부 review를 반복하지 않는다.

### High risk

판단 기준:

- security, authentication 또는 authorization 경계 변경
- Agent/tool authority 변경
- 호환성을 깨는 public 계약이나 schema 변경
- hash-bound 또는 strict wire 계약의 field·identity·projection 변경
- persistent data migration, data loss 또는 비가역 변경 위험
- 영향을 자신 있게 제한하기 어려운 변경

필수 절차:

- 구현 전 상세 component 계획
- 구현 전 Claude Sonnet 5.5 계획 review
- 필요한 회귀와 관련 통합 검증
- migration과 rollback 검증
- 최종 통합 diff의 Claude Sonnet 5.5 review

medium/high-risk의 commit 단위가 곧 final diff review 단위다. 독립적으로 검증·review할 수 없는 중간
step은 uncommitted 상태로 유지하고 통합 diff review 뒤 하나의 commit으로 만든다. 큰 initiative를
여러 commit으로 나눌 때는 각 commit이 독립 acceptance와 rollback을 갖는 별도 review 단위여야 한다.

### Work item

work item은 위험도만으로 자동 생성하지 않는다. 장기 작업, 여러 session/agent 인계, 단계별 activation
또는 복잡한 검증 상태를 관리할 때 `docs/development/work-items/`에 둔다. 계획 link, 상태, 검증 결과와
남은 문제만 간결하게 기록하고 설계·계획을 복제하지 않는다.
## Test와 refactor 원칙

- bug fix는 가능하면 실패를 재현한 뒤 의미 있는 regression test로 고정한다.
- 기능 변경은 사용자 또는 runtime 동작을 증명하는 test를 작성한다.
- 문서 수정이나 단순 내부 변경에 구현을 그대로 복제하는 형식적 RED test를 만들지 않는다.
- cleanup/refactor는 변경 범위와 유지할 동작을 먼저 정리한다.
- 영향을 받는 동작의 회귀 검증이 부족하면 편집 전에 필요한 test를 보완한다.
- 한 번에 하나의 smell 또는 boundary를 정리하고 관련 검증 뒤 다음 변경으로 간다.
## Review finding과 종료 조건

finding은 다음 심각도로 분류한다.

- **Critical**: 실제 authority 우회, 심각한 data loss/보안 실패 또는 안전한 진행 불가능
- **High**: 주요 계약·보안·정확성 실패로 현재 변경을 commit하면 안 됨
- **Medium**: 영향이 제한되지만 수정하거나 명시적으로 disposition해야 하는 결함
- **Low**: 작은 유지보수성·명확성 문제
- **Info**: 선택적 개선 또는 관찰

현재 authoritative diff에 unresolved Critical 또는 High가 있으면 수정하거나 증거로 기각한 뒤
재검토한다. 둘 다 0이면 Medium 이하를 최종 보고에 기록하고 반복 review를 종료한다. 변경 위험도와
finding 심각도는 서로 대체하지 않는다.

- Critical/High를 증거로 기각하려면 구현자 판단만으로 닫지 않고 같은 evidence를 다음 reviewer에게
  제공해 disposition을 확인한다.
- finding을 반영해 staged diff가 바뀌면 다시 review한다. Medium 수정도 동일하다.
- 같은 material finding이 두 remediation cycle 뒤에도 반복되거나 reviewer 간 결론이 충돌하면
  자동 반복을 중단하고 commit을 보류한 채 사용자에게 evidence와 선택지를 보고한다.
- Low/Info만 남고 diff를 바꾸지 않으면 추가 review 없이 종료할 수 있다.

OpenCheck 분석 변경의 review에는 다음을 포함한다.

- attack-surface coverage
- Graph 확장과 source-to-sink 연결
- candidate/evidence 품질
- Critique disposition
- budget 안에서의 완료 여부
- no-finding과 incomplete의 구분

따옴표, 공백, 서식, 명명과 문장 표현은 machine contract나 실제 의미를 깨뜨리는 재현 가능한 영향이
없으면 finding으로 기록하지 않는다.
