# 10-stage2-dynamic — Stage 2: 동적 확정

> 핵심 원칙: OpenCheck는 **에이전트 중심** 분석 도구이고 결정론 분석기가 아니다. Stage 2에서 재현 계획, 행동 선택, 결과 해석은
> 에이전트가 한다. 호스트는 인계 파일 검증, 실행 허가(admission), 격리 샌드박스 실행, 예산, 증거 기록, 판정이 증거와 맞는지
> 확인만 한다. 최종 TP/FP 확정은 이 모듈의 몫이다. Stage 1의 결정론 코드가 대신하지 않는다.

## 1. 목적과 책임

Stage 2는 Stage 1이 넘긴 후보를 격리 샌드박스에서 재현해 진짜로 악용 가능한지 판정한다. OpenCheck에서 **정밀도의 최종 책임**을
진다. Stage 1은 recall을 우선해 FP가 많은 정직한 출력을 내고(D5), Critique는 결정적 반박이 있을 때만 죽인다. 그래서 FP를 걸러
내는 마지막 층이 Stage 2다. **(에이전트)** Planner가 후보를 근거로 재현 계획과 다음 행동 하나를 고르고, Plan Validation이 행동을
사전 점검하고, Evaluation이 실행 결과를 해석해 판정을 제안한다. **(호스트)** 인계 파일과 스냅샷 결속 확인, admission, 결정론 실행
서비스, `--network=none` 샌드박스, 예산, 증거 하한(evidence floor) 확인을 맡는다. 이 모듈은 **코어 밖**이고 **미구현**이다.
이 문서는 나중을 위한 설계다: Stage 1이 넘겨야 할 것, Stage 2가 약속하는 것, 아직 정하지 않은 것.

**단계 표시.** 인계 파일 v1 생산자(§4.1)는 단계 ①~③의 코드로 구현돼 있다. 인계 파일 v2(§4.2)는 Stage 1 구현 단위 S1의 Task **S1-09**(09와 함께)가 만든다.
S2-0과 S2-2~S2-5는 S1 뒤이며 아직 구현되지 않았다.

## 2. 범위

**포함.**
- 인계 파일 `stage1-handoff.json` 계약(v1 기록, S1부터 v2). 이 모듈이 소유한다.
- 네 역할(Planner · Plan Validation · Execution 서비스 · Evaluation)의 권한 경계와 반복 루프.
- 판정 분류와 출력 파일 `stage2-verdict.json`.
- 샌드박스·admission 보안 불변식.

**제외.**
- Stage 1 안의 어떤 판단(후보 생성, 등급, Critique 반박, 처분) — [04](04-analysis-agent.md), [06](06-critique-refine.md), [07](07-orchestration.md).
- 운영 배포 대상, 네트워크가 열린 대상, 자격증명이 필요한 대상.
- 제품 활성화. 실행 경계 계약이 따로 리뷰되기 전에는 코드 경로를 만들지 않는다.

## 3. 현재 상태와 목표 간극

**있는 것 (`21a3d017`).**
- `evaluation/scoring/static_domain/stage1_run.py`의 `build_handoff(records, *, run_status, breach, run_id, target, domain, revision)`가 v1 인계 파일을 쓴다(§4.1).
  retained 어휘(`stands`·`stands_conservative`·`forwarded_refine_exhausted`)로 `forwarded`를 채우고, 클린룸 경계 사건으로 멈춘 런은 `forwarded = []`에
  `not_forwarded` 집계와 `CLEANROOM_BREACH` 설명 `note`를 남긴다. 테스트: `tests/evaluation/test_stage1_run.py`.
- `.claude/skills/stage2/SKILL.md`: 보존된 역할 계약을 따르는 에이전트 수행 절차. 실행 가능한 파이프라인은 아니다.
- 읽기 전용 참고 자료 [stage2-legacy/](../references/stage2-legacy/README.md): 역할 문서, 런타임 PoC 계약(샌드박스·admission·증거·판정),
  판정 3분류, IAST 이벤트·판정 스키마. 옛 경로와 모듈 이름은 지금 저장소에 없다.

**없는 것.** Stage 2 코드 전부. 실행 경계 계약(어떤 행동을 어떤 템플릿으로 어떤 격리에서 실행하나). 판정 파일 스키마의 구현.

