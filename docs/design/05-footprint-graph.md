# 05-footprint-graph — 족적 기록과 세션 기억

> 핵심 원칙: OpenCheck는 **에이전트 중심**이고 결정론 분석기가 아니다. 족적 그래프의 노드·엣지는 전부 Analysis 에이전트가 남긴
> 자기 기록이고, 세션 기억은 에이전트가 실제로 받은 입력과 낸 응답의 누적이다. 이 모듈의 코드는 그 기록을 **받아 적고, 넘칠 때 요약할**
> 뿐, 어떤 노드가 위험한지·어떤 흐름이 진짜인지·언제 탐색을 멈출지 판단하지 않는다. 그래프는 기억이지 근거가 아니다.
> "그래프가 FP를 정한다"는 계약 밖이다.

## 1. 목적과 책임

이 모듈은 에이전트 세션의 **작업 메모리** 중 두 가지를 소유한다.

1. **세션 기억의 압축 규칙.** 한 세션의 항목(08 `SessionV1`)은 그대로 쌓이고(결정사항 §2.4 "기억은 세션 누적이다"), 다음 프롬프트가 컨텍스트에
   들어가지 않을 때만 새 묶음을 뺀 항목이 요약 한 항목으로 바뀐다(08 §4.5 2단계). 이 모듈은 그 규칙 하나와 역할별 요약 재료를 정하고,
   Analysis·REFINE 세션의 요약 본문 `session_summary`와 압축 뒤 에이전트에게 알리는 공유 harness 문단(§4.6)을 소유한다.
2. **족적 그래프(`FootprintGraphV1`).** Analysis 에이전트가 탐색하며 자기 턴의 `nodes`·`edges`·`settle`로 남긴 기록을 세션(`a-<unit_id>`)마다
   받아 적는다. 그래프는 빈 채로 시작하고(호스트가 시드 노드를 만들지 않는다), 쓰임은 하나다: 넘칠 때의 **압축 재료**. 후보의 source→sink
   연결은 에이전트가 낸 인용 사슬이고, 04가 그 구조와 인용만 검사한다 — 그래프에 그 노드·엣지가 있는지는 묻지 않는다(결정사항 §2.4).

- **에이전트가 판단하는 것**: 어떤 노드·엣지를 남길지, 노드의 kind와 note, 어떤 가지를 왜 닫을지(settle 이유), 압축 뒤 무엇을 다시 읽을지.
- **호스트가 집행하는 것**: 기록의 형식 검사(id·줄 범위·kind 고정·엣지 끝점), 상태 전이(`frontier`→`visited`→`settled`), provenance 도장,
  노드의 읽음 표시를 08 장부의 세션 노출과 맞추기, 결정론 요약과 캡.

## 2. 범위

**포함**
- 압축 규칙의 역할별 재료(§4.1), Analysis·REFINE 요약 본문 `session_summary`(§4.5).
- `NodeProposalV1`, `EdgeProposalV1`, `FootprintNodeV1`, `FootprintEdgeV1`, `SettleRecordV1`, `SettleReason`, `FootprintGraphV1`(세션 단위)과 연산
  `new_graph`·`add_proposals`·`mark_visited`·`settle`·`set_focus`, 기록 순서(§5 A).
- 노드 id 분해 `parse_node_id`(04가 후보 연결의 노드 id를 분해할 때 쓴다).
- `FrontierView`와 결정론 3부 요약 `summarize`(열린 일·경로·닫은 가지, 세 부분 모두 캡). 증거 역할의 충족은 계산하지 않는다.
- 공유 harness 문단 `## AFTER COMPACTION`(§4.6). `analysis.md`(REFINE 모드 포함)와 `critique.md`가 그대로 싣는다.

**제외**
- 세션 값(`SessionV1`·`EntryV1`), 러너 루프, 넘침 판정의 수식, 노출 키와 세션 id 철자: [08](08-budget-clean-room.md).
- Analysis 턴 종류·후보 필드(`EmitCandidateV1`, `gate`, `cited`)와 후보 연결 타입 `FootprintLinkV1 {source, sink, path, edges}`·`LinkEdgeV1`(코드 `core/discovery.py`),
  그 구조·인용 검사: [04](04-analysis-agent.md). 연결이 쓰는 노드 id 형식과 `EdgeRelation` 어휘는 이 모듈(§4.2)의 것이다.
- Critique의 역추적과 그 기록(판정 안의 `backtrace`), Critique 세션 요약 본문: [06](06-critique-refine.md). recon 요약 본문과 `recon.md`의 자기
  압축 문단: [03](03-recon-coverage.md). Orchestration 요약 본문: [07](07-orchestration.md).
- Joern/CPG 순회. 그래프는 발견 엔진이 아니다(§12 결정 3).

## 3. 현재 상태와 목표 간극

**구현됨 (`21a3d017`)** — `src/opencheck/core/footprint.py`(729줄), 테스트 `tests/core/test_footprint.py`(36개). 순수 함수만 있다.
- 스키마·상태 연산: `NodeProposalV1`/`EdgeProposalV1`, `FootprintNodeV1`/`FootprintEdgeV1`/`SettleRecordV1`/`FootprintGraphV1`(필드 `loop_id`, `entry_ids`,
  `nodes`, `edges`, `settled_log`, `current_focus`), `new_graph(loop_id, seeds, *, line_counts, served_keys)`, `add_proposals`, `mark_visited`, `settle`,
  `set_focus`, `FootprintError`와 §7 코드, `parse_node_id`.
- 요약: `frontier_view`, `summarize(graph, obligations_in, claim_kind)`(4부 요약, 캡 상수 6개, 역할 알림 표 `ROLE_KINDS`). ② 경로는 `entry_ids`에서
  `current_focus`까지의 BFS다. `agents/analysis.py`의 04 루프가 **탐색 턴마다** `# FOOTPRINT SUMMARY` 절로 프롬프트에 넣고(요약 노드 id의 경로를
  `charge_paths`로 과금), 역추적 전용 턴은 그 절 대신 `# BACKTRACE FOCUS` 절을 쓴다.
