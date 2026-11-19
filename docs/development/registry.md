# Development Work Registry

| Work ID | Title | Risk | State | Review disposition | Living-spec evidence |
| --- | --- | --- | --- | --- | --- |
| agent-autonomy-thin-design | 에이전트 자율 재설계(하네스 중심, 최소 호스트) 설계 | high | VERIFIED (설계, 게이트 1 r1~r3 처분, C/H 0) | work item 참조 | [work item](work-items/agent-autonomy-thin-design.md) |
| multiturn-analysis | 단계 ③ 멀티턴 Analysis 루프 (01-T1·04-T3/T4·06 T06-4·07 T07-6·08-T2) | high | VERIFIED (오프라인 통과, 리뷰 r1·r2 처분, C/H 0) | work item 참조 | [work item](work-items/multiturn-analysis.md) |
| footprint-graph | 단계 ② 족적 그래프 스키마·요약 | medium | VERIFIED (오프라인 1841 통과, 리뷰 H2 처분) | work item 참조 | [work item](work-items/footprint-graph.md) |
| refine-loop | 단계 ① Critique↔Analysis REFINE 왕복 | high | IMPLEMENTED (오프라인 1791 통과, 리뷰 r1~r7 처분, r8 소유자 중단, 과잉 클린룸 코드 삭제) | work item 참조 | [work item](work-items/refine-loop.md) |
| module-design-docs | 모듈별 설계 문서 + 설명용 구조 페이지 체계 | high | VERIFIED (r1~r5, 단계 ① 잔여는 구현에서) | work item 참조 | [work item](work-items/module-design-docs.md) |
| repo-restructure | 공개용 저장소 정리 (CoRedteam식 구조) | high | VERIFIED (phase 1 + 2) | 소유자 삭제 목록 검토 | [work item](work-items/repo-restructure.md) |
| static-domain-analysis | Static Domain Analysis (L0–L4, agent-centric) | high | SPECIFIED (M1 구현 진행 중, 단위별 커밋) | work item 참조 | [work item](work-items/static-domain-analysis.md) |
| threat-model-two-layer | 위협모델 recipe·target policy (v1) | high | owner-RESOLVED | work item 참조 | [work item](work-items/threat-model-two-layer.md) |
| wi-10-joern-substrate | Joern CPG substrate | high | IMPLEMENTED (재리뷰 대기) | work item 참조 | [work item](work-items/wi-10-joern-substrate.md) |
| provenance-type-system | 근거 출처 enum·발급 권한 | high | owner-RESOLVED | work item 참조 | [work item](work-items/provenance-type-system.md) |
| evidence-graded-verification | EGV 실험 하네스 | high | dev gate FAIL (held-out 미실행) | work item 참조 | [work item](work-items/evidence-graded-verification.md) |
| answer-key-scoring | VulnPy 정답지 채점기 | medium | complete | work item 참조 | [work item](work-items/answer-key-scoring.md) |
| experiment-registry | 실험 유닛 + 생성 인덱스 | high | IMPLEMENTED_PENDING_REVIEW | work item 참조 | [work item](work-items/experiment-registry.md) |
| agent-judgment-self-evolution | LLM-Wiki self-evolution (Part B 현행) | high | Part A+B IMPLEMENTED (Part A 코드는 리셋에서 삭제) | work item 참조 | [work item](work-items/agent-judgment-self-evolution.md) |
| vulnpy-ground-truth-rewrite | VulnPy source-path 정답지 V3 | — | complete | work item 참조 | [work item](work-items/vulnpy-ground-truth-rewrite.md) |
| codex-claude-review-gate | Codex–Claude 독립 리뷰 게이트 (역사) | high | DONE | work item 참조 | [work item](work-items/codex-claude-review-gate.md) |
| external-claude-review-workflow-retirement | 기본 외부 Claude 리뷰 workflow 폐기 | high | VERIFIED | Codex direct diff review; external call 0 | 실행 wrapper·prompt·templates·active policy 제거, 과거 records 보존; living specs와 I-10 future gates 갱신; focused 8 passed·full 1864 passed, 2 skipped |
| opencheck-cross-model-workflow | 명시적 Claude 설계·Codex 구현·Claude 검토 workflow | high | DONE | Codex conformance review: material concern 없음; live smoke NOT RUN | [`docs/development/work-items/opencheck-cross-model-workflow.md`](work-items/opencheck-cross-model-workflow.md); focused 14 passed·full 2046 passed, 2 skipped·skill valid·active `cc` 없음·external request 0 |

2026-11-17 저장소 정리에서 리셋 이전 제품의 work item 행은 삭제되었다 (백업 브랜치 `feat/working-security-graph-phase0`).
