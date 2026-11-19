# Stage 2 (동적 확정) 참고 자료 — 현행 계약 아님

현재 설계에서 Stage 2는 **코어 밖 선택 확장**이며 실행 계약은 아직 정의되지 않았다
([static-domain-analysis §12](../../design/README.md)). 이 디렉터리는
리셋(2026-11-17) 전 Stage II 구현에서, 새 Stage 2를 설계할 때 재사용할 가치가 있는 계약만 보존한
**읽기 전용 참고 자료**다. 여기 문서의 경로·모듈 이름은 옛 제품 기준이며 지금 저장소에는 없다.
옛 문서 사이의 링크 중 삭제된 대상은 텍스트로만 남겼다.

| 자료 | 무엇을 참고하나 |
|---|---|
| [confirmation-oracle/detailed-spec.md](confirmation-oracle/detailed-spec.md) | 확정 오라클 계약, 판정 분류 |
| [heldout-dynamic-verification/detailed-spec.md](heldout-dynamic-verification/detailed-spec.md) | 동적 판정 3분류 `CONFIRMED`/`REFUTED`/`UNOBSERVABLE`, 방법 적용 가능성 |
| [runtime-poc/](runtime-poc/README.md) | 도커 샌드박스·이미지 런타임, host admission, 런타임 에이전트 루프·critique, 증거·판정 |
| [agents/](agents/README.md) | 반복 확정 루프 네 에이전트(Planner·Validation·Execution·Evaluation)의 역할·입출력 계약 설명 |
| `schemas/iast-event-v1.schema.json`, `schemas/confirmation-verdict-v1.schema.json` | IAST 이벤트·확정 판정 형식 |
| `ociast.js` | Node용 IAST sink 훅 예시 (`results/js-dispatch-e2e-20261109-r1/`에서 복사) |

**구현 코드:** 옛 `src/agent_workflow/stage_ii/`(71개)와 `tests/stage_ii/`(90개)는 백업 브랜치
`feat/working-security-graph-phase0`에 있다 (`git show feat/working-security-graph-phase0:src/agent_workflow/stage_ii/...`).
동적 실험 결과(VulnPy runtime-capability, DVNA·PyGoat agent-judge 등)는 `docs/development/experiments/units/`에 기록되어 있다.
