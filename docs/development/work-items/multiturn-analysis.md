# multiturn-analysis: 단계 ③ 멀티턴 Analysis 루프 (2026-11-19)

- 상태: VERIFIED (오프라인 검증, 독립 리뷰 r1·r2 처분 완료, 남은 Critical/High 0)
- 위험도: high (Analysis·REFINE 에이전트 계약과 프롬프트, 07 시임 `AnalyzeFn`, 스냅샷·렌더 경계를 바꾼다)
- 브랜치: `feat/pipeline-reset` (단계 ② 커밋 `d02047a0` 위)
- 설계: [01](../../design/01-intake-inventory.md) T1 · [04](../../design/04-analysis-agent.md) T3·T4 ·
  [05](../../design/05-footprint-graph.md) §3 · [06](../../design/06-critique-refine.md) T06-4 ·
  [07](../../design/07-orchestration.md) T07-6 · [08](../../design/08-budget-clean-room.md) T2(+T1 키 기록 부분)

## 목표

단일샷 Analysis를 호스트가 구동하는 멀티턴 루프(CONTINUE/EMIT/SETTLE, 역추적 턴)로 바꾸고, 05 족적 그래프에 기록하며,
모든 에이전트가 고정 스냅샷 위 과금 읽기 뷰로만 소스를 본다. REFINE은 후보를 낸 루프를 다시 연다.

## 비목표

- 장부 한도·예약 API(`BudgetCapsV1`, reserve/draw/close_round/settle/cancel/release), `TOKEN_BUDGET_EXHAUSTED` 집행 — 장부 통합 단계(08 T5, ④ 뒤)
- 뷰의 `ls`/`grep`/`refs`/`render_facts`(03 recon, ④), `build_floor` 대체(④), 01 T2·T3, 07 T07-5
- 보안 판단을 코드로 옮기는 일: 등급·판정·역추적 결론은 에이전트가 내고, 호스트는 인용 참조·상태 전이·스텝 한도만 본다
- 실 LLM 측정(사전등록 유닛으로만)

## 조정자와 확정한 결정

- (A) `agents/harness/refine.md`를 턴 모드 REFINE으로 제자리 재작성
- (B) frontier 노드나 읽었지만 SETTLE하지 않은 노드가 남은 동안 루프 계속, 둘 다 없고 대기 대상도 없을 때 `FRONTIER_EMPTY`
  (한 창의 두 번째 sink를 잃지 않기 위해 — Stage 1 recall 우선)

## 수용 기준

- 각 설계 문서 §9 단계 ③ 오프라인 시나리오 통과(SAFE 역추적 판정에서 후보 수·신원·등급 불변 포함)
- 진입점 게이트 `tests/evaluation/test_entrypoints.py` 재고정(호출 2 → 4, 키 경로 불변)
- 전체 오프라인 회귀 없음, ruff, `git diff --check`, `build_structure_docs --check`, provider 호출 0
- 독립 리뷰(codex gpt-6.2-sol high) Critical/High 0

## 검증

- 전체 오프라인 1832 passed, 12 skipped, 0 failed (구현 1808 — 단일샷 경로 삭제로 1841에서 −33; r1·r2 수정 +24)
- `grep -rn "_render_file(" src/opencheck/agents` → 0. 설계 문장 오류는 01·04·05·06·07·08에서 제자리 수정
- Task별 파일·테스트·진입점 게이트 변경 세부는 커밋 메시지

## 리뷰 처분

- r1 (codex gpt-6.2-sol high, 요청=실제): REVISE C0 H6 M9 L2. 수정 H1~H5, M7, M8, M10~M13, M15, L16, L17(작업자 claude-opus-5-5 high).
  H1 스냅샷 고정이 대상 `.git/config`의 fsmonitor·필터 명령을 실행 → 객체만 읽는 git 명령으로 dirty. M15 요약 ①에 읽었지만 닫지 않은 노드.
  거절(설계 문장만 보강): H6 빈 snippet은 턴 스키마 위반(§5.1-5·§7), M9 REFINE_EVIDENCE는 투영 엣지로 판정.
  M14 역추적 → Critique: 소유자 결정 A(단계 ③은 순위 신호로만, 실측 뒤 재결정), 04 §8·05 §5.E 제자리 수정.
- r2 (같은 리뷰어, 하네스 중심 규칙 적용): REVISE C0 H2 M8 L5 + HARNESS 5. r1 수정 12건 확인(H5·M11은 남은 경로 지적으로 이어짐).
  수정: H1 LAST TURN 메모를 한 줄로 이스케이프(04 §6.6), L2·L3·L4 설계 문장. 거절: H2 스냅샷 확인↔읽기 경쟁 — 고정 중 호스트에
  동시 쓰기 주체가 있어야 하는 위협이고 fd 기반 순회는 방어 계층 추가(소유자 규칙). 재설계로 대체(결정사항 §2.4): M1 역추적 경로 과금(역추적이
  Critique로 이동), M2·M3 창 서빙(도구 읽기로 대체), L1 dry-run 가짜. 재설계 입력: M4 `defs`의 AST 줄 좌표(호스트 도구로 남음),
  HA1~HA5 하네스(analysis.md 기억·OPEN 설명, 역추적 프롬프트, refine.md 불변식, critique.md stand/unresolved 경계,
  playbook·위협모델의 엣지 provenance·등급 지시 충돌). 보고서 `/var/tmp/oc-orch/impl3-review-r{1,2}.md`.

## Living specification 영향

- `docs/현재_구현_상태.md`: 머리말에 단계 ③ 완료(장부는 아직 런타임 한도 아님, 실 LLM 미측정, 1832 통과), 01·04·05·06·07·08 행을
  modules.json과 같게, §8 남은 작업(④, 장부 통합, T07-5, 실측)
- `docs/Agent_Workflow_통합_명세서.md`: 구현 순서의 ③을 완료로, 장부 통합 단계 추가, 01·04·05·06·07·08 행 갱신
- 구조 페이지: modules.json 01·04·05·06·07·08, 05 "현재 상태와 다음"(루프에 연결됨)