- 투영: `project_candidate(graph, support_path, support_extra)` → `ProjectionV1{witness_edges, loci}`(그래프 멤버십·읽음 검사).
- 병합: `merge_footprints` → `RunFootprintV1`, `JunctionV1`, `MergedNodeV1`(상한 `JUNCTION_MAX` = 50). 런 배선은 없고 테스트(`tests/agents/test_orchestrator.py`
  2곳 포함)만 부른다.
- 역추적: `BacktraceResultV1`과 `backtrace_not_run` — 04 루프가 EMIT 직후 호스트가 강제한 역추적 턴을 기록한다.
- 커버리지 투영: `evidence_view`, `NodeEvidenceV1`. 03 쪽 소비자는 없다(테스트만).
- 요약의 일부 문구(`(focus 없음)`, `(진입점과 연결 안 됨)`, 역할 알림 `… 아직 없음`)가 한국어다 — 영어 harness를 읽는 모델에게 가는 텍스트다.

**근거만 있음**: 요약 boundedness kill-test([`prototypes/footprint_summary_killtest.py`](prototypes/footprint_summary_killtest.py)). 프로토타입은 계약이 아니다.

**목표와의 간극** (결정사항 §2.4)
1. 세션 기억이 없다. 지금 탐색 턴은 이전 턴의 원문 대신 4부 요약만 받는다. 목표는 세션 전체를 그대로 누적하고, 넘칠 때만 요약으로 압축한다.
2. 호스트가 시드 노드를 만든다(`new_graph`의 `seeds`, `entry_ids`). 목표에서 recon의 시작점은 Analysis 접두부의 **데이터**이고 그래프는 비어서 시작한다.
3. 후보 근거가 그래프 투영(`project_candidate`)에 묶여 있다. 목표에서 후보 연결은 에이전트의 인용 사슬이고 04가 구조·인용만 본다. 투영·병합·접합점·
   호스트 강제 역추적·커버리지 투영은 쓰임이 없어진다.

**재사용·변경·삭제 (S1, 코드는 S1-08b — [08 §10](08-budget-clean-room.md))**

| 대상 | 처리 | 무엇이 바뀌나 |
|---|---|---|
| `NodeProposalV1`, `EdgeProposalV1`, `FootprintNodeV1`, `FootprintEdgeV1`, `SettleRecordV1`, `SettleReason`, `NodeKind`, `NodeStatus`, `EdgeRelation`, `FootprintError`, `parse_node_id` | 재사용 | 없음 |
| `FootprintGraphV1` | 변경 | `loop_id` → `session_id`, `entry_ids` 삭제(모델 검사에서 `entry_ids` 참조 제거) |
| `new_graph` | 변경 | `new_graph(session_id)` — 시드·`line_counts`·`served_keys` 인자 없음, 빈 그래프 |
| `add_proposals`, `mark_visited`, `settle`, `set_focus` | 재사용 | 없음. `served_keys`에는 08 `ledger.session_keys(session_id)`를 넘긴다 |
| `frontier_view`, `summarize` | 재사용 + 변경 | 압축 때만 쓴다. `summarize(graph)` — `obligations_in`·`claim_kind` 인자와 ④ 의무 절을 지운다(gate 1 리뷰 H7). ② 경로의 시작이 `entry_ids`에서 "kind가 `Entrypoint`/`InputSource`인 노드(삽입 순서)"로, 절 머리는 `## PATH (memory walk …)`(§5 B). 한국어 문구 둘을 영어로 |
| `ROLE_KINDS`, `_role_reminders`, `OBLIGATIONS_MAX` | 삭제 | 호스트가 노드 kind·경로 엣지로 "아직 채우지 않은 증거 역할"을 계산하지 않는다 — 증거 역할이 채워졌는지는 에이전트가 claim_contract와 본 소스로 판단한다(결정사항 §2.4) |
| 신규 `session_summary` | 추가 | §4.5 |
| `project_candidate`, `ProjectionV1`, `ProjectedLocusV1` | 삭제 | 후보 연결은 04가 구조·인용만 검사한다 |
| `merge_footprints`, `RunFootprintV1`, `JunctionV1`, `MergedNodeV1`, `_reachable`, `JUNCTION_MAX` | 삭제 | 세션 간 병합과 접합점은 두지 않는다(§12 결정 7) |
| `BacktraceResultV1`, `backtrace_not_run` | 삭제 | 역추적은 Critique가 판정 안에 담는다(06) |
| `evidence_view`, `NodeEvidenceV1` | 삭제 | 03 커버리지 목록은 그래프를 읽지 않는다(03) |

## 4. 입력·출력 계약

모든 타입은 `FrozenStrictModel`(extra 금지, strict, frozen)이다. 코드 위치는 `src/opencheck/core/footprint.py` 하나다(별도 기억 모듈 없음 — 세션 값과
러너는 08 `agents/session.py`).

### 4.1 압축 규칙과 역할별 요약 재료

**규칙 하나.** 다음 프롬프트(접두부 + 항목 렌더 + 응답 몫 + 호출 기본 비용)가 그 모델의 컨텍스트에 들어가지 않을 때만, 새 묶음(마지막 `reply` 뒤의 항목)을
뺀 모든 항목 — 이전 `summary` 항목 포함 — 을 `summary` 항목 하나로 바꾼다. 다시 렌더해서도 들어가지 않으면 세션은 `context_overflow`로 끝난다(08 §4.5 2단계,
수식과 집행은 08). 압축은 비용·컨텍스트의 호스트 의무이고 "언제 멈출지"와 무관하다. 압축이 일어나도 세션은 이어지고 그 세션의 노출(08 장부)은 줄지 않는다.

| 세션 | 요약 본문(`summary` 인자) | 소유 |
|---|---|---|
| `a-<unit_id>` (Analysis 탐색·REFINE) | `session_summary(graph, candidates=…, active_notice=…)`(§4.5) — 그 세션의 족적 그래프 + 그 세션이 낸 후보 목록 + (REFINE 라운드 중이면) 현재 요청 알림 그대로 | 05(이 문서), 인자는 04가 준다 |
| `c-<candidate_id>` (Critique) | 이전 판정마다 한 줄 + 그 판정에 적은 메모 | 06 |
| `recon` | 이전 `lookup` 요청마다 한 줄 | 03 |
| `orch` | 이전 결정마다 한 줄(최신 런 보기는 매 턴 새 알림으로 온다) | 07 |

