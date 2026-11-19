# agent-autonomy-thin-design: 에이전트 자율 재설계 — 하네스 중심, 최소 호스트 (2026-11-19)

- 상태: VERIFIED (설계만, 독립 리뷰 게이트 1 r1~r3 처분 완료, 남은 Critical/High 0)
- 위험도: high (에이전트 권한·계약·하네스·클린룸 진입 경로를 바꾸는 설계)
- 브랜치: `feat/pipeline-reset` (방향 커밋 `89089a99` 위, 코드는 단계 ③ `21a3d017` 그대로)
- 방향: [결정사항 §2.4](../../OpenCheck_OSS_분석_파이프라인_결정사항.md) · 설계: [README](../../design/README.md), [01](../../design/01-intake-inventory.md)–[10](../../design/10-stage2-dynamic.md)

## 목표

§2.4대로 recon·Analysis·Critique·Orchestration 에이전트가 탐색·판단·멈춤·처분을 정하고, 코드는 최소 호스트(세션 러너, 호스트 도구 다섯 개,
역할별 스키마·인용 검사, 파이프라인, 클린룸, 런 토큰 상한 하나)만 갖는 설계. 핵심 산출물은 설치 가능한 하네스 문안 다섯 개(03 §4.4, 04 §4.7·§4.8,
06 §4.5, 07 §4.6, 공용 TOOLS 블록 08, 압축 뒤 안내 05)와 단일 구현 단위 S1(+ 기준 실측 S1-00).

## 비목표

- 구현(S1)과 실측(S1-00, S1 뒤 EXP) — 이 work item은 설계만
- 신뢰도를 올리는 호스트 장치(그래프 버전·연결 멤버십, 예약, 합법성·처분 전제 표, 영수증·대조표, 압축 크기 증명, 단계별 이전) — 소유자 규칙으로 금지
- `strict_room.py` 변경, Stage 2 런타임

## 수용 기준

- 03–08이 README 템플릿을 따르고 하네스 문안 다섯 개가 설치 시뮬레이션(TOOLS 바이트 동일, 자리표시자 없음, 0열 JSON 파싱)을 통과
- §2.4·최소 호스트 위반 없음, S1을 문서만으로 구현 가능, 독립 리뷰 Critical/High 0
- `build_structure_docs --check`, `tests/scripts/test_build_structure_docs.py`, `git diff --check`, 코드·테스트 변경 없음

## 검증

- 구조 문서 `--check` 통과, 테스트 50 passed, `git diff --check` 통과, `src/`·`tests/`·`evaluation/`·`strict_room.py` 변경 없음
- 작업자 보고: 설치 시뮬레이션·예시 의미 검사 0건. 03–08 약 3,900줄(호스트 장치 제거, 하네스 전문 포함)

## 리뷰 처분 (codex gpt-6.2-sol high, 요청 = 실제)

- 무거운 설계(Opus 작성; 먼저 astra 초안은 보안 방법론이 빠져 폐기)의 게이트 0 r1 H16·r2 H17 → 소유자 결정으로 최소 호스트 전환, 무거운 설계는 대체됨.
- 얇은 설계 게이트 1: r1 C0 H12 M8 L2 → 22건 수정. r2 C0 H5 M7 L1 → 14건 수정, R2-M7은 방향 문서 문구라 소유자 결정(Q46)으로 반영.
  r3(확인) C0 H1 → R3-H1(실패한 Critique 재시도가 이전 실질 판정을 가림)과 R2-H4 잔여를 조정자가 07에서 직접 수정(재리뷰 없음).
  R2-H5 잔여(공백·비ASCII 경로 거부)는 소유자 결정 Q47로 유지.
- 리뷰 보고서: `/var/tmp/oc-orch/ref/` (`redesign-review-r1/r2.md`, `design-gate1-review{,-r2,-r3}.md`, 작성자 보고 `thin-*.md`)

## 소유자 결정

- Q30 런 토큰 상한 하나(세션별 턴·비용 상한 없음), Q36 기준선 = S1 전 단계 ③ 경로 과금 런(S1-00), Q46 §2.4 연결 문구를 "노드·엣지로 된
  source→sink 인용 사슬(그래프 연결), 호스트는 형식·인용만"으로 통일, Q47 셸에 안전하지 않은 경로는 preflight 전 거부.
- 나머지 확인 사항(1–48)은 각 설계 문서 결정 기록의 추천 기본값을 따른다.

## Living specification 영향

- 두 리빙 문서: 모듈 표 10행을 `modules.json`과 같게, "다음"을 S1-00 → S1 → 사전등록 dev 실험으로
- 구조 페이지·`modules.json` 01–10, 생성기 개요 문구 갱신
