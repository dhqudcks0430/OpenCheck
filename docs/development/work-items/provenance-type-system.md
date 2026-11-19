# Provenance Type System

## State

- Risk: HIGH (신규 public 계약, 발급 권한 경계)
- Status: `owner-RESOLVED` (결정잠금 2026-11-13 §1: B4=옵션 A, B1·B2=DEFERRED, B3=`Provenance|None`) — Codex 재리뷰·구현 대기
- Specification: [provenance-type-system](../../design/infra/provenance.md)
- Review: 독립 Codex(read-only) 필수 — 구현 전 spec 리뷰 1회, 구현 후 diff 리뷰 1회

## Goal and non-goals

Goal: `Provenance` 4등급 enum + `PROVENANCE_AUTHORITY` + 비권한 발급 거부 계약을 leaf 모듈
`src/agent_workflow/graph_schema/provenance.py`에 도입한다 (agent ≠ evidence, `CONFIRMED`는 오라클만).

Non-goals: 기존 persisted 어휘 재작성·수렴, 노드 kind(`CODE_EVIDENCE`) 변경, 생산자 연결, 오라클·Stage II·위협모델(②③④),
import-linter 도입, 등급 간 신뢰 순서 정의.

## Findings that change the backlog

- `"agent_proposed"`/`"confirmed"`/`AGENT_PROPOSED` 리터럴은 `src/agent_workflow`에 0건. 28개 grep 사이트는 K(노드 kind) 13 /
  X(gap·obligation·상태) 9 / G-인접·파생 6 이며(`CODE_EVIDENCE` 21행 중 노드 kind 13, gap/obligation 파생 8) literal 치환 가능 0건
  → 정책은 "투영 + 보존". census 테스트는 신규 `graph_schema/` 제외 범위로 고정.
- DECISION ①(a): `CODE_EVIDENCE`는 **흡수하지 않는다**(노드 kind 축, 등급과 직교) — 해소됨.
- DECISION ①(b): `graph_schema/` leaf 패키지, WI-06에서 `graph/schema/`로 이동 + 재-export 쉼 1릴리스.
- **owner-RESOLVED (결정잠금 2026-11-13 §1):** **B4 = 옵션 A**(모듈 비공개 capability + 공개 생성자 없음 + 소비자 allowlist AST 테스트; 필드 검사만으로는 위조 방지 불가함을 인지, import-그래프 규율로 충분). **B1·B2 = DEFERRED 유지**(기존 어휘 등급 대응·수렴·발급 주체 확장은 신뢰정책·해시/CHECK 변경이라 후속; ① Phase 1은 안전투영 2개만, 동작변화 0). Phase 2(생산자 연결·수렴)·오라클 ②는 B4=A 위에서 재개.
- **B3 = `Provenance | None`**(5번째 멤버 아님; Phase 1 허용) — 결정됨.

## Acceptance criteria

- spec §11 시나리오 1-13 구현·통과; 권한 행렬 16조합 전수.
- 비권한 주체 발급 거부 및 위조(spoof) stamp 거부(§11-12), 문자열→enum 치환 시 직렬화/해시 바이트 동일.
- 기존 모듈 변경 0(투영 함수는 신규 모듈에만), 영향 영역 회귀 green.
- `graph_schema`가 `agent_workflow.*`를 import하지 않음(AST 테스트).

## Verification plan

`pytest tests/graph_schema tests/evidence_graph tests/broker tests/stage_i -p no:cacheprovider --basetemp /var/tmp/...`,
전체 스위트는 알려진 49개 사전 실패 외 신규 실패 0, `python3 scripts/build_structure_docs.py --check`, `git diff --check`.
Evidence는 구현 시 `docs/development/checkpoint-log.md`에 기록하고 여기에는 SHA만 남긴다.

## Living-document delta (제안 — 코디네이터가 일괄 반영, 이 Task에서 두 문서는 수정하지 않음)

`docs/Agent_Workflow_통합_명세서.md` (개발 단위 목록/순서 섹션에 추가):
> **Provenance Type System** — 증거 등급(`OBSERVED/INFERRED/AGENT_PROPOSED/CONFIRMED`) enum과 등급별 발급 권한 계약.
> 구현 상태: spec `owner-RESOLVED`(결정잠금 §1), 재리뷰·구현 대기. 상세: `docs/specs/provenance/provenance-type-system.md`.
> 선행 없음, 후행: confirmation_oracle → Stage II schema. 노드 kind 축(`CODE_EVIDENCE`)과 등급 축은 분리하며 `CODE_EVIDENCE`는 흡수하지 않는다.

`docs/현재_구현_상태.md` (상태 표에 한 행):
> | Provenance Type System | `owner-RESOLVED` | 코드 0. 28개 문자열 사이트 분류 완료(K 13/X 9/G 6; 치환 0·투영 2·보존 26). owner 결정(잠금 §1): B4=옵션 A(capability+allowlist), B1·B2=DEFERRED(후속), B3=`Provenance|None`. 재리뷰·구현 대기. |

구현 완료 시 위 두 행을 `IMPLEMENTED_VERIFIED`와 검증 요약 한 문장으로 갱신한다.

## Effect on living specifications

두 문서 모두 위 delta로 갱신 필요(현재는 이 unit을 언급하지 않아 stale이 아니라 *누락*). 이 Task는 문서 수정 권한이 없으므로
코디네이터가 반영하고, 반영 전에는 구현 commit을 만들지 않는다.