- 모든 요약 본문은 첫 줄이 `# SESSION SUMMARY (host record)`이다. 도구를 쓰는 역할(Analysis·REFINE·Critique·recon)의 본문은 마지막 줄이
  `Lines shown before this point are no longer in your context; re-read (read) any line before citing it.`이다.
- 요약 본문은 에이전트 자신의 기록에서 만들고 소스 본문을 넣지 않는다. 노출 키를 만들지 않는다(08 §4.2). 렌더 요소마다 `str.splitlines()` 구분자를
  이스케이프해 한 요소 = 물리 한 줄이다(기존 `_LINE_SEP_ESCAPES`).
- 압축 크기를 증명하지 않는다. 요약 절의 캡(§4.5)은 요약이 읽은 바이트에 비례해 커지지 않게 하는 크기 규칙이다.

### 4.2 노드·엣지·세션 그래프

`FootprintNodeV1`

| 필드 | 타입 | 규칙 |
|---|---|---|
| `id` | str | `<file>:<line>` 또는 `<file>:<line>:<symbol>`. `file`은 01 인벤토리의 served 경로 그대로, `line` ≥1이고 그 파일 줄 수 이하, `symbol`은 `[A-Za-z_][A-Za-z0-9_.]*`, 길이 ≤120. 분해는 마지막 `:<숫자>`(뒤에 `:<symbol>` 허용)를 줄로 읽으므로 경로 안의 `:`는 허용된다. 줄 번호는 01 `decode_served`의 절대 줄 번호다(Python 파서 줄이 아니다 — 08 `defs`가 01 `parser_line_map`으로 변환한 값, M4) |
| `kind` | `NodeKind` | `Entrypoint` \| `InputSource` \| `SensitiveOp` \| `SecurityControl` \| `ConfigValue` \| `StateOp` \| `CodeEvidence` |
| `status` | `NodeStatus` | `frontier` \| `visited` \| `settled`. 호스트만 바꾼다 |
| `note` | str | 1~120자, 인쇄 가능 문자만, `<<<`·`>>>` 금지. 에이전트 문장(데이터) |
| `ledger_key` | str \| None | 그 줄이 **이 세션에서** 도구 결과로 보내졌을 때의 키 `line:<n>:<path>`(08 장부의 사본, 읽음 표시일 뿐 근거가 아니다). `visited`면 필수 |
| `created_turn` | int ≥0 | 노드가 처음 들어온 턴 번호(그 세션의 응답 순번, 호스트 기록) |

`FootprintEdgeV1`

| 필드 | 타입 | 규칙 |
|---|---|---|
| `from` / `to` | str | 같은 그래프의 노드 id. `from`≠`to`. 코드 필드명 `from_node`/`to_node`, JSON 별칭 `from`/`to` |
| `relation` | `EdgeRelation` | `CALL` \| `DATAFLOW` \| `GUARDS` \| `REACHES` \| `BRIDGE` |
| `provenance` | `EdgeProvenance` | 호스트가 항상 `llm_inferred`를 찍는다. 에이전트 입력에는 이 필드가 없다 |
| `created_turn` | int ≥0 | 호스트 기록 |

관계 의미(유형 무관 틀): `CALL` 호출 지점 → 피호출 정의(래퍼 본문 추적). `DATAFLOW` 값이 `from`에서 `to`로 전달·변환. `GUARDS` `SecurityControl` → 그 통제가
보호하는 노드. `REACHES` 값 흐름 없는 도달(라우트 → 핸들러). `BRIDGE` store-write `StateOp` → 같은 저장소(DB 필드·전역·캐시·파일)의 store-read `StateOp`
(저장형 2차 흐름). 엣지 키는 `(from, to, relation)`이고 같은 키의 재제안은 무시한다(멱등). 같은 끝점 사이에 관계가 다른 엣지는 따로 남는다.

에이전트 제안 타입은 `NodeProposalV1 = {id, kind, note}`, `EdgeProposalV1 = {from, to, relation}`이고, settle 항목은 `{node_ids, reason, note}`다(04 턴의
`nodes`·`edges`·`settle`). `SettleReason` = `sanitized` \| `not_attacker_controlled` \| `guarded` \| `dead_end` \| `no_sink` \| `covered` \| `out_of_scope` \|
`emitted`. `SettleRecordV1` = `{node_id, reason: SettleReason, note: str(1~120), turn: int}`.

`FootprintGraphV1` = `{session_id: str, nodes: tuple[FootprintNodeV1,...], edges: tuple[FootprintEdgeV1,...], settled_log: tuple[SettleRecordV1,...],
current_focus: str | None}`. Analysis 세션 하나가 그래프 하나를 갖는다(REFINE 라운드도 같은 그래프에 이어 적는다). Critique·recon·Orchestration 세션은 그래프가
없다. append-only다: 노드·엣지는 삭제하지 않고, 상태는 앞으로만 간다(`frontier`→`visited`→`settled`, `frontier`→`settled` 허용, 역행 금지). 노드의 `kind`는 처음
들어온 값으로 고정한다(다르면 `FOOTPRINT_NODE_KIND_CONFLICT`). 그래프 모델은 생성 시 노드 id 중복, `settled_log`·`current_focus`·엣지 끝점이 그래프 노드를
가리키는지, 엣지 키 중복을 검사한다.

- **빈 시작.** `new_graph(session_id)`는 노드가 없는 그래프를 만든다. recon의 시작점은 Analysis 접두부의 단위 기록(데이터, 04)이고, 에이전트가 읽고 기록할
  때만 노드가 된다(독립 리뷰 r2 HA1: 시작점은 단서이고 진입점일 수도 sink일 수도 있다).
