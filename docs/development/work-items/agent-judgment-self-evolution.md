# Agent-Judgment Confirmation + LLM-Wiki Self-Evolution

## State

- Risk: HIGH (Stage II 확정 권위 재배치, 신규 public 계약, 제품 데이터(④ recipe) 쓰기 제안 경로)
- Status: **Part A+B `IMPLEMENTED`** (Part A judge 게이트 `bdb4b27c`, Part B self_evolution `418b4bc3`; 둘 다 독립 Codex 리뷰 **C/H=0**; held-out tamper-evidence 6R). applier 비활성(§10-8).
- Specification: [agent-judgment-self-evolution](../../design/infra/self-evolution.md) (domain `platform`, 근거 명세 §1.1)
- Basis: 2026-11-14 owner 재결정(확정 = agent-judgment 중심·그래프가 FP 관리 — 2026-11-15 owner 명확화로 대체: FP는 동적 실험, 그래프는 컨텍스트, ② DORMANT, self-evolution = LLM Wiki)

## Goal and non-goals

Goal: (A) Evaluation judge가 4-verdict를 발급하되, 모든 verdict가 (후보·attempt·클래스·관측 효과)를 신뢰 저장소의 등급 사실
(`OBSERVED/CONFIRMED`, 전 verdict)에 결속하는 구조화 근거를 갖고 결정론 게이트·Critique를 통과해야만 성립하게 한다(`JudgedFinalVerdictV1`,
additive). CONFIRMED는 OBSERVED flow 경로 + 주입·sink 인과 결속, UNOBSERVABLE은 호스트 class-policy 근거(judge 링크 유효성 무관) 또는 유효 `NO_CHANNEL_AT_SINK`. 유효 등급 링크 0 ∧ class-policy 근거 없음이면 verdict 대신 판정 없음(`NO_GROUNDED_BASIS`). ② 오라클은 기본 비호출, 켜면 corroboration 신호만. (B) Consolidator가 dev 계보 궤적·dev-허용 Wiki 뷰에서 교훈을
`agent_proposed` 제안으로 격리 생성하고, 결정론 게이트(직결 근거·dev 회귀·미측정 보류) + owner 승인 머지(diff 결속·재검증)로만
승격한다. held-out은 origin·계보·첫 접근 전 사전등록 manifest로 동결, `ever_dev` 대상의 held-out 재편입 영구 금지.

Non-goals: ②①④⑤ 코드·명세 수정, 레거시 V1/V2 경로 변경, 활성 라벨 전환(D-10 DEFERRED), 벡터 DB, 런타임 prompt retrieval(D-7).

## Acceptance criteria

- 명세 §9 T-A1~A37, T-B1~B28 green(오프라인, provider 0), 정적 경계 테스트(T-A17·T-B12·T-B14) green.
- 게이트 단조성·우선순위(T-A10), class-policy 근거 유효 시 unobservable 클래스 REFUTED → UNOBSERVABLE(T-A8)·무효 시 판정 없음(T-A36),
  결속 위조 거부(T-A24~26), 미등급 bridge 경로·무관 효과·source 미도달 CONFIRMED 거부(T-A30~34), 무근거 INCONCLUSIVE·무근거 하향 미발급 → `NO_GROUNDED_BASIS`(T-A27·A35·A37), unobservable 클래스의 judge UNOBSERVABLE은 미등급 링크여도 발급·`escalate`(T-A37(iii)).
- held-out 재표기·이동·계보·오염 입력 시 Consolidator 호출 0(T-B2·B15~B20), dev 노출 대상 재-held-out 차단(T-B16·B28),
  사후 manifest 사전등록 불인정(T-B27). 승격 diff 불일치 머지 차단(T-B25).
- 레거시 V2/V3·② 테스트 회귀 green, `git diff --check`·structure·registry `--check` 통과.

## Verification

이 Task(명세 수정): `git diff --check` clean, 명세 내부 상대 링크 해석 확인. 코드·테스트 없음.
구현 단계 증거는 `docs/development/checkpoint-log.md`에 기록하고 여기엔 SHA만 남긴다.

