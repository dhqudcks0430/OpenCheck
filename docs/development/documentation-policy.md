# 문서 배치와 전환 규칙

[AGENTS.md](../../AGENTS.md)의 상세 규칙이다. 해당 작업을 수행할 때 함께 따른다.

## 문서 역할과 기준 위치

| 위치 | 독자와 책임 |
| --- | --- |
| `README.md` | 처음 보는 사람을 위한 프로젝트 개요·실행 방법 |
| `ARCHITECTURE.md` | 파이프라인 지도: 단계·역할·파일 매핑 |
| `docs/README.md` | 문서 index |
| `docs/OpenCheck_OSS_분석_파이프라인_결정사항.md` | 방향 권위 (agent-centric 결정) |
| `docs/Agent_Workflow_통합_명세서.md` | 통합 architecture·개발 단위 index (living) |
| `docs/현재_구현_상태.md` | 구현 사실과 최신 검증 (living) |
| `docs/structure/` | 모듈별 설명 HTML (외부 독자: 알고리즘, 구조 선택 근거 실험, 버린 대안) |
| `docs/design/NN-<module>.md` | 모듈별 설계 문서 (계약 권위, 구현 에이전트용: 계약·알고리즘·테스트·구현 단계) |
| `docs/design/infra/` | 파이프라인 모듈이 아닌 인프라 설계 (CPG 기질, provenance, 실험 레지스트리, self-evolution, EGV 하네스) |
| `docs/development/` | 개발 규칙, `work-items/`, `experiments/`, `analysis-targets/`, `process/`(개발 절차 설계) |
| `docs/references/` | 외부 참고(Co-RedTeam), VulnPy 정답지 설계, Stage 2 참고 자료(`stage2-legacy/`) |

## 문서 작성 규칙

- 모듈마다 설계 문서 하나와 구조 페이지 하나가 같은 ID(`NN-<slug>`)로 있다. 모듈 목록과 설계 문서 템플릿(12절)은
  [`docs/design/README.md`](../design/README.md)가 정한다.
- 설계 문서는 구현 에이전트가 다른 맥락 없이 구현할 수 있을 만큼 구체적이어야 한다. 구현 단계도 설계 문서 안에
  Task spec 형식으로 둔다(별도 계획 디렉터리 없음).
- 구조 페이지는 프로젝트 밖 사람에게 모듈을 설명한다. 무엇을 하는지, 알고리즘, 어떤 실험·결정이 이 구조를 낳았는지,
  버린 대안, 현재 상태를 쓰고, 계약 세부는 설계 문서 절로 링크한다. 각 모듈 페이지는 `modules.json`의
  `design_doc`으로 설계 문서에 연결된다.
- **제자리 수정.** 이미 적힌 내용이 바뀌면 그 문장을 고치고, 없던 내용이면 맞는 절에 추가한다. `## Amendment`
  절, 대체됐지만 남겨 둔 문단, 날짜별 변경 서술을 쓰지 않는다. 역사는 git 이력·커밋 메시지·work item·실험 유닛·
  `PITFALLS.md`가 보존한다.
- 공유 타입은 소유 모듈의 설계 문서에서만 정의하고 다른 모듈은 링크한다.
- 계약과 설명을 여러 문서에 그대로 중복하지 않는다.
- 내부 구현 변경으로 문서 설명이 부정확해지지 않으면 문서 변경을 생략한다.

구조 문서 원본은 `docs/structure/src/`의 모듈 조각, 공통 theme과 `modules.json`이고,
`python3 scripts/build_structure_docs.py`가 모듈 HTML과 통합 `docs/structure/index.html`을 생성한다.
`--check`와 `tests/scripts/test_build_structure_docs.py`가 최신 상태, link/anchor, 설계 문서 연결을 검증한다.
생성 HTML을 직접 편집하지 않는다. 설계가 바뀌면 같은 변경에서 해당 모듈의 설계 문서와 구조 페이지를 함께 갱신한다.

## 문서 변경 규칙

- 새 모듈은 기존 모든 모듈의 범위 밖 기능일 때만 만든다. 애매하면 가장 가까운 기존 모듈을 넓힌다.
  새 모듈은 `docs/design/README.md` 표와 `modules.json`에 함께 추가한다.
- `docs/Agent_Workflow_통합_명세서.md`와 `docs/현재_구현_상태.md`는 관련 부분만 확인하고 실제 달라지는
  주장만 갱신한다. 변경 없음 기록을 남기지 않는다.
- work item이 필요한 경우 두 living document에 미치는 실제 변경 또는 그대로 정확한 이유를 간결하게 적는다.
- 대체된 설계는 보관 폴더로 옮기지 않고 삭제한다. 역사는 git 이력이 보존한다. 재사용 가치가 있는 옛
  계약만 `docs/references/`에 읽기 전용 참고 자료로 둔다.
- 2026-11-17 리셋 이전 제품의 문서·기록은 정리에서 삭제되었고 백업 브랜치
  `feat/working-security-graph-phase0`에 있다 (AGENTS.md "Repository reset exception").

## 설계 review cycle

반복 설계 검토에서는 해당 모듈 설계 문서를 계속 수정한다.

- 각 cycle의 reviewer, verdict, 핵심 finding과 수락·기각 판정은 work item(또는 커밋 메시지)에 기록한다.
  설계 문서 본문에는 남기지 않는다.
- 다음 cycle은 이전 수정을 반영한 문서 전체를 다시 검토한다.
- 이전 verdict를 현재 문서의 승인으로 재사용하지 않는다.
- 최종 승인 요청 전 모든 수락된 feedback을 목표 설계, 경계, 계약, 구현 순서, test와 완료 기준에
  통합한다.
- 본문에 충돌하는 과거안이나 cycle별 임시 규칙을 남기지 않는다.