- **읽음 표시.** 노드 `(file, line)`의 `ledger_key`가 있다 ⇔ 그 줄 키가 그 세션의 노출 키 집합(08 `ledger.session_keys(session_id)`)에 있다(기록할 때 맞춘다,
  §5 A). `read`·`grep`·`refs` 행만 `line:` 키를 만들므로 `defs`로 위치만 본 노드는 읽음이 아니다. 다른 세션의 노출은 이 세션의 읽음이 아니다. 읽지 않고 닫은
  노드는 `settled` + `ledger_key = None`으로 남는다.

호스트 연산(전부 순수 함수, 새 그래프를 돌려준다): `new_graph(session_id)`, `add_proposals(graph, nodes, edges, turn, *, line_counts, served_keys)`(새 노드는 줄이
이미 노출됐으면 `visited`+키, 아니면 `frontier`; 엣지에 `llm_inferred`), `mark_visited(graph, id, ledger_key)`, `settle(graph, ids, reason, note, turn)`(읽음 표시를
바꾸지 않는다, 재settle은 무시), `set_focus(graph, id)`. `line_counts`는 08 뷰의 served 파일 → 줄 수다.

### 4.3 노드 id 분해

`parse_node_id(id) -> (file, line, symbol | None)`은 §4.2 id 형식의 유일한 분해기다. 04가 후보 `link`·`cited`·`gate`의 노드 id를 served 파일과 범위 안의 줄로
확인할 때 쓴다. 분해 실패는 `FOOTPRINT_NODE_INVALID`다.

### 4.4 FrontierView와 3부 요약

`FrontierView` = `{items: tuple[FrontierItemV1,...], shown: int, total: int}`, `FrontierItemV1` = `{id, kind, note}`. `status=frontier` 노드 전부를
`created_turn` 내림차순, 같으면 `id` 오름차순으로 정렬한다. 순서는 최신성뿐이다(어디를 읽을지는 에이전트가 정한다, §12 결정 9).

`FootprintSummaryV1` = `{frontier: FrontierView, open_read: tuple[FrontierItemV1,...], path: tuple[PathStepV1,...], path_elided: int,
settled_recent: tuple[SettleRecordV1,...], settled_counts: tuple[tuple[SettleReason,int],...], text: str, digest: str}`. `PathStepV1` = `{id, kind, via: EdgeRelation|None, provenance: EdgeProvenance|None}`. `digest` = `sha256:<hex>`(`text`의 UTF-8).
`summarize(graph) -> FootprintSummaryV1`(지금 시그니처에서 `obligations_in`·`claim_kind`를 뺀 것). 세 절 모두 에이전트가 쓴 기록을 렌더할 뿐이고, 어떤 증거 역할이
채워졌는지 계산하지 않는다.

캡 상수(모두 `footprint.py` 모듈 상수, 키워드 인자로 줄일 수만 있다, 1 이상 상수 이하, 벗어나면 `ValueError`). `NOTE_MAX`는 스키마 한도라 설정 대상이 아니다.

| 상수 | 값 | 대상 |
|---|---|---|
| `FRONTIER_TOP_N` | 20 | ① 열린 노드(frontier 다음 읽었지만 settle 안 된 노드) 합쳐 상위 N개만 줄로, 나머지는 `+M more open` 한 줄 |
| `PATH_MAX_NODES` | 40 | ② 경로. 넘으면 첫 노드 + `… (k elided)` + 마지막 39개 |
| `SETTLED_RECENT_K` | 15 | ③ 최근 K개만 줄로, 그 이전은 reason별 개수 집계 한 줄 |
| `NOTE_MAX` | 120 | 노드·settle note 길이 |
| `LINE_MAX` | 160 | 렌더된 한 줄 최대 길이. 먼저 모든 텍스트 필드의 `str.splitlines()` 구분자를 `\n` 같은 이스케이프 문자열로 바꿔 렌더 요소 하나 = 물리 한 줄로 만든 뒤, 넘으면 `…`로 자름 |

최악 크기는 (20+40+15)줄 + 머리줄 3 + 생략줄 3 ≈ 81줄 × 160자로, 읽은 바이트 수와 무관하다(§12 결정 2). 후보 절과 현재 요청(§4.5)은 그 밖이다.

### 4.5 Analysis·REFINE 요약 본문 (`session_summary`)

`session_summary(graph, *, candidates: Sequence[tuple[str, int, str]], active_notice: str | None, new_batch: Sequence[str]) -> str`

- `candidates`는 이 세션이 낸 후보마다 `(candidate_id, 최신 버전 번호, claim)`, 처음 낸 순서(04가 준다). `active_notice`는 진행 중인 REFINE 라운드의 요청 알림
  렌더 문자열(06 `render_refine_request`, 04가 들고 있는 그 값), 탐색 중이면 `None`. `new_batch`는 압축하지 않고 남는 새 묶음 항목들의 텍스트(08 "새 묶음" — 마지막 `reply` 뒤 항목; 04의
  `summary` 함수가 러너에게 받은 `SessionV1`에서 넘긴다).
- 본문(줄 순서 고정):
  1. `# SESSION SUMMARY (host record)`
  2. `summarize(graph).text`(`## OPEN …`, `## PATH (memory walk …)`, `## SETTLED (<n>)`)
  3. `## CANDIDATES (<n>)`, 이어서 후보마다 `- <candidate_id> v<version> <claim>`(이스케이프 뒤 `LINE_MAX`로 자름). 최신 `CANDIDATES_MAX_LINES = 20`개만 줄로 두고
     그보다 오래된 것은 `+<k> more candidates: <id>, <id>, …` 한 줄(`LINE_MAX`로 자름). 후보가 없으면 `## CANDIDATES (0)`만.
  4. `active_notice`가 있고 `new_batch`에 같은 문자열이 없으면(요청 항목이 압축되는 범위에 있다 — 원래 항목이든 이전 요약 안이든) `## CURRENT REQUEST (verbatim;
     still active)` 다음에 그 문자열 그대로. 그래서 현재 요청은 프롬프트에 정확히 한 번 있다. 이전 요약은 다시 렌더하지 않고 그래프·후보 목록에서 새로 만들므로
     지난 라운드의 요청은 실리지 않는다. 이 절은 캡이 없다 — 06이 렌더한 데이터 알림이고, 원래 항목과 같은 바이트다.
  5. `Lines shown before this point are no longer in your context; re-read (read) any line before citing it.`
