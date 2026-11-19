# external-claude-review-workflow-retirement: 기본 외부 Claude 리뷰 workflow 폐기

- 상태: VERIFIED
- 위험도: high — 저장소 개발 거버넌스와 검토 완료 조건 변경
- 상세 설계: 기존 `codex-claude-review-gate` 개발 단위의 폐기이며 새 제품 기능·계약은 만들지 않음
- 구현 계획: 사용자 직접 지시에 따른 폐기; 제거 전 설계·계획·work item은 역사 기록으로 보존

## 목표

- Claude 리뷰를 기본 또는 필수 개발 단계에서 제거한다.
- Claude 전용 실행 wrapper, repository prompt와 새 Review Pack/feedback 생성 경로를 제거한다.
- Codex가 명세·diff·관련 검사를 직접 검토하는 단일 기본 경로를 명시한다.

## 비목표

- 과거 Review Pack, feedback, work item과 checkpoint의 감사 기록을 다시 쓰거나 삭제하지 않는다.
- 사용자가 특정 변경에 대해 별도 외부 검토를 명시적으로 요청하는 선택권은 막지 않는다.
- 제품 runtime, Agent authority, schema 또는 provider 호출 경로는 변경하지 않는다.

## 수용 기준

- Claude 전용 prompt·wrapper·templates가 존재하지 않고 active registry·policy gate가 제거된다.
- AGENTS와 개발 하네스는 외부 Claude 리뷰를 완료 조건으로 요구하지 않는다.
- 진행 중인 I-10 상위 계약과 미래 unit gate도 Codex 직접 검토를 사용한다.
- 과거 검토 결과는 역사적 증거로 남고 외부 호출은 발생하지 않는다.

## Living specification 영향

- `docs/Agent_Workflow_통합_명세서.md`: 기본 외부 gate 폐기와 Codex 직접 검토 책임을 현재 계약으로 반영.
- `docs/현재_구현_상태.md`: wrapper가 활성 상태라는 설명을 과거 기록으로 축소하고 현재 workflow를 갱신.

## 검증 증빙

- RED: retired path 8개가 모두 존재해 retirement test 실패.
- GREEN: development harness·taxonomy `8 passed`.
- final full offline suite: `1864 passed, 2 skipped in 127.73s`; 외부/model 호출 0.
- 최종 `git diff --check`, active-reference scan과 focused suite를 재실행한다.

## Review disposition

- 검토 범위: 정책 문서, 개발 하네스, I-10 future gate, 실행 파일 삭제, 역사 기록 보존 경계.
- 발견한 concern과 처리: registry의 Claude 전용 열과 I-10의 미래 Claude gate를 generic Codex review로 교체.
- 남은 위험 또는 사용자 결정: 별도 외부 검토는 사용자 명시 요청이 있을 때만 독립 작업으로 수행.
