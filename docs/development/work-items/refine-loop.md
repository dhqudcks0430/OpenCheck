# refine-loop: 단계 ① Critique↔Analysis REFINE 왕복 (2026-11-18)

- 상태: IMPLEMENTED (오프라인 검증 1791 통과). 코드 리뷰 r8은 소유자 지시로 중단, 과잉 클린룸 코드 삭제(2026-11-18)
- 위험도: high (상태 전이·Agent 권한·클린룸 경계·Stage 2 인계 계약)
- 브랜치: `feat/pipeline-reset` (설계 커밋 `b6acb445` 위)
- 설계: [06](../../design/06-critique-refine.md) · [07](../../design/07-orchestration.md), 단계 ① 순서는
  [docs/design/README.md "구현 단계와 리뷰 게이트"](../../design/README.md). 관련 단계 ① 절: 02·04·08·09·10

## 목표

Critique가 weaken·unresolved를 내면 round·예산이 남는 동안 Analysis에 근거 보강(REFINE)을 요청하고, 다 쓰면 kill 없이
`forwarded_refine_exhausted`로 Stage 2에 넘긴다. 함께: witness-free 등급 원자 전환, 클린룸 경계 사건 정지, 두 보고 모양, 인계 v1 생산자.

## 비목표

- 족적 그래프(②), 멀티턴 analyze(③), `build_floor` 대체(④), 토큰 장부 배선(08 T4·T5)
- 실 분석 LLM 호출(과금). 모든 검증은 가짜 응답으로 오프라인에서

## 소유자 결정

- REFINE 규칙·NO_FURTHER_EVIDENCE 즉시 종료·실패 버전 되돌리기(2026-11-18, module-design-docs 참조)
- 설계 리뷰 r5 잔여 7건(H1–H3, M1–M3, L1)은 이 구현의 필수 요구사항, 커밋 게이트는 독립 코드 리뷰 APPROVE

## 수용 기준

- 단계 ① Task 12개의 Observable acceptance 전부, 준비 Task 경계마다 진입점 게이트 T07-0이 고치지 않은 채 통과
- r5 잔여 7건이 코드와 테스트로 닫힘(각각 테스트 이름으로 추적)
- 전체 테스트가 구현 전 기준선 대비 회귀 없음, ruff 통과, `git diff --check` 통과
- 독립 코드 리뷰(codex gpt-6.2-sol high) — r1~r7 REVISE 처분 완료. 소유자가 클린룸 강화와 r8을 중단하고 진행을 지시

## 리뷰 처분

- 코드 리뷰 r1~r7 (codex gpt-6.2-sol high): 모두 REVISE (HIGH 3·4·2·3·2·4·4), CRITICAL 0. 상태 기계·witness-free·REFINE seam은
  r1부터 승인, 막힌 곳은 클린룸 감사·산출물 격리·직렬화. 소유자 결정: 클린룸 위협 모델(로컬 오픈소스 도구, Cloudflare
  security-audit-skill 방식: 차단 우선, 고정 한도 fail-closed 감사 리더 1개, 검증 불가 = `AUDIT_UNVERIFIABLE`), 타임아웃 잘린 줄은
  해석하지 않고 `TRUNCATED_TAIL` 기록(r6 뒤 부분 파서 삭제), 리뷰 합격선 = Cloudflare 절차(r7 뒤; 그보다 엄격한 요구는 후속 과제).
- 소유자 결정(r7 뒤): "Clean room이 중요한게 아니야", 에이전트가 읽는 범위는 하네스로 제한. 클린룸의 역할은 codex 자체 도구를
  꺼서 하네스 우회를 막는 것뿐. 클린룸 강화와 코드 리뷰 r8 중단, 다음 단계로 진행.

## 후속 과제 (커밋을 막지 않음)

- 클린룸: 코드 리뷰 r3~r7에서 덧붙인 사후 감사 강화는 소유자 지시("필요이상으로 과하게 개발한부분은 지우고")로 삭제했다.
  `strict_room.py`는 설계 커밋 시점과 같고, 그 위에 위반 감지 시 런 정지(`CleanRoomBreach`, 빈 인계, 종료 코드 2)만 남는다.
  사후 감사를 더 단단하게 만드는 일은 대상 코드를 실행하는 Stage 2 샌드박스 작업 때 다시 본다(근거: 08 D-08-9).
- REFINE 효과 실측: 같은 조건 `max_rounds` 0 대 N 사전등록 실험(과금, 소유자 확인 필요)

## Living specification 영향

- `docs/현재_구현_상태.md`: 머리말을 단계 ① 완료·REFINE 미실측으로, 모듈 표 02·04·06·07·08·09·10 상태를 modules.json과 같게
- `docs/Agent_Workflow_통합_명세서.md`: 구현 순서의 ①을 완료로, 모듈 표 같은 행 갱신
- 설계 문서 02·04·06·07·08·09·10 §3 현재 상태와 구조 페이지 "현재 상태와 다음"을 구현 사실에 맞춤

## 검증 증빙

커밋 메시지에 기록한다.
