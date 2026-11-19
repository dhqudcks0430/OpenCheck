# OpenCheck 개발 하네스

이 디렉터리는 Codex가 주도하는 개발 작업의 명세와 검증 증거를 연결한다.
제품의 단일 기준은 계속해서 `docs/Agent_Workflow_통합_명세서.md`와
`docs/현재_구현_상태.md`다.

## 작업 흐름

```text
DRAFT → IMPLEMENTING → VERIFIED → DONE
```

`REVISE`와 `BLOCKED`는 별도 상태를 늘리지 않고 현재 상태 옆의 사유로 기록한다. Codex는
명세 작성, 구현, 독립 diff 검토, 테스트, living specification 갱신과 완료 증빙을 전담한다.

## 적용 범위

기능, 버그 수정, 계약, schema, runtime, authority, security 변경은
해당 모듈의 설계 문서(`docs/design/NN-<module>.md`, 구현 단계 포함)와 이를 링크한 `work-items/` 실행
기록에서 시작한다. 설계 문서는 계약의 유일한 상세 기준이고 work item은 상태와 증거를 기록한다.
문서만 고치거나 독립된 테스트만 수정하는 작은 변경은 `AGENTS.md`에 따라 생략할 수 있다.

## 문서 책임

- 상세 설계: 입력·출력, 불변조건, 오류와 테스트 계약
- work item: 상태, 위험도, 수용 기준, 검증과 review disposition
- 통합 명세: 전체 구조, 순서, 의존성과 상태
- 현재 구현 상태: 실제 구현과 최신 검증 증거
- E2E 실험 비교: [`experiments/README.md`](experiments/README.md)에 실행 전 고정한 변경점과 종료 후 품질 지표를
  기록하고 raw artifact는 tracked 문서 밖에 둔다
- live model comparison: `i10-live-model-comparison-results.md`에
  모델별 고정 조건, sanitized attempt 집계와 bounded 최종 판정을 기록

## 검토

아래 manual cross-model workflow와 retired Sendbird review gate는 기본·필수 개발 단계가 아니다.
별개로 repository `AGENTS.md`가 medium/high-risk 작업에 규정한 Orca Claude Sonnet 5.5 plan 또는
staged-diff review는 제한된 standing authorization과 민감정보 제외 규칙 안에서 수행한다. Codex가
승인된 명세와 실제 diff를 직접 대조하고 관련 test/lint/typecheck/build, finding disposition과 모든
repository write를 소유한다. 과거 Review Pack·feedback은 당시 감사 기록으로 보존한다.

## Manual cross-model workflow

사용자가 아래 저장소 스킬을 직접 명령한 경우에만 Claude를 read-only 설계·계획 또는 최종
검토 보조자로 사용할 수 있다.

```text
$opencheck-cross-model-workflow start <goal>
$opencheck-cross-model-workflow resume <work-item-path>
$opencheck-cross-model-workflow review <work-item-path>
```

`start`는 Codex가 검증한 설계를 해당 모듈 설계 문서(`docs/design/`)에 기록하고 work item을 연결한 뒤 사용자 승인을 기다린다. `resume`은
승인된 범위만 구현·검증하고 Claude 최종 검토를 요청한다. `review`는 최종 검토가 중단되거나
불가능했던 work item만 한 번 재시도한다. Claude는 저장소를 쓰지 않으며 모든 파일 작성,
사실 검증, 구현, 테스트와 finding disposition은 Codex가 담당한다.

활성 Sendbird `cc` plugin 또는 companion script가 없으면 `CLAUDE_UNAVAILABLE`로 중단하며 설치,
login 또는 설정을 자동 변경하지 않는다. Codex가 검증한 material finding이 있으면
`AWAITING_USER_DECISION`에서 멈추고 사용자 지시 없이 수정하거나 재검토하지 않는다. 이 수동
경로는 기본 Codex-only 흐름이나 필수 완료 gate를 바꾸지 않는다.

## 사용 방법

1. 상세 설계를 작성·승인하고 `templates/work-item.md`를 `work-items/<work-id>.md`로 복사해 링크한다.
2. 구현·관련 test/lint/typecheck 뒤 `git status --short`와 diff를 직접 검토한다.
3. 유효한 문제를 최소 수정하고 관련 검사를 다시 실행한다.
4. 검증 결과와 남은 concern을 work item 및 `registry.md`에 반영한다.

## 프로젝트 작업 규칙

시작점은 [AGENTS.md](../../AGENTS.md)다. 상세 절차는 작업에 따라 읽는다.

- [Git 작업과 커밋](git-workflow.md)
- [Orchestration 모델 계약](orchestration-contract.md)
- [문서 배치와 전환](documentation-policy.md)
- [위험도별 검증과 리뷰](review-policy.md)