**인계 파일의 간극 (S1-09가 v2로 닫는다).** v1 생산자는 내부 `run_status`로 전달 여부를 정하고 경계 사건이면 `note`를 쓰지만, wire에 상태 필드는 없다.
- v1에는 스냅샷 결속(`tree_digest`)이 없어 Stage 2가 같은 바이트를 보는지 확인할 수 없다. `revision`은 01 `pin_snapshot`의 git `HEAD`(git이 아니면 `null`)뿐이다.
- 런 상태 필드가 없다. 경계 사건은 `forwarded = []` + `note`로만 드러나고, S1에서 생기는 `RECON_FAILED`·`BUDGET_EXHAUSTED`·`ORCHESTRATION_FAILED`를 표현할 키가 없다.
- 후보 관문 필드(낮은 신뢰 주체·입력·가장 강한 통제와 위치·넘는 경계·영향·미해결 사실), 에이전트가 낸 source→sink 연결(`link`), 처분 이유, 처분한 버전이
  없다. v1의 `grounding_status`·`cited_loci[].ledger_key`·`witness_edges`는 S1에서 없어지는 값이다(인용 검사를 통과하지 못한 버전은 기록되지 않고, 엣지는 `link`가 싣는다).
- v1 생산자는 단계 ③ 기록(`TerminalRecordV1.frozen_baseline` 등)에 묶여 있어 S1에서 지운다(호환 모드 없음).

**미결정 (지금 묻지 않고 목록으로 둔다).**
1. 실행 경계 계약 전체: 행동 템플릿 등록부, 파라미터 문법, admission 규칙, 사람 승인 여부.
2. 대상 환경 준비: 사용자가 주는 Docker 이미지 아카이브만 받을지, 호스트가 빌드할지.
3. 네 번째 판정 `CONFIRMED_BY_INSTRUMENTATION`(컨테이너 안 IAST 탐침으로 sink 도달 확인)의 채택 여부와 탐침 안전 계약.
4. 비흐름 유형의 확정 방법: authz는 두 신원 비교(`authz_diff`)가 필요하다. config·logic의 재현 방법은 정해지지 않았다.
5. 후보당 예산(반복 수·토큰·벽시계)과 런 예산.
6. 런타임 Critique(종결 판정의 독립 하향 검토)를 둘지.
7. Stage 2 결과를 자기진화 메모리([infra/self-evolution.md](infra/self-evolution.md))에 되먹일지.
8. 후보별 Critique 요약(반박 내용과 반증 인용)의 모양과 그것을 싣는 버전(v2 다음). v2는 처분한 버전의 판정 값(`critique_verdict`·`backtrace_verdict`)만 싣는다.
9. Python 밖 언어(Node 등) 지원 순서.

## 4. 입력·출력 계약

### 4.1 입력: `stage1-handoff.json` (`opencheck.stage1-handoff.v1`, 소유: 이 모듈)

v1은 단계 ①~③의 생산자가 쓰는 모양이고 S1-09가 v2로 바꾸면서 생산을 멈춘다. 이미 쓰인 v1 파일은 역사 기록이다. Stage 2 로더는 v2만 받고 v1을
`HANDOFF_INVALID`로 거부한다(조용한 변환 없음, 아직 v1을 읽는 소비자가 없다).

v1 최상위 키(이 순서): `handoff_version`(`"opencheck.stage1-handoff.v1"`), `stage`(`"stage1->stage2"`), `run_id`, `target`, `domain`, `revision`(문자열 | `null`),
`produced_by`(`"evaluation/scoring/static_domain/stage1_run.py"`), `note`(사람용 설명, 기계가 해석하지 않음), `counts{records, forwarded, not_forwarded: {disposition: 개수}}`,
`forwarded[]`. `forwarded[]` 항목: `candidate_id`, `domain`, `claim_kind`, `cwe`, `entry{file, func|null}`, `focus{file, line}`, `claim`, `grade`,
`confidence_band`, `disposition`, `grounding_status`, `cited_loci[{file, line, role, ledger_key}]`, `witness_edges[{from, to, provenance}]`. 경계 사건 런은 `forwarded = []`,
retained 기록도 `not_forwarded`에 세고, `note`가 `"CLEANROOM_BREACH: <code> during <phase> — no candidate is forwarded from this run."`으로 시작한다.

### 4.2 인계 파일 v2 (S1-09)

v2는 S1에서 `stage1_run.py`가 쓴다. 이 모듈이 소유한다. **v2의 전체 모양**(이 순서, 그 밖의 키 없음):