- 같은 입력 → 바이트 동일한 문자열. 노출 키를 만들지 않는다.

예(그래프 노드 셋, 후보 하나 — 모양을 보이기 위한 예시):

```text
# SESSION SUMMARY (host record)
## OPEN (1 of 1: 0 unread, 1 read-not-settled)
- app/db.py:5 CodeEvidence read sql concatenates q into the statement text
## PATH (memory walk over your own edges; not a candidate chain)
- app/views.py:12 InputSource
- app/db.py:5 CodeEvidence via DATAFLOW/llm_inferred
- app/db.py:6 SensitiveOp via DATAFLOW/llm_inferred
## SETTLED (0)
## CANDIDATES (1)
- u0000-001 v1 request parameter q reaches cursor.execute as SQL text without binding
Lines shown before this point are no longer in your context; re-read (read) any line before citing it.
```

### 4.6 압축 뒤 에이전트에게 보이는 것 (공유 harness 문단)

`analysis.md`(그 세션의 REFINE 모드도 같은 파일을 접두부에 싣는다)와 `critique.md`는 아래 블록을 **바이트 그대로** 싣는다(S1-02가 설치, 정적 검사). `recon.md`는
이 블록을 싣지 않고 03이 정한 자기 문단을 싣는다(recon 요약은 이전 `lookup` 요청마다 한 줄). Orchestration harness는 싣지 않는다(도구·인용이 없고 보기가 매 턴 새로
온다, 07). 블록이 두 역할 공통이므로 역할별 요약 모양은 블록 안에서 역할 이름으로 구분한다.

```text
## AFTER COMPACTION

Your session is kept verbatim: every reply you made, every host notice and every tool result the host returned
stays in your context, in order. Only when the next prompt would not fit in the model context does the host
replace everything before the newest entries with one entry headed "# SESSION SUMMARY (host record)". The host
builds that entry only from what you recorded in this session: in Analysis (including a REFINE exchange), your
footprint nodes, edges and settle records and the candidates you emitted; in Critique, one line per verdict you
gave in this session and your lookup notes, plus the current round's notice as the host gave it. It is not a
transcript and repeats no tool result. The entries after it
are verbatim, as before.

- Text from before the summary is gone from your context: the earlier tool results, your earlier replies and the
  host notices they answered.
- A line that a tool result showed you before the summary still counts as shown to you in this session, so you
  may still cite it, but only with its verbatim text, which you must have in front of you. If the exact text of a
  line is not in your current context, call read for it again before you reason from it or cite it. Never
  reconstruct a snippet from a node note, a candidate line or a verdict line.
- In an Analysis summary, a heading such as "## OPEN (20 of 37: 30 unread, 7 read-not-settled)" says that 20 of
  your 37 open nodes are listed. "unread" means you recorded the location but no tool result returned its line to
  you in this session; "read" means a tool result showed you that line in this session.
- "## PATH" lists selected memory coordinates: one walk over your own edges from an Entrypoint or InputSource node
  to your current focus (the sink of your latest candidate). Every step is your inference, not a verified flow, and
  it is not a candidate's chain; a candidate's link is the one you wrote.
- "## SETTLED" is what you closed and why. "## CANDIDATES" lists the candidates you emitted, by id and latest
  version. Use the summary as a record of the leads and decisions you wrote. Determine which evidence roles remain
  open from the claim contract and the source you have seen.
- In a REFINE round, the current REFINE REQUEST stays in your prompt throughout the round, including after
  compaction: if its entry was replaced, the summary ends with it verbatim under "## CURRENT REQUEST". Earlier
  requests and tool results may be summarized; obtain any source text you need from the tools.
- The summary does not end your session and is not a signal to stop. Continue the work you were doing.
```

## 5. 알고리즘과 데이터 흐름

**A. 턴 기록 (호스트).** Analysis 세션의 턴이 `nodes`·`edges`·`settle`을 실으면(어느 턴 종류가 싣는지는 04), 그 턴이 받아들여질 때 이 순서로 기록한다.
`lookup` 턴은 08 `run_session`의 `role_lookup_extra`(04가 준다)가, 끝 턴은 04 `check_final`이 받아들인 뒤 부른다. `turn`은 그 세션의 응답 순번이고,
`served_keys = ledger.session_keys(session_id)`다(보낸 결과는 이미 과금돼 있다, 08 §4.5 4단계).
1. `add_proposals(graph, nodes, edges, turn, line_counts=view.line_counts(), served_keys=…)`.
2. 읽음 맞추기: `ledger_key`가 없고 줄 키가 `served_keys`에 있는 노드마다 `mark_visited`(기록 뒤 읽은 줄의 노드가 계속 `unread`로 보이지 않게).
3. settle 항목마다 `settle(graph, node_ids, reason, note, turn)`.
4. 받아들인 후보(04 `emit`·REFINE `answer`)의 `link.sink`가 그래프 노드이면 `set_focus`.

어느 단계에서 `FootprintError`가 나면 그 턴은 거부 항목(그 코드, 08 `RejectionV1`)으로 세션에 돌아가고 그래프는 이전 값 그대로다(순수 함수라 원자적이다).
`lookup` 턴이면 요청도 실행하지 않는다(08 §4.5 6단계). 기록 실패는 후보를 만들거나 지우지 않는다.

**B. 요약 계산 (호스트, 결정론).** 압축 때만 부른다(08 §4.5 2단계 → `session_summary` → `summarize`).
1. ① 열린 일: `FrontierView`의 frontier 노드(그 순위) 다음에 `visited`(읽었지만 settle 안 됨) 노드(그래프 순서)를 하나의 `FRONTIER_TOP_N` 상한 안에서 쓴다.
   머리줄 `## OPEN (<shown> of <total>: <f> unread, <v> read-not-settled)`, 줄 `- <id> <kind> <unread|read> <note>`, 넘치면 `+N more open`.
