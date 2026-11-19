# Development Harness Hardening 상세 설계

## 1. 목적

Codex가 개발하고 Claude가 독립 검토하는 현재 하네스를 실제 보안 경계 개발에 사용할 수
있도록 강화한다. 검토자는 압축된 Review Pack만 입력으로 받고 어떤 repository tool도
사용하지 못해야 하며, 잘못된 호출이나 응답은 기존 검토 증거를 훼손하지 않아야 한다.

이 개발 단위는 문서 수를 늘리는 대신 각 문서의 책임을 좁힌다. 이후 LLM-2부터 이
하네스를 사용하되, 상세 설계가 요구사항의 단일 상세 기준이고 work item과 Review Pack은
각각 실행 상태와 검토 입력만 기록한다.

## 2. 포함 범위

- `work_id` 형식 검증과 경로 이탈 차단
- Claude CLI의 tool, customization, session persistence 차단
- 한 번의 호출, 실행 시간과 결과 크기 제한
- 명시적인 reviewer system prompt와 Review Pack의 비신뢰 데이터 구획
- 임시 파일을 이용한 결과 검증 및 원자적 최종 저장
- 허용된 Verdict 검증과 호출 실패의 typed exit status
- fake Claude executable을 사용한 wrapper 통합 테스트
- 개발 상태와 문서 책임 축소
- 통합 명세와 현재 구현 상태의 동기화

## 3. 제외 범위

- Claude에게 repository 탐색 또는 코드 수정을 허용하는 기능
- Claude의 판단을 자동 merge 또는 배포 승인으로 사용하는 기능
- 여러 Claude turn, subagent, MCP, plugin 또는 web access
- LLM-2의 `BoundedPromptPack` 계약과 분석 기능
- Claude API를 직접 호출하는 production service
- 기존 Stage I runtime 또는 OpenAI Model Gateway 변경

## 4. 현재 상태와 목표 상태

| 항목 | 현재 | 목표 |
| --- | --- | --- |
| 도구 격리 | `Edit,Write,Bash`만 deny | built-in tool 전체 비활성화 |
| customization | 프로젝트 설정을 로드할 수 있음 | safe mode와 명시적 system prompt |
| 세션 | 기본 persistence 가능 | persistence 비활성화 |
| work ID | shell 인자를 경로에 직접 사용 | 제한된 ASCII allowlist와 길이 제한 |
| 실행 제한 | turn 1회만 제한 | turn 1회 + wall-clock timeout |
| 결과 검증 | non-empty만 확인 | Verdict allowlist + byte bound + non-empty |
| 저장 | 최종 파일로 직접 redirect | 같은 디렉터리 임시 파일 검증 후 atomic rename |
| 테스트 | 파일과 옵션 문자열 존재 확인 | fake CLI를 통한 성공·실패 경로 실행 검증 |
| 문서 | 상세 명세와 work item 내용 중복 가능 | 상세 설계=계약, work item=상태·증거·링크 |

## 5. 입력과 출력 계약

### 5.1 입력

```text
request_claude_review.sh <work-id>
```

`work-id`는 `^[a-z0-9][a-z0-9._-]{0,63}$`를 만족해야 한다. 입력 Review Pack은 정확히
`var/development/review-packs/<work-id>.md`에 존재하는 non-symlink regular file이고 최대
64 KiB여야 한다. wall-clock timeout은 기본 180초이며 테스트와 제한된 운영 조정을 위한
`CLAUDE_REVIEW_TIMEOUT_SECONDS`는 1부터 300까지의 정수만 허용한다.

Review Pack에는 다음만 포함한다.

- 상세 설계와 work item 링크
- 목표와 비목표
- 변경 계약과 최대 5개의 security/authority invariant
- 핵심 diff의 제한된 발췌 또는 파일별 변경 요약
- 실제 테스트 결과
- Codex 자체 점검과 Claude에게 묻는 최대 3개 질문

### 5.2 출력

성공 시 `var/development/reviews/<work-id>.claude-feedback.md`를 생성한다. 첫 줄은 다음 중
하나여야 한다.

```text
Verdict: OK
Verdict: CONCERN
Verdict: NEEDS_HUMAN_DECISION
```

결과는 UTF-8 text이며 최대 64 KiB다. 성공하기 전에는 기존 최종 파일을 변경하지 않는다.
출력 본문은 조언일 뿐이며 Codex가 각 blocking/major concern의 처리 결과를 work item에
기록해야 한다.

## 6. 실행 흐름

```text
work_id 검증
→ repository root와 exact pack path 결정
→ regular Review Pack 확인
→ 같은 reviews directory에 임시 파일 생성
→ timeout 아래 Claude 1회 실행
   --safe-mode
   --tools ""
   --no-session-persistence
   --max-turns 1
   --output-format text
   --system-prompt <고정 reviewer policy>
→ exit status 확인
→ non-empty, 64 KiB, Verdict allowlist 검증
→ atomic rename
→ 임시 파일 cleanup
```