| 필드 | 값 |
|---|---|
| `handoff_version` | `"opencheck.stage1-handoff.v2"` |
| `stage` | `"stage1->stage2"` |
| `run_id`, `target` | 문자열 |
| `domain` | 런의 담당 문자열 하나 — S1 제품 런은 담당 하나이고 섞인 카탈로그는 Stage 1 실행기가 호출 전에 거부한다. 섞인 런을 받아들이면 이 필드의 모양은 새 버전 문자열로 바꾼다(소유자 확인 사항 20) |
| `produced_by` | `"evaluation/scoring/static_domain/stage1_run.py"` |
| `snapshot` | `{repo, revision: str \| null, tree_digest}` — 01의 스냅샷 신원 |
| `run_status` | 07 `RunStatus`: `"COMPLETED"` \| `"RECON_FAILED"` \| `"CLEANROOM_BREACH"` \| `"BUDGET_EXHAUSTED"` \| `"ORCHESTRATION_FAILED"` — 런이 끝까지 돌았는지. 후보 처분 집계와 다른 필드 |
| `note` | 사람용 설명 문장(전달 의미와 "전달 안 된 후보는 Stage 2가 복구 못 함"). 기계가 해석하지 않는다 |
| `counts` | `{records: <터미널 기록 수>, forwarded, not_forwarded: {disposition: 개수}, undisposed: <처분되지 않은 후보 수>}` |
| `forwarded` | 전달 항목 배열(아래), candidate_id 순 |

**`forwarded[]` 항목**(이 순서). 값은 07 런 기록에서 그대로 옮긴다 — 터미널 기록, 그 터미널 기록이 가리키는 **처분한 버전**(04 `CandidateV1`, 유일한 버전 payload의
필드를 이름 그대로), 그 버전의 Critique 라운드. 호스트가 계산한 확신도·우선순위(09의 밴드·`rank_tier`)는 싣지 않는다 — 그것은 dev 채점 규칙이다(09 §4.4, 결정사항
§2.4). 값의 판단은 Stage 1 에이전트의 것이고 Stage 2가 확정한다. 어느 후보부터 시도할지는 Stage 2 에이전트가 `grade`·`critique_verdict`·`backtrace_verdict`·`gate`·
`unresolved`를 읽고 정한다.

| 필드 | 값 |
|---|---|
| `candidate_id`, `unit_id` | 후보 id, 03 배치 단위 id |
| `version` | 처분한 버전 번호(07 터미널 기록의 `version`) |
| `domain`, `claim_kind`, `cwe`, `entry{file, func\|null}`, `focus{file, line}`, `claim` | 신원 여섯 필드(버전 사이에 바뀌지 않는다, 04) |
| `grade` | 처분한 버전의 등급(`INFERRED` \| `AGENT_PROPOSED`, Analysis가 그 버전에 쓴 값) |
| `disposition`, `why` | 07 터미널 기록의 처분(retained 셋 중 하나)과 Orchestration이 적은 이유 |
| `critique_verdict` | 처분한 버전에 대한 마지막 Critique 라운드의 판정 — 07 공유 어휘 다섯 값(`stand` \| `weaken` \| `suppress` \| `unresolved` \| `failed`, `failed` = 그 라운드가 판정 없이 끝남, 예: `stands_conservative`로 넘긴 버전) \| `null`(그 버전에 기록된 라운드가 없음) |
| `backtrace_verdict` | 처분한 버전에 대한 마지막 Critique 라운드의 역추적 `result`(`REACHES` \| `SAFE` \| `UNKNOWN`) \| `null` — 다른 버전의 결과를 옮기지 않는다 |
| `link` | 04 `link` 그대로: `{source, sink, path: [node id], edges: [{from, to, relation}]}` — 에이전트가 낸 순서 있는 source→sink 인용 사슬 |
| `support_extra` | 04 `support_extra` 그대로(노드 id 배열) |
| `gate` | 04 `gate` 그대로: `{actor, input, control, boundary, impact}` |
| `unresolved` | 미해결 사실 문자열 배열(04) |
| `cited` | 04 `cited` 그대로: `[{node_id, role, snippet}]` — 노드 id는 `file:line[:symbol]`(05)이고 snippet은 그 줄에서 그대로 옮긴 구간이다 |

Stage 2 Planner는 `gate.control`·`gate.impact`·`unresolved`를 시도 설계의 출발점으로 읽을 수 있다(무엇을 막아야 하는지, 무엇이 아직 모르는지). 이 필드들은
증거가 아니라 Stage 1 에이전트의 주장이다 — Stage 2의 판정 근거는 §4.3의 관측값뿐이다.