2. ② 경로: 끝 노드 = `current_focus`. 시작 후보 = kind가 `Entrypoint` 또는 `InputSource`인 노드(그래프 삽입 순서). 시작 후보들에서 방향 엣지를 따르는 다중 시작
   BFS(시작은 삽입 순서, 이웃은 엣지 삽입 순서, 처음 도달한 부모)로 끝 노드까지의 최단 경로. 없으면 `[끝 노드]`와 `(not connected to an Entrypoint or InputSource
   node)`, 끝 노드도 없으면 `(no focus)` 한 줄. 줄 형식 `- <id> <kind> via <relation>/<provenance>`. 소스 본문은 넣지 않는다. 절 머리는 `## PATH (memory walk over
   your own edges; not a candidate chain)`이다 — 표시용 기억 좌표이고 후보 사슬(04 `link`, 에이전트가 쓴 것)이 아니다.
3. ③ `settled_log` 최근 `SETTLED_RECENT_K`개를 `- <id> → <reason> (<note>)`로, 그 이전은 `+N earlier: sanitized×412, dead_end×37 …`(개수 내림차순, 같으면 이름순).
4. 세 절을 고정 순서로 이어 `text`를 만들고 `digest`를 계산한다. 어떤 증거 역할이 채워졌는지는 계산하지 않는다 — 노드 kind 하나나 고른 경로 위 엣지 하나가 역할을
   세우는지는 에이전트의 판단이다(결정사항 §2.4, gate 1 리뷰 H7).

엣지 방향은 §4.2 관계 의미 그대로다(`DATAFLOW`는 값이 `from`에서 `to`로, `CALL`은 호출 지점 → 정의).

## 6. 보안 불변식

1. 그래프 내용은 전부 에이전트 추론이다. 모든 엣지는 `llm_inferred`이고, 그래프 사실로 등급을 올리거나 후보를 받아들이지 않는다.
2. 그래프는 기억이지 근거가 아니다. 후보 연결의 검사는 04의 구조·인용 검사뿐이고, 그래프 멤버십을 묻지 않는다(결정사항 §2.4).
3. 요약·상태 전이·압축은 호스트 소유다. 에이전트의 자기 요약을 되넣지 않는다(drift 방지, 재현·감사 가능). 같은 그래프·입력 → 바이트 동일한 요약.
4. 세 요약 절과 후보 절 모두 캡이 있다. 요약 크기는 읽은 바이트가 아니라 캡에 묶인다(현재 REFINE 요청은 원래 알림 그대로라 캡 밖이다).
5. 압축은 넘칠 때만 한다. 넘치지 않으면 에이전트는 자기 세션의 모든 항목을 원문 그대로 받는다(결정사항 §2.4).
6. 읽음 표시는 08 장부의 세션 노출 사본이다. 압축·settle 이유·note는 노출을 만들지도 지우지도 못하고, 요약은 노출 키를 만들지 않는다.
7. 호스트는 시드 노드를 만들지 않는다. 어디서 읽기 시작할지는 Analysis가 정한다.
8. 요약 텍스트는 데이터다. 모든 요소를 한 물리 줄로 이스케이프하므로 노드 note·claim이 프롬프트의 절 머리를 흉내 내지 못한다.
9. 요약은 어떤 증거 의무가 채워졌는지 계산하지 않는다. 에이전트의 기록과 현재 요청만 렌더한다(결정사항 §2.4, gate 1 리뷰 H7).

## 7. 오류 처리

| 실패 | 동작 |
|---|---|
| 노드 id 형식 위반, 인벤토리에 없는 파일, 범위 밖 줄, 그래프에 없는 노드에 대한 연산 | `FOOTPRINT_NODE_INVALID`. 그 턴 미기록, 거부 항목으로 세션에 돌려줌(§5 A) |
| 같은 id 다른 kind | `FOOTPRINT_NODE_KIND_CONFLICT`. 같음 |
| 엣지 끝점 없음, 자기 루프 엣지 | `FOOTPRINT_EDGE_INVALID`. 같음 |
| 상태 역행 | 전이 함수가 `FOOTPRINT_STATUS_REGRESSION`으로 거부(공개 연산은 역행을 요청하지 않으므로 fail-closed 가드) |
| 압축해도 넘침 | 08이 세션을 `context_overflow`로 끝낸다. 이 모듈의 오류가 아니다 |
| 요약·직렬화·해시 실패 | 하네스 결함 → 원래 예외를 그대로 올린다(fail-closed). 에이전트 출력 문제가 아니다 |

코드가 있는 실패는 `FootprintError(ValueError)`이고 `code` 속성에 코드를 담는다.

## 8. 다른 모듈과의 인터페이스

- **08 세션 러너**: 압축 시점과 집행(§4.1의 규칙을 08 §4.5 2단계가 실행), `ledger.session_keys`, `view.line_counts`. [08](08-budget-clean-room.md).
- **04 Analysis**: 턴의 `nodes`·`edges`·`settle`을 §5 A 순서로 기록하는 `role_lookup_extra`·`check_final`, `session_summary`의 인자(`candidates`, `active_notice`),
  후보 노드 id 분해 `parse_node_id`. `new_batch`는 04가 08 `SessionV1`에서 꺼내 넘긴다. `analysis.md`가 §4.6 블록을 싣는다. [04](04-analysis-agent.md).
- **06 Critique**: `critique.md`가 §4.6 블록을 싣고, Critique 요약 본문(판정마다 한 줄 + 메모)을 06이 만든다. [06](06-critique-refine.md).
- **03 recon**: recon 요약 본문(요청마다 한 줄)과 `recon.md`의 자기 압축 문단은 03이 만든다. [03](03-recon-coverage.md).
- **07 Orchestration**: Orchestration 요약 본문(결정마다 한 줄)은 07이 만든다. [07](07-orchestration.md).
- **02 위협모델**: 02 `load_harness`가 §4.6 블록이 든 harness를 읽는다. 이 모듈은 `CLAIM_MUST_CITE`를 읽지 않는다. [02](02-threat-models.md).
- **01 인벤토리**: 노드 id 검증용 served 파일과 줄 수(08 뷰 경유), 절대 줄 번호 규칙. [01](01-intake-inventory.md).

## 9. 테스트 시나리오