Part A 구현(`309ead32`·`211e2ad0`·`24c59629`·`acb31699`·`f7e183be`): `tests/stage_ii/agent_judgment` 172 passed(T-A1~A37, T-A17·T-A18),
②·①·④·⑤·Stage II V2/V3 회귀 green(사전 실패 4건 외). ① 경계: sanctioned 소비자 allowlist 1건 추가(코디네이터 승인), 발급 가드 불변.
상세는 checkpoint-log 2026-11-14 Agent-Judgment Part A 항목.

Part B 구현(`c29e5599`·`1de5d2cd`·`df9ef604`, `src/agent_workflow/self_evolution/`): `tests/self_evolution` 201 passed(T-B1~B28,
정적 경계 T-B12·T-B14, 오프라인·provider 0). held-out 재표기·이동·계보·오염 → Consolidator 호출 0, `ever_dev` 재-held-out →
`PARTITION_DEV_REENTRY`/`HELDOUT:TARGET_EVER_DEV`, 사후 manifest → `NOT_PREREGISTERED`, 승격 diff 불일치 → `PROMOTION_MISMATCH`.
applier는 `PROMOTION_WRITE_ENABLED=False`로 git checkout 쓰기 거부(`WIKI:APPLIER_DISABLED`), ⑤ 회귀 어댑터 미연결 → RECIPE_PATCH는
`HELD`(`UnavailableRegression`). `target-partition.json`은 빈 allowlist(대상 등록은 owner). ①·②·④·⑤·Part A·Stage II 회귀 4230 passed,
실패 5건은 base `588bf038`에서 동일 재현(pre-existing). ① 경계: sanctioned 라벨 소비자 allowlist·census 제외 각 1건
(`self_evolution/contracts.py`, 코디네이터 승인), 발급 가드 불변.

## Review disposition

독립 Codex 설계 리뷰(r1, `8ab6051c`) — 전 항목 ACCEPTED, r2(`307ead1a`)에서 명세 계약으로 반영.
- C1 judge 근거 과소 → §5.1 `JudgeEvidenceLinkV1`, §6.3 B-규칙·E3(모든 verdict 근거, 자유서술 비입력).
- H1 증거 결속 → §6.2 `GraphFactRecordV1`·issuance_path, S-A8, T-A24~26.
- H2 dev/held-out 식별 → §5.9 origin·tree digest·계보·불변 이력·`ever_heldout`, T-B15~B18.
- H3 스냅샷 역류 → §5.5 dev-허용 뷰·전체 입력 오염 검사, S-B9, T-B19·B20.
- H4 승격 무결성 → §5.8 `PromotionBindingV1`·머지 재검증·head 승인·applier 격리, S-B10, T-B25·B26.
- H5 NARROWING/poisoning → §5.6 직결 근거·반례, §6.7 dev 회귀·`HELD`, T-B6·B21~B23.
- H6 held-out 동결 → §5.10 `heldout-eval-manifest-v1`, T-B27.
- M(a) 우선순위 충돌 → §6.3 전 규칙 평가 + 우선순위(R0 우선, r3에서 class-policy 근거 요구로 보강). M(b) → §5.6 NEW_RECIPE 고정 형식, §6.7 sanitizer=ADVISORY.

Codex 재리뷰(r2, `307ead1a`) — Critical 1·High 4 전 항목 ACCEPTED, r3에서 반영. 재리뷰 대기.
- C1 flow 연결성·인과 미요구 → §5.1 `path_refs`(OBSERVED `FLOW_EDGE` 연쇄)·`injection_ref`(호스트 주입 토큰)·locus 결속·`INPUT_REACHED`, §6.3 P1·B-C, S-A9, T-A30~34.
- H1 근거 없는 UNOBSERVABLE → §6.2 `CLASS_POLICY` 호스트 레코드, §6.3 G0b(무효면 `BOUNDARY_FAILURE`)·`host_basis_refs`·`JUDGE_BASIS_INVALID`, T-A8 교정·T-A36.
- H2 미등급 INCONCLUSIVE → §6.2·§6.3 E2 전 verdict 적용(B-I 포함), T-A35.
- H3 seal 직전 사전등록 → §5.10 manifest commit < 첫 접근·`launch_commit`, 독립 `HM-<id>.disclosure.jsonl`, T-B27.
- H4 dev 노출 corpus 재-held-out → §5.9 `ever_dev`(이력 재계산·별칭·파생 전파)·`PARTITION_DEV_REENTRY`·`HELDOUT:TARGET_EVER_DEV`, T-B16·B28.