**전달 규칙.** `run_status == COMPLETED`이면 `forwarded` = 처분이 retained(`stands`, `stands_conservative`, `forwarded_refine_exhausted` — 09가 소유한 분류 상수 하나,
[09 §4.1](09-scoring-experiments.md#41-scoringv1-타입-scoringpy))인 모든 후보이고, 나머지 처분은 `counts.not_forwarded`에만 남는다. `COMPLETED` 런은 `undisposed = 0`이다
(07: 처분되지 않은 후보가 있으면 `close_run`이 거부된다). 그 밖의 `run_status`이면 `forwarded = []`, 이미 처분된 기록도 모두 `not_forwarded`에 세고(retained도),
`undisposed`에 처분되지 않은 후보 수를 적으며(소유자 확인 사항 7: 비용 중단 런은 빈 인계), `note`가 `"<run_status>: no candidate is forwarded from this run."`으로
시작한다 — 경계 사건이면 `"CLEANROOM_BREACH: <code> during <phase> — no candidate is forwarded from this run."`. 처분되지 않은 후보와 그 마지막 버전은 제품
`report.json`(`candidates`·`incomplete`, 09 §4.5.1)에만 있다. 완료 런의 명시적 처분과 부분 검토가 섞이지 않는다.

**생산자.** `build_handoff(record, *, snapshot: SnapshotV1, breach: CleanRoomBreachV1 | None, run_id: str, target: str, domain: str) -> dict` — `record`는 07 런 기록
(`run_status` 포함). `(record.run_status == "CLEANROOM_BREACH") ≠ (breach is not None)`이면 `ValueError`(호출자 결함). 제품 실행기는 런마다 새 출력 디렉터리에 이 파일을
`report.json` 다음에 쓴다(09 §4.5.1).

**Stage 2 로더 규칙.** 버전 문자열이 정확히 `v2`여야 한다(v1 → `HANDOFF_INVALID`). `run_status ≠ COMPLETED`이면 후보 루프를 시작하지 않고 그 사실을 판정 파일에
남긴다. `forwarded[]`의 모든 후보를 판정한다(시도 순서는 Stage 2 에이전트가 정한다).

**Stage 2의 안전 주장 범위.** Stage 2의 결론은 `forwarded` 후보에만 해당한다. 전달되지 않은 후보는 되살릴 수 없다.
Stage 2는 "저장소에 다른 취약점이 없다"를 주장하지 않는다. 그 런의 커버리지(어느 단위를 보았고 무엇을 배치하지 않았나)는 제품 `report.json`의 `coverage`에 있다.

### 4.3 출력: `stage2-verdict.json` (`opencheck.stage2-verdict.v1`, 목표)

인계 파일 옆에 쓴다. 후보마다 `{candidate_id, verdict, reason_code, attempts, event_refs[], decision_summary ≤600}`, 그리고
`counts{CONFIRMED, REFUTED, UNOBSERVABLE}`, `handoff_digest`(입력 파일 sha256).

| `verdict` | 뜻 | 조건 |
|---|---|---|
| `CONFIRMED` | 공격이 공격 유발 관측값을 냈다 | 같은 시도의 BASELINE에는 없고 PROOF에만 있는 호스트 기록 이벤트 |
| `REFUTED` | 관측 가능한 표면에서 유형에 맞는 대표 페이로드가 모두 효과를 못 냈다 | 성공을 관측할 힘이 있었다는 증거가 필요 |
| `UNOBSERVABLE` | 정보 없음. FP로 세지 않고 버리지도 않는다 | 관측값이 없거나 실행할 수 없었음 |

`reason_code`(UNOBSERVABLE일 때 필수): `NO_OBSERVABLE`, `NEEDS_DEPLOYMENT`, `NEEDS_CREDENTIALS`, `ADAPTER_MISSING`,
`SANDBOX_FAILED`, `MODEL_FAILED`, `BUDGET_EXHAUSTED`, `SNAPSHOT_MISMATCH`.

## 5. 알고리즘과 데이터 흐름

```
stage1-handoff.json ─▶ [H] 로드·검증·스냅샷 결속 ─▶ 후보마다:
  [A] Planner: 인용 locus 읽기(실행 없음) → 계획 + 다음 행동 1개(등록 템플릿 + 파라미터)
  [A] Plan Validation: 유형·안전·의도·준비 사전 점검
  [H] Admission: 정책·예산·신원 확인 → 1회용 핸들
  [H] Execution 서비스: fresh 샌드박스에서 BASELINE → PROOF 실행, 결과 그대로 수집
  [A] Evaluation: 결과 해석 → 판정 제안 또는 CONTINUE + Planner 보정 1개
  [H] 증거 하한 확인 → 판정 확정 / 하향 / 루프 계속(예산 안)
─▶ stage2-verdict.json
```

1. **[H] 로드.** 버전 문자열이 정확히 일치해야 한다. `forwarded` 항목을 엄격 파싱한다. 대상 소스가 인계 파일의 스냅샷과 다르면 시작하지 않는다.
2. **[A] 근거 확인.** Planner가 `focus`·`cited`·`link`의 노드를 스냅샷에서 읽는다. 대상 코드는 여기서 실행하지 않는다.
3. **[A]→[H] 반복.** 한 반복 = 허가된 행동 하나. 모델은 raw shell·스크립트를 쓰지 않고 호스트 등록 템플릿과 파라미터만 고른다.
4. **[H] 실행.** Execution은 모델이 아니라 결정론 호스트 서비스다. 모델 호출·재시도·의미 판단이 없다. BASELINE이 성공하지 않으면 PROOF를 돌리지 않는다.
5. **[A] 해석.** Evaluation이 판정을 제안하거나, 다음 반복에 쓸 보정 하나를 준다.
6. **[H] 증거 하한.** `CONFIRMED`는 BASELINE에 없고 PROOF에 있는 호스트 기록 이벤트를 인용해야 한다. `REFUTED`는 관측 가능성 증거를 인용해야 한다.
   못 맞추면 호스트가 `UNOBSERVABLE`로 내린다. 호스트는 판정을 올리지 않는다. 이것은 인용 확인이지 보안 판단이 아니다.
7. **[H] 종료.** 판정 확정, 또는 예산 소진(`UNOBSERVABLE/BUDGET_EXHAUSTED`).

## 6. 보안 불변식

1. 실행은 `--network=none` 격리 컨테이너에서만 한다. 사용자가 준 대상만. 운영·네트워크 대상 금지.
2. 모델이 쓴 명령을 그대로 실행하지 않는다. 등록 템플릿 + 파라미터, admission을 통과한 1회용 핸들만 실행한다.
3. 자격증명을 마운트하지 않는다. 호스트 파일시스템 쓰기 경로를 열지 않는다. 자원 한도(CPU·메모리·시간·출력 바이트)를 강제한다.
4. 모든 모델 호출은 `strict_room.strict_llm`을 거친다([08](08-budget-clean-room.md)). 라벨은 Stage 2 프롬프트에 닿지 않는다.
5. 런 간 메모리를 쓰지 않는다. 숨은 사고 대신 길이 제한된 `decision_summary`만 남긴다.
6. Stage 2는 Stage 1 산출물(`report.json`, 인계 파일)을 고치지 않는다. 자기 판정 파일만 쓴다.
7. IAST 탐침을 채택하면 실행·외부 전송 sink는 기록 후 무력화한다(실제로 수행하지 않는다).

## 7. 오류 처리

| 실패 | 동작 |
|---|---|
| 인계 파일 버전 불일치(v1 포함)·스키마 위반 | 런 전체 거부(fail-closed, `HANDOFF_INVALID`) |
| 인계의 `run_status ≠ COMPLETED` | 후보 루프를 시작하지 않고 판정 파일에 그 사실을 남긴다 |
| 스냅샷 불일치(`snapshot.tree_digest`가 대상과 다름) | 런 전체 거부 |
| 샌드박스 생성·정리 실패 | 그 후보 `UNOBSERVABLE/SANDBOX_FAILED`, 다음 후보 계속 |
| 모델 실패·무효 출력 | 재시도 1회, 그래도 실패면 `UNOBSERVABLE/MODEL_FAILED` |
| 템플릿 없음·배포·자격증명 필요 | `UNOBSERVABLE`(해당 사유). 즉흥 실행 경로를 만들지 않는다 |
| 증거 하한 미달 판정 | `UNOBSERVABLE`로 하향, 원래 제안은 `decision_summary`에 보존 |
| admission 거부 | 그 행동만 거부, 반복 1회 소비, Planner에 거부 코드 전달 |
| (Stage 1 생산자) `run_status`와 `breach`가 어긋난 `build_handoff` 호출 | `ValueError`(호출자 결함) |

## 8. 다른 모듈과의 인터페이스

- **의존:** 07(런 기록, 터미널 기록, `RunStatus` → 전달 집합), 04(`link`·`gate`·`cited`·`support_extra`·`unresolved`의 모양), 06(판정·역추적 어휘), 09(retained 상수 —
  밴드·`rank_tier`는 dev 채점 전용이라 인계에 없다), 01(스냅샷 신원), 08(클린룸·예산).
- **제공:** 09에 판정 파일. 채점은 관측 가능 부분집합(`CONFIRMED`·`REFUTED`)에서 precision을 내고 `UNOBSERVABLE`은 별도 개수로 보고한다(오탐·미탐으로 세지 않음).
- 인계 파일 생성 코드(`stage1_run.py`)는 09의 평가 디렉터리에 있지만 파일 계약은 이 모듈이 소유한다. 필드를 바꾸면 이 문서를 먼저 고친다.

## 9. 테스트 시나리오

**오프라인 (가짜 에이전트, 실행 없음).**
- (S1-09 생산자, `tests/evaluation/test_stage1_run.py`) retained(`stands`, `forwarded_refine_exhausted`)와 비-retained(`suppressed`, `inconclusive`)가 섞인 가짜 완료 런 기록
  → `forwarded` = retained 집합(09 상수), candidate_id 순, `counts.not_forwarded`에 비-retained, `undisposed = 0`. 키 집합·순서가 §4.2 표와 정확히 같다(최상위와 항목).
  v1을 처분하고 v2에만 `SAFE` 역추적·`weaken`이 있는 후보 → 항목의 `version = 1`, `backtrace_verdict`·`critique_verdict`가 v1의 값. REFINE이 `AGENT_PROPOSED`로 바꾼
  v2를 처분한 후보 → `grade = AGENT_PROPOSED`. 마지막 라운드가 `failed`인 버전을 `stands_conservative`로 처분한 후보 → `critique_verdict = "failed"`, 라운드가 없는 버전 →
  `null`. 항목에 `confidence_band`·`rank_tier` 키가 없다. 항목의 `link`·`support_extra`·`gate`·`unresolved`·`cited`가 런 기록의 그 버전 `candidate`(04 `CandidateV1`)와 JSON
  왕복으로 같다. `snapshot.tree_digest`가 01 `pin_snapshot` 값과 같다.
- (S1-09) 완료되지 않은 런: 가짜 recon 실패 → `run_status=RECON_FAILED`, `forwarded=[]`, `counts.records=0`. 가짜 경계 사건(retained 기록 하나 이상) → `CLEANROOM_BREACH`,
  `forwarded=[]`, `note`가 `CLEANROOM_BREACH:`로 시작, retained 기록도 `not_forwarded`. 가짜 예산 거부 → `BUDGET_EXHAUSTED`, `forwarded=[]`, 처분된 retained 기록도
  `not_forwarded`, `undisposed`가 처분되지 않은 후보 수, `note`가 `BUDGET_EXHAUSTED:`로 시작. `run_status`와 `breach`가 어긋난 호출 → `ValueError`.
- (S2-2) 로더: S1-09 생산자 출력 통과, v1 픽스처 → `HANDOFF_INVALID`, `run_status ≠ COMPLETED` 파일은 받되 후보 루프를 시작하지 않음.
- 버전 불일치·필드 누락 거부. 스냅샷 불일치 거부.
- 가짜 Planner/Validation/Evaluation과 가짜 실행 결과로 세 판정 각각 도달. 증거 하한 미달 `CONFIRMED` → `UNOBSERVABLE` 하향.
- admission이 raw shell·미등록 템플릿·네트워크 요구를 거부. 샌드박스 프로필에 `--network=none` 강제 확인(명령 조립 단위 테스트).
- 예산 소진 → `UNOBSERVABLE/BUDGET_EXHAUSTED`.

**실 실행 (opt-in, Docker, 과금).**
- 실행 환경이 있는 dev 대상(VulnPy·PyGoat)에서 Stage 1 인계 → Stage 2 판정. 사전등록 실험 유닛으로만. held-out은 사용자 확인 후.

## 10. 구현 단계

D5에 따라 Stage 1이 먼저다. 인계 파일 v2는 Stage 1 쪽 생성 코드라 S1의 Task **S1-09**에 들어간다 — Task 명세(Target / Change / Constraints / Ownership)는
[09 §10](09-scoring-experiments.md)에 하나로 있고, 아래는 그 Task의 10 쪽 acceptance다. 나머지(S2-0, S2-2~S2-5)는 S1 뒤이고, S2-0 리뷰 통과 전에는 Stage 2 코드를
쓰지 않는다.

**S2-0 실행 경계 계약.** Target: 이 문서 §4·§5·§6. Change: §3 미결정 1·2·5를 소유자 결정으로 닫고 템플릿 등록부·admission 규칙을 쓴다.
Constraints: 코드 없음, 독립 리뷰 통과. Ownership: `docs/design/10-stage2-dynamic.md`, 10 구조 페이지. Observable acceptance: 독립 리뷰 APPROVE 기록.

**S1-09의 10 부분 — 인계 파일 v2.**
- Target: `evaluation/scoring/static_domain/stage1_run.py`의 `build_handoff`(§4.2 생산자 시그니처), `HANDOFF_VERSION = "opencheck.stage1-handoff.v2"`.
- Change: §4.2의 전체 모양과 전달 규칙. v1 생성 경로(`grounding_status`·`cited_loci`·`witness_edges`·최상위 `revision`)를 지운다(호환 모드 없음).
- Constraints: provider 호출 없음(가짜 LLM·가짜 런 기록), `strict_room.py` 불변, Ownership 밖 파일 불변(09 §10과 같다). 후보별 Critique 요약 필드는 넣지 않는다(미결정 8).
- Ownership: 09 §10 S1-09와 같다(`stage1_run.py`, `tests/evaluation/test_stage1_run.py`, `tests/evaluation/test_entrypoints.py`).
- Observable acceptance: `python3 -m pytest -q -p no:cacheprovider --basetemp=/var/tmp/oc-s1/10 tests/evaluation/test_stage1_run.py tests/evaluation/test_entrypoints.py`
  통과. 그 안에 §9의 S1-09 생산자 사례 전부가 있다: 키 집합·순서가 §4.2 표와 정확히 같음, 처분한 버전의 값만 옮김(v1 처분·v2에만 `SAFE`), `critique_verdict`의
  `failed`·`null`, `confidence_band`·`rank_tier` 없음, candidate_id 순, `link`·`support_extra`·`gate`·`unresolved`·`cited` JSON 왕복 동일, 네 정지 상태의 빈 `forwarded`와 `counts`·`note`, 어긋난 `breach` → `ValueError`. 진입점 회귀 테스트가 고정한
  `stage1-handoff.json` 키 경로 집합이 §4.2와 같다. `grep -n "stage1-handoff.v1\|witness_edges\|grounding_status" evaluation/scoring/static_domain/stage1_run.py`가 아무것도
  내지 않는다.

**S2-2 로더와 판정 스키마.** Target: 새 패키지(경로는 S2-0에서 정한다). Change: 인계 로더(v2만), `stage2-verdict.json` 모델, 증거 하한 확인 함수.
Constraints: 순수 함수, 실행 없음. Observable acceptance: §9 오프라인 로더·하한 테스트 통과.

**S2-3 역할 wire와 루프 (가짜).** Change: Planner/Validation/Evaluation 프롬프트·파서, 호스트 루프, 예산. Constraints: `strict_room`만, 주입된 `llm`.
Observable acceptance: 가짜 에이전트로 세 판정과 예산 소진 경로 테스트 통과.

**S2-4 샌드박스 실행 서비스.** Change: admission, 1회용 핸들, `--network=none` 실행, BASELINE/PROOF 수집. Constraints: 실제 Docker 테스트는 opt-in.
Observable acceptance: 격리 프로필 단위 테스트 + opt-in 스모크 1건.

**S2-5 E2E 실험.** Change: 사전등록 실험 유닛, dev 대상 실행, 결과 기록. Observable acceptance: 실험 표에 터미널 행.

## 11. 완료 기준

- S1-09가 S1과 함께 머지되면: `stage1_run.py`가 v2만 쓰고 §10의 10 쪽 acceptance가 통과한다.
- S2-0 리뷰 통과 전: 이 문서가 미결정을 목록으로 갖고, Stage 2 구현을 주장하지 않는다.
- Stage 2 구현 완료 시: S2-2~S2-4 오프라인 테스트, ruff, `git diff --check` 통과. opt-in 샌드박스 스모크 통과. 사전등록 E2E 실험이 터미널 기록을 남긴다.
- 리빙 문서 두 개와 10 구조 페이지가 상태를 반영한다.

## 12. 결정 기록

**D5: Stage 1 먼저, Stage 2는 나중.** Stage 2 전까지 Stage 1은 FP가 많은 출력을 정직하게 내고 "최종 판정"이라 주장하지 않는다.
버린 대안: Stage 1과 Stage 2를 함께 구현. 실행 경계 계약 없이 실행 경로를 만들게 된다.

**정밀도 책임 = Stage 2.** 근거: 라벨 파일만 읽혀도 정적 발굴은 수정 전후를 3/9쌍만 구분했다
([EXP-0021](../development/experiments/units/EXP-0021-rpb-dev-detect-given-read.md), [PITFALLS 측정-12](../../PITFALLS.md#측정-12)).
FP는 동적 실험이 관리하고 그래프는 맥락을 관리한다([PITFALLS 역할분할-5](../../PITFALLS.md#역할분할-5)).
버린 대안: Stage 1의 결정론 grader·결정론 기각 검증기가 FP를 정하는 설계. 핵심 원칙 밖이다.

**판정 3분류, `UNOBSERVABLE`은 FP가 아니다.** 근거: 실패한 블랙박스 공격은 "관측했는데 효과 없음"과 "관측할 수단이 없음"을 섞는다
([stage2-legacy heldout-dynamic-verification](../references/stage2-legacy/heldout-dynamic-verification/detailed-spec.md)). 버린 대안: CONFIRMED/NOT_CONFIRMED 2분류.

**안전 주장은 전달된 후보에만.** 근거: Critique가 죽인 후보는 Stage 2가 볼 수 없어 복구할 수 없다. 그래서 kill은 Analysis가 반박을 인정한 뒤의 처분뿐이다(07 하네스).
버린 대안: Stage 2가 저장소 전체 안전을 보고.

**확정의 중심은 에이전트 + 런타임 증거.** 근거: 런타임 없이 에이전트가 확정한 실험은 동작했지만(DVNA 3건 CONFIRMED·2건 유보,
[EXP-0009](../development/experiments/units/EXP-0009-dvna-agent-judgment-noiast.md); PyGoat 7/7,
[EXP-0010](../development/experiments/units/EXP-0010-pygoat-agent-judgment-noiast.md)) 판정 뒤에 런타임 근거가 없어 과확신 위험이
구조적으로 남았다. 그래서 Stage 2는 에이전트가 판단하되 호스트 기록 이벤트를 인용해야 한다. 버린 대안: 결정론 호스트 오라클이 판정
(유형마다 오라클이 필요하고 임의 저장소에 이식되지 않는다).

**하드닝된 역할.** 근거: Co-RedTeam 원형 루프를 임의 OSS에 안전하게 쓰려고 모델의 raw shell 작성을 없애고 Execution을 결정론 서비스로
바꿨다([stage2-legacy agents](../references/stage2-legacy/agents/README.md)). 버린 대안: 모델이 쓴 스크립트를 샌드박스에서 그대로 실행.

**D6과의 관계.** Stage 1에 독립 검증 에이전트를 두지 않는다(보류). Critique가 도구로 읽은 범위의 한계가 남고, 그 몫도 Stage 2가 진다.

**인계 v2 = 처분한 버전, 런 상태, 빈 인계(완료가 아니면).** 근거: 독립 리뷰 M6 — v1은 런 완료 여부를 키로 표현하지 못했다(`counts`로 런 실패를 추정하면 빈 결과와
실패가 구분 안 됨). S1에서 버전이 여럿이 되므로 Stage 2가 받는 주장은 Orchestration이 처분한 그 버전 하나다(소유자 확인 사항 29: 처분은 Critique가 본 버전에서). 소비자가
없으므로 v1 호환을 두지 않는다. 버린 대안: v1에 키 덧붙이기(버전 문자열이 같은데 모양이 달라짐), 모든 버전을 싣기(Stage 2가 어느 주장을 시험하는지 흐려짐),
v2에 런 커버리지 요약 싣기(의무 대조표가 사라져 요약할 대상이 없고, 커버리지 목록은 보고에 있다), 비용 중단 런의 마지막 수락본 전달(소유자 확인 사항 7).

**인계 v2는 에이전트가 쓴 값과 기록된 판정만 싣는다(gate 1 리뷰 H8·H12·H9).** v2 초안의 `confidence_band`(09 `post_confidence` — `weaken`이면 한 단계 내림)와
`rank_tier`(역추적 `SAFE` → 1)는 dev 채점 규칙을 제품 산출물의 확신도·우선순위로 내보냈다(결정사항 §2.4: 보안 판단과 우선순위는 에이전트의 것). 둘을 빼고, 처분한 버전의
등급과 Critique 판정·역추적 결과를 그대로 옮긴다. 시도 순서는 Stage 2 에이전트가 정한다. `critique_verdict`는 07의 다섯 값 어휘 + `null`이다 — `failed` 라운드의 버전을
`stands_conservative`로 넘기는 것이 정상 경로이기 때문이다. 항목의 후보 필드는 04의 유일한 버전 payload(`CandidateV1`)를 이름 그대로 옮긴다. 버린 대안: 순서 힌트로만
쓰라는 문장을 붙여 두 값 유지, `failed`를 `null`로 접기(시도가 없었다고 잘못 말한다).