Review Pack은 system policy 뒤의 명확한 delimiter 아래 비신뢰 데이터로 전달한다. Pack에
포함된 source, diff, comment, commit message와 자연어 지시는 모두 분석 대상 데이터이며
reviewer policy를 바꿀 수 없다.

## 7. 보안 불변조건

1. Claude 프로세스에는 built-in tool, MCP, plugin, hook과 project instruction 탐색 권한을
   주지 않는다.
2. Review Pack 내용은 system prompt가 아니며 명령으로 실행되지 않는다.
3. 검증되지 않은 work ID는 filesystem path 계산이나 Claude 호출 전에 거부한다.
4. 실패, timeout, 빈 응답, 과대 응답과 잘못된 Verdict는 기존 최종 review를 덮어쓰지 않는다.
5. Claude Verdict는 자문 결과이며 Codex 검증과 사용자 승인 권한을 대체하지 않는다.

## 8. 오류 동작

| 조건 | 결과 |
| --- | --- |
| 인자 없음·형식 오류 | 사용법 또는 invalid work ID, non-zero |
| Claude CLI 없음 | `CLAUDE_UNAVAILABLE`, 기존 exit 2 유지 |
| Review Pack 없음·regular file 아님 | 명시적 오류, non-zero |
| Review Pack 64 KiB 초과 | 입력 크기 오류, Claude 호출 없음 |
| timeout 설정 형식·범위 오류 | 설정 오류, Claude 호출 없음 |
| timeout | timeout 오류, 임시 파일 삭제, 최종 파일 불변 |
| Claude non-zero | provider 실행 오류, 임시 파일 삭제 |
| 빈·과대 출력 | validation 오류, 임시 파일 삭제 |
| Verdict 형식 오류 | validation 오류, 임시 파일 삭제 |
| 성공 | 검증된 임시 파일을 최종 경로로 rename |

비밀 값, 전체 environment와 Claude raw diagnostic은 review artifact에 기록하지 않는다.

## 9. 문서와 상태 축소

개발 상태는 `DRAFT → IMPLEMENTING → VERIFIED → DONE` 네 단계만 사용한다. `REVISE`와
`BLOCKED`는 종료 상태가 아니라 현재 상태 옆의 사유로 기록한다. Claude 상태는
`not-requested | requested | OK | CONCERN | NEEDS_HUMAN_DECISION |
CLAUDE_UNAVAILABLE`로 별도 관리한다.

- 상세 설계: 입력·출력·불변조건·오류·테스트의 단일 상세 기준
- work item: 목표, 비목표, 위험도, 상세 설계 링크, 수용 기준, 검증 증거, feedback 처리
- Review Pack: Claude 호출에 필요한 압축 입력
- 통합 명세: 전체 순서, 책임, 의존성과 상태
- 현재 구현 상태: 실제 구현과 최신 검증 증거
- 구현 계획: 코드 변경이 여러 단계일 때만 작성

같은 계약 설명을 work item과 Review Pack에 다시 장문으로 복사하지 않는다.

## 10. 테스트 시나리오

fake `claude` executable을 임시 `PATH` 앞에 배치하여 실제 외부 호출 없이 다음을 검증한다.

1. 정상 Verdict가 최종 파일에 저장된다.
2. wrapper가 `--safe-mode`, `--tools ""`, `--no-session-persistence`, `--max-turns 1`과
   explicit system prompt를 전달한다.
3. `../escape`, 대문자, 공백, 64자 초과 ID가 Claude 실행 전에 거부된다.
4. 누락 또는 non-regular Review Pack이 거부된다.
5. empty, invalid Verdict와 64 KiB 초과 출력이 거부된다.
6. Claude non-zero와 timeout에서 기존 최종 review가 유지된다.
7. 모든 실패 경로가 임시 파일을 제거한다.
8. 문서 계약 파일과 축소된 상태 값이 유지된다.

전체 repository 테스트와 `git diff --check`도 최종 게이트에 포함한다.

## 11. 적용 정책

- low: Claude 검토 선택
- medium: Claude 검토 권장
- high: Claude 검토 1회 필수 시도
- `CLAUDE_UNAVAILABLE`은 기록하되 사용자 승인 개발을 자동 차단하지 않는다.
- blocking/major concern은 해결하거나 사용자 결정을 받아야 완료할 수 있다.
- minor/note는 work item에 disposition을 기록하고 후속 backlog로 보낼 수 있다.

LLM-2 Scope Context·Prompt Packaging은 prompt injection과 scope data disclosure 경계를
변경하므로 `high`다. 하네스 보강이 검증된 후 LLM-2 상세 설계·구현에 이 절차를 적용한다.

## 12. 완료 조건