Codex 재리뷰(r3, `c9102e91`) — C1·H1·H3·H4 해소 확인, 잔존 High 1 ACCEPTED, r4에서 반영. 재리뷰 대기.
- H 무근거 verdict(r3 우선순위 3·4가 미등급만 인용한 INCONCLUSIVE·하향을 발급) → §6.3 GB 발급 전제(유효 등급 링크 ≥1, 또는
  `UNOBSERVABLE` 한정 class-policy 레코드)·우선순위 3 `BOUNDARY_FAILURE`/`NO_GROUNDED_BASIS`(verdict 축 아님, loop·감사·Part B 비소비),
  §5.3 review 코드 `INCONCLUSIVE_UNGROUNDED` 폐기, S-A1·§6.5·§8, T-A35 교정·T-A27/A3/A10/A16 갱신·T-A37 신설·§9 fixture 전제.

Codex 재리뷰(r4, `90db630c`) — C/H 0, Medium 1 ACCEPTED, r5에서 반영. 재리뷰 대기.
- M UNOBSERVABLE 정합(유효 unobservable `CLASS_POLICY`가 GB (b)·B-U를 충족하는데 judge `UNOBSERVABLE` + 미등급 링크가 우선순위 3
  `NO_GROUNDED_BASIS`로 종결) → §6.3 우선순위 2를 judge `UNOBSERVABLE`까지 대칭 확장(class-policy 근거로 `UNOBSERVABLE` 발급,
  `host_basis_refs`=G0b, `escalate`, G1~C4 실패 시 `JUDGE_BASIS_INVALID`→`NEEDS_REVIEW`; 그 결과 같은 클래스의 부분 결함 링크도
  `INCONCLUSIVE` 하향 대신 `UNOBSERVABLE`), 우선순위 3·6·GB 정밀화, §2·§5.2·§5.3·§5.4·§6.5·S-A1·S-A7·§8 정합, T-A37(iii) 교정·(vi) 대조 신설.

