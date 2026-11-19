# codex-claude-review-gate: Codex–Claude 독립 리뷰 게이트

- 상태: DONE
- 위험도: high
- Claude feedback: CLAUDE_UNAVAILABLE
- 상세 설계: [`2026-08-09-codex-claude-review-gate-design.md`](../process/2026-08-09-codex-claude-review-gate-design.md)
- 구현 계획: [`2026-08-09-codex-claude-review-gate.md`](../process/2026-08-09-codex-claude-review-gate.md)

## 목표

Codex가 개발과 finding의 최종 판단을 담당하고, Windows PowerShell에서 현재 Git diff를
Claude Code에 read-only로 전달하는 진단 가능한 기본 리뷰 게이트를 제공한다.

## 비목표

- 기존 `scripts/request_claude_review.sh` 또는 과거 Review Pack을 삭제·이동하지 않는다.
- Claude 설치·인증·secret 저장·source 수정 권한·자동 fix 기능을 추가하지 않는다.
- 유료 Claude 호출을 사용자 승인 없이 실행하지 않는다.

## 수용 기준

- `scripts/claude-review.ps1`이 diff·timeout·출력 크기를 제한하고 실패 stderr를 보존한다.
- Claude는 safe mode, no persistence, empty tool set, 단일 turn으로만 실행된다.
- untracked 파일은 호출 전 거부하고 UTF-8 stderr·출력 및 이전 결과의 원자 교체를 보장한다.
- 성공 결과는 stdout과 `.agent-reviews/claude-review.md`에 함께 제공된다.
- Codex는 finding을 검증하고 유효한 문제만 수정하며 Claude pass를 최대 2회로 제한한다.
- 기존 Bash Review Pack 경로는 호환용으로 유지되고 `.agent-reviews/`는 Git에서 제외된다.

## Living specification 영향

- `docs/Agent_Workflow_통합_명세서.md`: 기본 diff review gate와 read-only·2-pass 계약을 추가한다.
- `docs/현재_구현_상태.md`: 구현 파일, CLI/runtime 상태와 fresh 검증 결과를 기록한다.

## 검증 증빙

- baseline: `tests/test_development_harness.py` — `23 passed in 2.09s`.
- focused command: `~/code/opencheck/.venv/bin/pytest -q
  tests/test_development_harness.py tests/test_superpowers_document_taxonomy.py` —
  `28 passed, 8 skipped`; skips는 PowerShell runtime 부재로 실행 기반 gate tests 미수행.
- full offline: `1884 passed, 10 skipped in 127.18s`; external call 0건.
- `git diff --check` 통과; `git check-ignore .agent-reviews/example.md`는 `.gitignore:6` 확인.
- Claude Code `2.1.220`; PowerShell runtime이 PATH에 없어 wrapper live 실행은 불가했다.

## Claude 피드백 처리

- Verdict: CLAUDE_UNAVAILABLE (PowerShell runtime 부재, 유료 live 호출 미승인)
- Severity별 concern 수: Claude 해당 없음; Codex 독립 review Critical 0, Important 5, Minor 2
- Concern별 1줄 disposition: 원자 교체·untracked 누락·stderr·UTF-8·실행 테스트 5건을 모두
  remediation하고 재검토에서 남은 Critical/Important 0; risk 정책과 exact shared `.venv` command도 정합화.
- 검토 대상 커밋 SHA: 해당 없음(uncommitted tracked diff)
