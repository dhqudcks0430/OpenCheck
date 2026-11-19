# repo-restructure: 공개용 저장소 정리 (2026-11-17)

- 상태: VERIFIED (phase 1 + phase 2)
- 위험도: high (대량 삭제·문서 권위 위치 변경·AGENTS.md 규칙 변경)
- 브랜치: `chore/repo-restructure` (from `feat/pipeline-reset` `c56e714d`)
- 상세 설계: 없음 — 제품 계약 변경 없음. 결정은 소유자 승인(2026-11-17), 근거는 커밋 메시지.

## 목표

리셋 이후에도 남아 있던 옛 제품의 코드·문서·기록을 지우고, CoRedteam-CTF를 참고한 구조로 정리해
GitHub에 올릴 수 있는 저장소로 만든다.

## 비목표

- 파이프라인 동작·계약 변경 (phase 1은 코드 동작을 바꾸지 않는다)
- 결정론 drift 파일(`grader`/`critique`/`reject_validator`/`taint_adapter` 등급 도출) 삭제 — 에이전트 교체 단위에서
- src 이동과 패키지 이름 변경(`opencheck` → `opencheck`) — phase 2, 진행 중인 static_domain 작업이 반영된 뒤

## 소유자 결정

1. 옛 제품 이력(work item·review pack·feedback·checkpoint log) 삭제 + AGENTS.md 리셋 예외 조항
2. `results/` 원본 데이터 추적 해제 + 요약만 유지
3. src 전체 재구성은 2단계로
4. Stage 2는 B안: `docs/references/stage2-legacy/`에 재사용할 계약만 보존

## 수용 기준

- 남은 src·evaluation 모듈 전부 import 성공
- 전체 pytest 결과가 정리 전 기준선과 같음 (기준선의 실패 1개 = `tests/arch` cpg_substrate 허용 목록, 기존 결함)
- `build_structure_docs.py --check`, `build_experiment_registry.py --check` 통과, 문서 링크 검사 통과
- `docs/superpowers/` 없음. 명세는 `docs/specs/<component>/`, 계획은 `docs/plans/<component>/`

## Living specification 영향

- `docs/Agent_Workflow_통합_명세서.md`: 계약 위치를 `docs/specs/`로 바꿈, 삭제된 문서 링크는 텍스트로 남김, 안내 한 줄 추가
- `docs/현재_구현_상태.md`: 삭제된 문서 링크는 텍스트로 남김, 안내 한 줄 추가. 구현 사실은 바뀌지 않음

## 검증 증빙

phase 1 커밋: `88c6145d`(죽은 코드), `e2ea0074`(문서 재배치), `0671f7f9`(results 추적 해제),
`5efbfce3`(README·패키징), 병합 `0408de83` + `bedd44e5`(upstream d6a27cb9의 옛 경로 정리).
병합 후: 모듈 100개 import 성공, structure·registry `--check` 통과, pytest 1385 passed / 1 failed(기준선과 같은
`tests/arch` 실패). 새 clone(원본 데이터 없음, 7.8MB)에서 registry validate·structure check 통과, pytest가 로컬과 같음.

phase 2: `src/opencheck/{agents,core(+legacy),graph(+cpg,schema),threat_models,playbooks,memory,contracts}`,
`evaluation/{scoring,harnesses}`, tests는 src 배치를 따름. 경로 변경으로 조용히 무력화된 경계 검사 4건
(provenance wiring·star-import, cpg 동적 실행 금지·policy 방향, memory applier 도달성, 권한 경로 literal)을 새 이름으로
복구하고 심어 둔 위반으로 확인. pytest 1386 passed / 0 failed(기준선 실패 해소), 실 Joern opt-in 181 passed.

## Review disposition

- 검토 범위: 삭제 목록을 소유자가 검토함 (파이프라인 설명 + 삭제 근거 표, 2026-11-17)
- 남은 위험: `feat/pipeline-reset`이 같은 문서를 옛 경로에서 계속 수정 중. 병합 때 rename 감지가 처리하지만, 병합 뒤
  `docs/superpowers` 경로가 다시 생겼는지 확인해야 함
