# OpenCheck 문서 안내

> 처음이라면 저장소 루트의 [`ARCHITECTURE.md`](../ARCHITECTURE.md)(파이프라인 지도)부터 본다.

## 1. 읽는 순서

1. [OSS 분석 파이프라인 결정사항](./OpenCheck_OSS_분석_파이프라인_결정사항.md) — 방향 권위 (agent-centric)
2. [구조 문서](./structure/index.html) — 모듈별 설명: 알고리즘, 구조를 고르게 한 실험, 버린 대안 (원본
   `structure/src/`, 재생성 `python3 scripts/build_structure_docs.py`, `--check`로 최신 여부 확인)
3. [모듈 설계 문서](./design/README.md) — 모듈별 계약·알고리즘·테스트·구현 단계 (구현 에이전트용)
4. [현재 구현 상태](./현재_구현_상태.md) — 구현 사실과 최신 검증
5. [Agent Workflow 통합 명세서](./Agent_Workflow_통합_명세서.md) — 통합 architecture·개발 단위 index

## 2. 권위 구분

| 대상 | 권위 위치 |
| --- | --- |
| 방향·원칙 | `OpenCheck_OSS_분석_파이프라인_결정사항.md` |
| 설명 (모듈·알고리즘·구조 선택 근거) | `structure/` |
| 계약 (필드·코드·한도·오류·테스트·구현 단계) | [`design/`](./design/README.md) (인프라는 `design/infra/`) |
| 구현 사실·최신 검증 | `현재_구현_상태.md` |
| 실험 기록 | [`development/experiments/`](./development/experiments/README.md) (유닛 + 생성 인덱스) |
| 작업 상태 | [`development/registry.md`](./development/registry.md), `development/work-items/` |
| 교훈·정정 | [`../PITFALLS.md`](../PITFALLS.md) |

## 3. 참고 자료 (현재 계약 아님)

- [`references/co-redteam/`](./references/co-redteam/원문_프로세스_추출.md) — Co-RedTeam 원문 프로세스와
  역할 매핑 (도메인별 playbook 설계의 근거)
- [`references/stage2-legacy/`](./references/stage2-legacy/README.md) — 옛 Stage II 동적 확정 계약 중
  재사용 가치가 있는 것
- [`references/vulnpy-ground-truth/`](./references/vulnpy-ground-truth/README.md) — VulnPy 정답지 V3 설계

2026-11-17 이전 제품(Stage I source-review, Stage II runtime, Working Security Graph, Control Room 등)의
문서는 저장소 정리에서 삭제되었고 백업 브랜치 `feat/working-security-graph-phase0`에 남아 있다.