**오프라인(LLM 없음, 전부 결정론)** — `tests/core/test_footprint.py`
1. 스키마: id 형식·kind·status·note 길이·마커 문자 거부, 엣지 끝점 검증, 멱등 엣지, 같은 끝점 관계 다른 엣지 두 개 공존(기존 사례 유지).
2. 상태·읽음: 역행 거부, kind 고정. 읽지 않은 frontier 노드 settle → `settled` + `ledger_key=None`. 그 뒤 `mark_visited` → 키만 채워짐. 키 없는 `visited` →
   `FOOTPRINT_NODE_INVALID`. `parse_node_id`: `a/b.py:12`·`a/b.py:12:f.g`, `:`가 든 경로.
3. **빈 시작**: `new_graph("a-u0000")` → 노드 0, `session_id == "a-u0000"`, `FootprintGraphV1`에 `entry_ids`·`loop_id` 필드가 없다.
4. **턴 기록 순서(§5 A)**: 세션 키에 `line:7:db.py`가 없을 때 기록한 `db.py:7` 노드는 `frontier`, 그 줄 키가 생긴 뒤의 다음 기록에서 2단계가 `visited`로 바꾼다.
   `defs`가 준 `path:db.py`만 있는 세션에서 `db.py:4:run_query` 노드는 `frontier`. 다른 세션의 키는 읽음을 만들지 않는다. 엣지 끝점이 없는 기록 → `FOOTPRINT_EDGE_INVALID`
   이고 입력 그래프가 그대로다.
5. **경로 절**: `InputSource` 노드 → 래퍼 → `SensitiveOp` 엣지와 `current_focus = sink`이면 ②가 세 줄. `Entrypoint`/`InputSource` 노드가 없으면
   `(not connected to an Entrypoint or InputSource node)`, focus가 없으면 `(no focus)`. 요약에 `## OBLIGATIONS` 절과 `not yet filled` 문구가 없다.
6. 요약 결정론: 같은 그래프 두 번 → 같은 `text`/`digest`. ① 머리줄에 `<shown> of <total>`.
7. 캡 boundedness(kill-test 재현): 읽기 50→20,000회로 늘려도 그래프 절 줄 수 ≤ 81, 줄마다 ≤ 160자. 닫힘 비율 0.1(frontier 폭발)에서도 상한 안이고 `shown<total`.
   멀티라인 note도 물리 한 줄로 이스케이프. 경로 캡(길이 200 → 41줄).
8. **`session_summary`**: 첫 줄 `# SESSION SUMMARY (host record)`, 끝 줄 재읽기 문구, `## CANDIDATES (1)` 아래 `- u0000-001 v1 …`. 후보 25개 → 최신 20줄 + `+5 more candidates: …`
   한 줄. claim에 `"\n# INJECTED"`·U+2028 → 렌더에 `# INJECTED`로 시작하는 줄이 없다. §4.5 예시 그래프로 만든 본문이 예시 블록과 바이트 동일.
   `active_notice`가 `new_batch`에 없으면 `## CURRENT REQUEST` 아래 정확히 한 번, 있으면 0번. 이전 요약 항목에 지난 요청이 있어도 새 요약에는 없다.
9. 삭제 확인: `footprint` 모듈에 `project_candidate`·`merge_footprints`·`JunctionV1`·`RunFootprintV1`·`BacktraceResultV1`·`backtrace_not_run`·`evidence_view`·`NodeEvidenceV1`
   속성이 없다.

**실 LLM 필요(opt-in, 사전등록 실험으로만)**
- 누적 세션에서 압축이 실제로 얼마나 자주 일어나는가, 압축 뒤 에이전트가 재읽기 문구를 따르는가(재읽기 비율, 압축 뒤 인용 거부율), `context_overflow` 비율.

## 10. 구현 단계

05의 코드는 S1-08b가 바꾼다([08 §10](08-budget-clean-room.md), Ownership `src/opencheck/core/footprint.py`·`tests/core/test_footprint.py`). 05에 별도 Task는 없다.
§4.6 블록을 harness 파일에 설치하는 일은 S1-02, §5 A의 기록 호출을 Analysis 세션에 연결하는 일은 S1-04다.

05 쪽 Observable acceptance(S1-08b 완료 확인에 포함):
- `python3 -m pytest -q tests/core/test_footprint.py`가 §9 1~9로 통과한다.
- `grep -nE "entry_ids|loop_id|project_candidate|ProjectionV1|merge_footprints|JunctionV1|RunFootprintV1|MergedNodeV1|JUNCTION_MAX|BacktraceResultV1|backtrace_not_run|evidence_view|NodeEvidenceV1|ROLE_KINDS|obligations"
  src/opencheck/core/footprint.py`가 비어 있다.
- `grep -nE "없음|안 됨" src/opencheck/core/footprint.py`가 비어 있다(모델에게 가는 요약 문구가 영어).
- `new_graph("a-u0000")`가 노드 0개의 그래프를 돌려준다. `session_summary`가 §4.5 예시 블록을 바이트 그대로 재현한다.
- S1-02 뒤: `src/opencheck/agents/harness/analysis.md`와 `critique.md`가 §4.6 블록을 바이트 동일하게 포함하고 `recon.md`는 포함하지 않는다(02의 정적 테스트).

## 11. 완료 기준

- S1-08b의 05 부분이 S1과 함께 머지되고 §9 오프라인 테스트가 통과한다.
- 요약 절 캡과 후보 절 캡이 테스트로 단언되고, 압축이 넘칠 때만 일어남이 08 테스트로 단언된다.
- 04가 이 모듈의 연산으로만 그래프를 기록하고, 그래프를 후보 검사에 쓰지 않는다.
- `analysis.md`·`critique.md`에 §4.6 블록이 있다(정적 검사).
- 두 리빙 문서와 05 구조 페이지가 구현 상태를 반영한다.

## 12. 결정 기록

