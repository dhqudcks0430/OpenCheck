# module-design-docs: 모듈별 설계 문서 + 설명용 구조 페이지로 문서 체계 전환 (2026-11-18)

- 상태: VERIFIED (문서 체계). 단계 ① 설계 잔여 7건은 단계 ① 구현에서 해소(소유자 결정)
- 위험도: high (AGENTS.md 규칙 변경, 계약 권위 위치 변경, 옛 명세·계획 삭제)
- 브랜치: `feat/pipeline-reset`
- 설계: [docs/design/README.md](../../design/README.md) (모듈 10개, 12절 템플릿, 공유 타입 소유)

## 목표

모듈마다 설계 문서 하나(구현 에이전트용 계약·알고리즘·구현 단계)와 구조 페이지 하나(외부 독자용 설명: 알고리즘,
구조 선택 근거 실험, 버린 대안)를 같은 ID로 둔다. Amendment 절을 없애고 제자리 수정으로 바꾼다.

## 비목표

- 코드 동작 변경 (구현은 각 설계 문서의 §10 단계에서 따로)
- 인프라 설계(`docs/design/infra/`)의 기존 Amendment 절 정리 — 다음에 그 문서를 고칠 때 제자리로 흡수

## 소유자 결정 (2026-11-18)

1. 승인 설계 기준 모듈 10개(옛 02-cpg-substrate·06-grading 폐기), `docs/design/` 모듈별 1파일, 옛 specs·plans 흡수 후 삭제
2. Critique 뒤 REFINE: weaken·unresolved만, 접지 실패 REFINE과 max_rounds 공용, 소진 시 kill 없이 Stage 2로
3. NO_FURTHER_EVIDENCE는 즉시 종료·forward, REFINE 버전이 접지 실패하면 직전 접지 버전으로 되돌려 forward
4. recon 실패(재시도 1회 후)는 런 중단 — 모든 의무 `deferred/RECON_FAILED`
5. 누락된 실 LLM 실행 4건을 실험 유닛으로 소급 등록(EXP-0022~0025)
6. 독립 리뷰어 codex `gpt-6.2-sol` high, 모든 리뷰·작업 프롬프트 첫머리에 "에이전트 중심, 결정론 아님" 원칙

## 수용 기준

- `docs/design/`에 modules.json의 모든 모듈 ID와 같은 설계 문서, 12절, Amendment 없음 (`tests/test_document_taxonomy.py`)
- 구조 페이지마다 설계 문서 링크 (`tests/scripts/test_build_structure_docs.py`), `--check` 통과
- `docs/specs/`·`docs/plans/` 없음, 문서 링크 검사 통과, 실험 레지스트리 `--check` 통과
- 독립 리뷰 — 소유자 결정에 따라 단계별 게이트. 단계 ① 설계는 r5 잔여 7건을 구현으로 넘김, ②③④는 각 단계 구현 전에 그 범위로 리뷰

## 리뷰 처분

- r1 (codex gpt-6.2-sol high): REVISE — C0 H6 M7 L4. 처분: 전부 수용, 수정 작업자에게 배정(호스트 집행 기본값 4건은
  coordinator가 지정: 단계 ① 호출 횟수 예산 유지, 읽지 않고 닫은 노드는 `partial/SETTLED_UNREAD`, witness-free 등급 좁히기를
  단계 ①로, 인계 파일 v2는 recon 단계에서)

- r2 (codex gpt-6.2-sol high): REVISE — C0 H7 M8 L4 (r1 17건 중 해결 10·부분 7 확인). 처분: 전부 수용. 소유자 결정(2026-11-18):
  이후 리뷰는 구현 단계별 게이트 — 3차는 단계 ① 범위만 APPROVE 기준. 호스트 기본값: rank tier는 채점·인계 순서 힌트만,
  witness-free 전환은 생산자·소비자 원자적 1작업(옛 기록 재채점 경로 없음), 클린룸 위반은 단계 ①에서 전파·런 중단·인계 0건
- r3 (codex gpt-6.2-sol high, 단계 ① 게이트): REVISE — C0 H4 M5 L2 (r2 단계 ① 지적 11건 중 해결 7·부분 4). 처분: 전부 수용.
  기본값: 단계 ①을 준비 작업 + 활성화 작업 1개로 재구성, OBSERVED 항목은 신원 없는 감사 거부, REFINE 결과는 파서·주입 시임
  공용 구조 검증, 되돌리기는 현재 버전 접지 상태로만 결정, 타임아웃 중 기록된 경계 사건은 위반으로 보존
- r4 (codex gpt-6.2-sol high, 단계 ① 게이트): REVISE — C0 H4 M6 L1 (r3 처분 확인). 처분: 전부 수용, 리뷰어 수정안대로
- r5 (codex gpt-6.2-sol high, 단계 ① 게이트): REVISE — C0 H3 M3 L1 (지적 수 11→11→7 감소, 전부 호스트 검증·클린룸 증거·
  산출물 격리 세부). 소유자 결정(2026-11-18): 잔여 7건을 단계 ① 구현 Task spec의 필수 요구사항으로 넘기고, 설계 문서는 구현과
  함께 고치며, 단계 ① 커밋 게이트는 독립 코드 리뷰 APPROVE

## Living specification 영향

- `docs/Agent_Workflow_통합_명세서.md`: 권위 표(계약 = `docs/design/`), 모듈 표 10개로 교체, 개발 원칙(제자리 수정)
- `docs/현재_구현_상태.md`: 머리말을 현재 M1 코드·EXP-0022/0023 결과로, 모듈 표 10개로 교체, 남은 작업에 구현 순서 ①~④

## 검증 증빙

커밋 메시지에 기록한다.