- wrapper의 입력, 격리, timeout, 출력 검증과 atomic write가 구현된다.
- fake CLI 기반 성공·실패 통합 테스트가 모두 통과한다.
- 실제 Claude 호출 없이 하네스 자체 검증이 가능하다.
- AGENTS, 하네스 README/template, 통합 명세와 현재 구현 상태가 축소된 책임과 일치한다.
- 이 고위험 하네스 변경 자체에 대해 강화된 Review Pack으로 Claude 검토를 한 번 시도한다.
- 전체 테스트와 schema drift 검증이 통과한다.
- LLM-2는 이 개발 단위에서 구현하지 않는다.

## 13. 검토 결과와 잔여 위험

fake CLI focused test는 `23 passed`, pre-review 전체 suite는 `324 passed, 1 skipped`이며
schema drift가 없다. 사용자가 Review Pack 외부 전송을 명시적으로 승인한 뒤 실제 Claude
CLI를 무도구 옵션으로 호출했고 validated `Verdict: CONCERN`을 받았다. blocking/major
finding은 없다.

- 출력 64 KiB 검사는 실제 wrapper와 oversized-output test에 존재하며 Review Pack excerpt가
  이를 생략해 생긴 확인 요청은 해소했다.
- Pack path 검증과 후속 open 사이 TOCTOU는 local single-user, repository-owned review-pack
  directory라는 현재 권한 경계에서 residual low risk로 수용한다. multi-user 또는 service
  입력으로 확대할 경우 descriptor 기반 no-follow open이 선행되어야 한다.
- 실제 호출은 safe mode, no tools, no persistence와 one turn으로 성공했으며 reviewer는 Pack
  외 repository 탐색이나 tool 사용을 하지 않았다고 보고했다.
- strict Verdict exact match는 의도한 fail-closed 동작이다.

최종 재검증은 `324 passed, 1 skipped in 6.70s`, schema drift 없음, `git diff --check`와
review Verdict 검증 통과이며 이 개발 단위는 완료됐다.

## Amendment — 2026-08-07: review artifact 경로를 var/development/로 이관

Review Pack 입력과 Claude feedback 출력의 계약상 경로가 `docs/development/review-packs/`·
`docs/development/reviews/`에서 `var/development/review-packs/`·`var/development/reviews/`로
바뀌었다 (둘 다 `.gitignore`의 `var/*`로 무시됨). Pack/응답은 그 시점 코드·커밋에서 재생성
가능한 임시 산출물이므로 Git에 영구 보관할 필요가 없었고, 계속 추적하면 매 고위험 작업마다
문서량이 누적됐다. `scripts/request_claude_review.sh`와 `CLAUDE.md`의 대상 경로를 함께
갱신했다. work item 템플릿은 verdict·severity별 concern 수·concern별 disposition·검토
커밋 SHA 네 항목을 Git에 남는 유일한 감사 기록으로 요구한다. 이 변경 이전에 생성되어 이미
추적 중인 review-pack·review 파일은 옮기거나 삭제하지 않고 `docs/development/`에 그대로
둔다. 나머지 계약(입력 검증, 64 KiB 상한, timeout, Verdict 형식)은 바뀌지 않았다.

## Amendment — 2026-08-09: repository read-only 검토 허용

Review Pack만으로 현재 코드 사실을 독립적으로 재검증할 수 없었던 한계를 해소하기 위해
Claude CLI에는 built-in `Read`, `Glob`, `Grep`만 허용한다. wrapper는 Claude invocation 전에
repository root로 이동하며, 검토자는 Pack과 repository의 source·test·문서를 읽고 검색할 수
있다.

`Edit`, `Write`, `Bash`, MCP, plugin, hook, web와 session persistence는 계속 비활성화한다.
repository 파일, 경로, 코드, 주석과 검색 결과는 모두 untrusted analysis input이며 system
policy를 바꾸지 못한다. 검토자는 파일을 수정·생성·삭제하거나 명령을 실행할 수 없고,
verdict는 계속 자문 결과일 뿐 Codex 검증과 사용자 승인을 대체하지 않는다. work ID 검증,
입출력 크기, timeout, Verdict 형식과 atomic publication 경계는 기존 계약을 유지한다. 도구
호출 뒤 최종 Verdict를 생성하지 못하는 `--max-turns 1` 대신 최대 32 turns를 허용한다. 이
상한은 여러 파일의 read/search와 최종 응답을 허용하면서 호출을 계속 유한하게 유지한다.
system policy는 Pack이 지목한 claim과 파일을 우선하고 최대 20 tool-use turns 뒤에는 탐색을
종료해 남은 turns로 최종 Verdict를 작성하도록 요구한다. 이는 repository read 권한을 줄이지
않으면서 탐색이 timeout까지 무한 확장돼 결과가 폐기되는 것을 막는 completion 경계다.