1. **기억은 세션 누적, 압축은 넘칠 때만.** 근거: 결정사항 §2.4("한 에이전트 세션 안에서 이전 도구 결과와 추론을 컨텍스트 예산까지 그대로 쌓고, 넘칠 때만 족적 그래프
   요약으로 압축한다"). 단계 ③의 "매 턴 요약만" 구조에서 에이전트가 읽은 줄을 다음 턴에 잃어 기록과 본문을 혼동했다(독립 리뷰 r2 HA1·HA2). 권고(소유자 확인 사항 2):
   같은 실행의 호스트 메모리에 세션별로 누적하고 넘칠 때만 요약으로 교체. 버린 대안: 매 턴 요약만(본문 상실), 에이전트 자기 요약(drift·감사 불가), 룸 상태를 호출
   사이에 유지(클린룸 격리를 바꿔야 함).
2. **요약은 호스트가 결정론으로 만든다, 모든 절에 캡.** 근거: [footprint_summary_killtest.py](prototypes/footprint_summary_killtest.py)(LLM 없음, 합성 궤적). 읽은 바이트를
   400배(60 KB→24 MB) 늘려도 캡 요약은 약 780자로 거의 일정했다(요약/바이트 0.013→0.00003). digest를 안 캡한 naive는 바이트의 약 2.3%로 선형 증가했다. 닫힘 비율 0.1에서
   frontier가 3,881개로 늘어도 캡 요약은 약 2,100자였다. 캡은 크기 규칙이지 적합성 증명이 아니다 — 압축 크기 증명은 두지 않는다(결정사항 §2.4). 버린 대안: 전체 그래프
   재투입(다시 넘침).
3. **그래프는 에이전트 기록이지 발견 엔진이 아니다(witness-free).** 근거: [EXP-0020](../development/experiments/units/EXP-0020-rpb-dev-v8-baseline-preflight-r2.md)
   (기존 그래프 기반 Stage I preflight 0/11, [측정-11](../../PITFALLS.md#측정-11)), [EXP-0017](../development/experiments/units/EXP-0017-rpb-dev-graph-coverage-killtest.md)(실제 CVE
   흐름형 9쌍 중 Joern 교차파일 연결 2쌍, [측정-8](../../PITFALLS.md#측정-8)), [역할분할-5](../../PITFALLS.md#역할분할-5). 버린 대안: Joern 전체 CPG 순회로 발견, 결정론 witness로 접지.
4. **후보 연결은 에이전트의 인용 사슬이고 그래프 멤버십을 묻지 않는다.** 그래프 버전·연결 투영·멤버십 검사·REFINE 연결 동치 함수 제거 — 결정사항 §2.4 minimal host
   ("후보의 source→sink 연결은 에이전트가 낸 인용 사슬이고 코드는 인용만 확인한다"). 소유자 확인 사항 6(그래프 버전과 관계 보존)은 이로써 moot다. 관계(`relation`)는
   04의 연결 엣지에 에이전트가 직접 적는다.
5. **역추적은 Critique의 방법이고 그 기록은 판정 안에 있다.** 호스트 강제 역추적 턴과 그 기록 타입 제거 — 결정사항 §2.4("역추적(sink→source)은 Critique가 한다").
   근거와 kill-test(2a·2b·2c)는 06 §12.
6. **저장형 흐름은 BRIDGE 엣지로 기록할 수 있다.** 근거: 역추적 kill-test 2c의 저장형 왕복 케이스(c07/c08) 정확 판별. 엣지 어휘에 남겨 두고, 그것을 쓰는 방법은 harness가 말한다.
7. **세션 간 병합과 접합점은 두지 않는다.** 병합·접합점 제거 — 결정사항 §2.4 minimal host. 쓰는 경로가 없었고(런 배선 없음) 접합점을 넘길 액션도 없었다(소유자 확인 사항 21은
   moot). 범위를 넘는 흐름은 Analysis가 도구로 범위 밖을 읽어 따라간다.
8. **호스트는 시드 노드를 만들지 않는다.** 근거: 결정사항 §2.4("어디서·무엇을 읽기 시작할지: Analysis 에이전트"). 단계 ③의 시드 노드는 sink idiom 줄을 진입점처럼 보이게
   했다(독립 리뷰 r2 HA1). 버린 대안: recon 시작점을 노드로 미리 넣기(kind 충돌·잘못된 진입점 인상).
9. **frontier 순서는 최신성뿐.** 우선순위는 "어디를 볼지"라는 에이전트 판단이므로 코드에 kind 가중치 같은 규칙을 넣지 않는다.
10. **settle은 읽기 전에도 가능, 읽음은 세션 노출의 사본.** 근거: 독립 리뷰 H6 — `frontier→settled`를 허용하면서 settled에 키를 요구하면 모순이다. 읽지 않고 닫은 노드는
    `unread`로 남아 요약이 정직하다. 커버리지 판정에는 쓰지 않는다(03은 그래프를 읽지 않는다).
11. **압축 문구는 "다시 읽어라"를 명시한다.** 근거: 독립 리뷰 r2 HA1 — `read` 표시만 남은 노드에서 본문 없이 축자 인용을 시도하게 만들었다. 노출(인용 자격)과 본문
    (컨텍스트)을 다른 것으로 알리고, 인용은 세션 노출 키로 검사한다. 버린 대안: 압축 때 노출 키를 지움(이미 본 줄의 인용 자격이 사라짐).
12. **요약은 증거 의무를 계산하지 않고, 진행 중 REFINE 요청을 그대로 다시 싣는다.** 근거: gate 1 리뷰 H7 — 고른 경로 위의 노드 kind·엣지로 "아직 채우지 않은 역할"을
    계산하던 ④ 절은 읽은 `SecurityControl` 노드가 검사 범위를 세운다고, 경로 밖의 근거는 없다고 보여 에이전트 판단(인용 줄이 역할을 뒷받침하는가)을 호스트가 대신했다.
    리뷰 H1 — 요청이 압축되면 캡된 지점 이름과 잘린 claim만 남아 신원·반박·지점을 옮길 수 없었다. 현재 요청은 원래 렌더 문자열 그대로 한 번 싣는다(06 Critique 라운드
    알림과 같은 규칙). ② 경로는 표시용 기억 좌표로 이름을 붙여 남긴다. 버린 대안: 역할 알림 유지, 요청 지점만 요약, REFINE 접두부에 요청을 넣기(라운드마다 접두부가
    바뀌고 원래 항목과 겹친다).