Part B 구현 Codex 리뷰 — High 전 항목 ACCEPTED, fail-closed로 반영: 1차 `6d8cd51b`(held-out 무결성·뷰·ADVISORY), 2차
`3d7418a3`(ref 간 held-out 기록 변조), 3차 `6b5e4d5f`(다른 ref의 dev 노출 → `ever_dev`), 4차(rename 우회: 고정 경로 검색이 `git mv`된
partition의 dev 커밋을 놓침) → `GitPort.content_versions` 경로 독립 검색(모든 ref·reflog·커밋·경로의 partition-shaped 블롭, 머지 각
parent diff, 마커 이스케이프 철자 포함, 파싱불가·모호 = unresolved → `ever_dev`), 회귀 `tests/self_evolution` `test_r4_*`(실 git).
5차: (H1 git replace 우회) 모든 git 프로세스 `--no-replace-objects`+`GIT_NO_REPLACE_OBJECTS=1`+`GIT_GRAFT_FILE`=빈 파일(원본 커밋을
읽음), `GitPort.graph_overlays`(refs/replace·info/grafts·shallow) 존재 = unresolved; (H2 거짓양성) partition-shaped = 스키마 검증
통과 또는 JSON 객체 스트림의 최상위 `"schema":"target-partition-v1"` 선언(절단·JSONL·후행 데이터 허용) — 마커 언급 JSONL은 비해당.
실 저장소 refs_unresolved=False. 회귀 `test_r5_*`.
6차(5차 lexical walk가 낳은 H1 손상 첫 줄 뒤 dev 미탐지·H2 canonical 미포함 캐시 → 설계 단순화): partition 판별 = production
로더(`load_model(TargetPartitionV1)`)로 블롭 전체, 또는 JSONL 스트림(모든 비공백 줄이 `{`로 시작)이면 줄별 파싱 성공 여부뿐;
실패 = partition 아님·무시(unresolved 아님). lexical walk·"손상→unresolved"·canonical 분기 삭제, 분류는 바이트만의 함수(경로 무관).
근거: `ever_dev` = 시스템이 유효하게 dev로 분류한 적이 있나 — 유효 분류는 유효 partition 커밋으로 모든 ref·reflog·경로·커밋에 남아
전수 파싱으로 탐지(`--no-replace-objects`/graft 무력화·`graph_overlays` fail-closed 유지); 손상 블롭은 어떤 로더도 honor한 적이
없어 분류가 아님. 유효 블롭 제거는 force-rewrite+reflog expire+gc = 아래 잔여. 회귀 `test_r6_*`(손상 줄 뒤 JSONL dev 탐지, 유효 dev
커밋 후 손상 덮어쓰기 탐지, 같은 바이트 두 경로 동일 분류, 언급·우연 JSONL·Markdown·손상 파일 거짓양성 0), r3/r4/r5 손상→unresolved
단정은 "무시·held-out 통과"로 갱신. 실 저장소 refs_unresolved=False.
잔여(git-local 한계, 로드맵): 검출 가능한 git-content 조작(삭제·위조·다른 ref·rename/copy·evil-merge·reflog·replace/graft)은 닫힘. 모든 ref·reflog에서 dev 커밋
자체를 지우는 전체 이력 force-rewrite(+gc)는 저장소 내부에서 검출 불가 → §5.7 "manifest·disclosure·partition은 사람 커밋으로만
변경" 신뢰경계 + 브랜치 보호(§5.8-3)로 커버. 두 living 문서: 공개 계약 불변(§5.9 `ever_dev` 의미 그대로, 검색 범위만 확장) — 아래 제안 유지.

## Living-document delta (제안 — 코디네이터 반영, 이 Task에서 두 문서·PITFALLS는 수정하지 않음)

`docs/Agent_Workflow_통합_명세서.md` §2 표에 행 추가:
> | Agent-Judgment 확정 + LLM-Wiki Self-Evolution | `SPEC_DRAFT` r5 (코드 0, Codex 재리뷰 대기, D-10 DEFERRED) | 상세 설계 (removed: `superpowers/specs/platform/Agent_Judgment_Self_Evolution/agent-judgment-self-evolution.md`) | — |

§2.1 표에 행 추가: 책임 = "judge 4-verdict + 등급 사실 결속 구조화 근거 게이트(② DORMANT corroboration) / Consolidator→`agent_proposed`
Wiki 제안→owner 승인 머지(diff 결속) 승격, origin·계보 기반 held-out 동결". 순서 = "선행 ①②④⑤·Registry(머지됨), 후행 Phase 2 WI(02/05/06/09)".
§1.4는 구현·D-10 전까지 변경 없음(활성 경로 불변). 변경 시 #3에 "judge 판정은 구조화 그래프 근거 게이트 통과 시에만" 추가 제안.

`docs/현재_구현_상태.md` §5.8 표에 행 추가:
> | Agent-Judgment + Self-Evolution | `SPEC_DRAFT` r5 | 코드 0. 활성 라벨은 여전히 V2(agent assessment + 인증 관측 + Critique). ② DORMANT 명문화, 사실 결속·Wiki 제안 격리·held-out 식별/manifest 계약 명세 |

`PITFALLS.md`(D-4, 코디네이터 소유): 확정-1·4·5, 정적발견-3, 증거등급-1·2, 역할분할-3 본문에 "(② DORMANT 경로 한정)" 주석, 확정 섹션 끝에
확정-7 "활성 확정 권위는 구조화 그래프 근거 judge; 호스트 게이트는 하향만" 추가(번호·앵커 불변).
