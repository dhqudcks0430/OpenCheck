# 09-scoring-experiments — 채점과 실험 (L4)

## 1. 목적과 책임

이 모듈은 파이프라인이 낸 결과를 **라벨과 비교해 잰다**. 세 부분이다. (1) `ScoringV1`: 예측을 라벨에 1:1로
매칭해 precision·recall을 내고, Critique 전(pre)·후(post)를 같은 후보 신원으로 비교한다. (2) 실험 규율: 사전등록,
`PLANNED` → terminal 기록, `NOT_MEASURED`를 0으로 쓰지 않기, held-out 보호. (3) 두 실행기(제품 `stage1_run.py`, dev 벤치마크
`e2e_vulnpy_sqli.py`)의 보고 계약과 채점 다리.

**단계 표시.** 매칭·지표·ablation(§4.1–§4.3)과 단계 ①의 분류 상수·순위 키·밴드 표·보고 모양은 구현됐다. S1에서 이 모듈의 몫은 **S1-09**(10과 함께)다:
채점 다리를 새 런 기록(후보 버전·처분)에 맞추고, 두 보고를 §4.5의 S1 모양으로 바꾸고, 진입점 회귀 테스트를 새 경로로 다시 쓴다. 코퍼스 라벨 어댑터는 S1 밖이다.

이 모듈은 **에이전트가 아니고 보안 판단도 하지 않는다.** 파이프라인 안의 판단(후보·등급·처분)은 전부 에이전트가 이미
끝낸 뒤다. 채점은 파이프라인 밖의 dev 평가이며 결정론이다. 채점 결과가 파이프라인 동작(배치·프롬프트·판정)에 거꾸로
들어가지 않는다. 최종 TP/FP 확정은 Stage 2(10)의 몫이고, 여기 숫자는 "라벨 위치에 맞는 클래스 후보가 있었나"다.

## 2. 범위

**포함.**
- `evaluation/scoring/static_domain/scoring.py`: 매칭·지표·ablation.
- `evaluation/scoring/static_domain/pipeline.py`의 채점 다리(`run_to_ablation`, `_GRADE_BAND`, `_WEAKEN`, `band_reachability`)와 보고 조각 함수.
  같은 파일의 `PhasedLlm`·`run_pipeline`은 07(S1-07), `breach_of`는 08이 소유한다.
- 두 보고 계약: 제품 Stage 1 실행기 `stage1_run.py`의 `report.json`(§4.5.1)과 dev 벤치마크 E2E 실행기 `e2e_vulnpy_sqli.py`의
  `report.json`(§4.5.2). 이름은 같지만 서로 다른 계약이다. 두 실행기의 CLI·종료 코드도 여기서 정한다.
- retained 분류 상수(Stage 1 채점과 인계 파일 전달 집계가 같이 쓰는 하나).
- 실험 규율의 채점 쪽 규칙. 유닛·레지스트리 도구 자체는 [infra/experiment-registry.md](infra/experiment-registry.md)가 소유한다.

**제외.**
- `stage1-handoff.json` 형식 — [10](10-stage2-dynamic.md).
- 클린룸 호출, 런 토큰 상한, `BudgetReportV1` — [08](08-budget-clean-room.md). terminal disposition 어휘, 런 기록, `RunStatus` — [07](07-orchestration.md).
- 커버리지 목록 `CoverageListV1` — [03](03-recon-coverage.md). 09는 그대로 싣기만 한다.
- CWE 분류표 자체(`core/cwe_view1003_classes.py`). 09는 `cwe_compatible`을 소비만 한다.
- held-out 실행. 매니페스트와 소유자 확인이 있을 때만 별도 유닛으로 연다.

## 3. 현재 상태와 목표 간극

**구현됨 (`21a3d017`).**
- `score`, `score_ablation`, `dedup`, 최대 카디널리티 사전식 최소 매칭, Wilson 95% 구간, `rank_key`와 `ScoreV1.by_rank_tier`,
  `metrics_by_rank_tier`. 테스트 `tests/evaluation/test_static_domain_scoring.py`.
- retained·killed·abstained 분류 상수 하나(`scoring.py`의 `RETAINED_DISPOSITIONS` 등; retained = `stands`·`stands_conservative`·`forwarded_refine_exhausted`,
  import 시 세 집합의 합 = `TerminalDisposition` 검사). `pipeline.py`·`stage1_run.py`가 import한다.
- 채점 다리 `record_to_ablation(record: TerminalRecordV1)`: pre 밴드 = `_GRADE_BAND[record.frozen_baseline.grade]`(`_GRADE_BAND = {INFERRED: MEDIUM,
  AGENT_PROPOSED: LOW}`), pre 적격성 = `frozen_baseline.grounding_status == "GROUNDED"`, post 밴드 = baseline 밴드에서 `critique_verdict == weaken`이면 한 단계
  내림, `rank_tier = 1 if record.backtrace_verdict == "SAFE"`(단계 ③에서는 Analysis 루프 안 역추적). `band_reachability()`가 HIGH를 `UNREACHABLE_WITNESS_FREE`로 낸다.
- `run_pipeline(..., budget, max_rounds, refine_harness)`이 `build_floor` 단위로 단계 ③ 루프를 돈다. 테스트 `tests/evaluation/test_pipeline.py`.
- 두 실행기의 단계 ① 보고 모양(`run_status ∈ {COMPLETED, CLEANROOM_BREACH}`, `breach`, `max_rounds`, `budget`(Analysis 호출 수), `refine_calls`, `rounds`,
  `band_reachability`, phase 세 개의 `PhaseTokens{calls, tokens, calls_without_usage}`), 제품 CLI의 `--budget`·`--max-rounds`와 종료 코드 0/1/2, 벤치마크 CLI의
  `--max-rounds`(필수)·`--budget`·`--prereg-unit`·`--run-id`. 테스트 `tests/evaluation/test_stage1_run.py`, `test_e2e_report.py`, 진입점 게이트 `test_entrypoints.py`.
- dev E2E 2회 봉인(REFINE 없음): [EXP-0022](../development/experiments/units/EXP-0022-vulnpy-sqli-pipeline-v1-e2e.md)
  (`sda-pipeline-v1-sqli-e2e-20261117-213512`)와 [EXP-0023](../development/experiments/units/EXP-0023-vulnpy-sqli-pipeline-v1-md-knowledge.md)
  (`…-20261117-232435`, baseline EXP-0022). 둘 다 pre = post = 2 TP / 0 FP / 1 FN. 두 유닛은 런 뒤에 **사후 등록**됐고, 런 전
  사전등록 원문은 `e2e_vulnpy_sqli.py` 모듈 docstring에 있다(유닛이 그 사실을 적는다). 단계 ③ 경로의 과금 런은 없다.

**S1 목표와의 간극.**
- 채점 다리가 `TerminalRecordV1.frozen_baseline`·`grounding_status`·`backtrace_verdict`를 읽는다. S1에서 그 필드는 없다: 인용 검사를 통과하지 못한 버전은
  기록되지 않으므로 모든 버전이 인용 검사를 통과한 버전이고, 등급은 버전마다 있으며(소유자 확인 사항 26), 역추적은 Critique 라운드의 기록이다.
- 보고에 recon·Orchestration phase, 런 상태 다섯 값, 커버리지 목록, 처분 이유, 런 토큰 상한이 없다. `budget`·`max_rounds`·`refine_calls`·`rounds`는 S1에서 사라지는
  기계장치의 값이다.
- 두 실행기가 `budget: int`·`max_rounds`를 받고 `PLAYBOOK_BY_DOMAIN`으로 playbook을 직접 읽는다.
- 진입점 게이트(`test_entrypoints.py`)가 단계 ③ 턴 계약의 가짜 응답과 프롬프트 바이트를 고정한다.
- 코퍼스 라벨 어댑터가 없다. 라벨은 `e2e_vulnpy_sqli.py`의 손 라벨 3개뿐이다(S1 밖).

**재사용·변경·삭제 (S1).** 재사용: 매칭·지표·`score_ablation`의 arm 계산, 분류 상수, `rank_key`, `_GRADE_BAND`·`_WEAKEN`·`band_reachability`, 출력 디렉터리 규칙.
변경: `AblationCandidateV1`에서 `baseline_grounded` 삭제(pre 적격성 = 모든 후보), 채점 다리를 `run_to_ablation`으로, 두 보고와 두 CLI(§4.5).
삭제: `record_to_ablation`·`records_to_ablation`, `rounds_summary`, `phase_tokens`·`tokens_status`(08 `BudgetReportV1`이 대신한다), 보고의 `max_rounds`·`budget`(int)·
`refine_calls`·`rounds`·`tokens{...}`·`tokens_by_phase`·`preregistration`, CLI `--budget`·`--max-rounds`, 단계 ③ 진입점 고정값.

## 4. 입력·출력 계약

### 4.1 `ScoringV1` 타입 (`scoring.py`)

| 타입 | 필드 | 규칙 |
|---|---|---|
| `scoring.CandidateV1`(채점용 투영. 04의 `core.discovery.CandidateV1`와 **다른 타입**이다. 이 문서는 늘 `scoring.` 접두어로 부른다) | `candidate_id`, `domain`, `file`, `entry`, `focus_line`, `line_span: (lo, hi)`, `cwe_ids`(1..16, 중복 금지), `confidence: HIGH\|MEDIUM\|LOW`, `rank_tier: 0\|1`(기본 0) | `lo ≤ focus_line ≤ hi` |
| `LabelV1` | `label_id`, `domain`, `file`, `entry`, `focus_span: (lo, hi)`, `cwe` | `lo ≤ hi` |
| `MetricsV1` | `tp`, `fp`, `fn`, `precision`, `recall`, `precision_ci95`, `recall_ci95` | 분모 0이면 값·구간 모두 `None` |
| `ScoreV1` | `overall`, `by_threshold{HIGH,MEDIUM,LOW}`, `by_domain{<domain>}`, `by_rank_tier{"0","1"}`, `assigned: ((candidate_id, label_id), …)` | `assigned`는 candidate_id순. 모든 분할 값은 `MetricsV1` |
| `AblationCandidateV1` | 채점 필드 + `baseline_confidence`, `post_confidence`, `disposition` | retained면 `post_confidence` 필수, 아니면 `None` |
| `AblationV1` | `pre`, `post`, `suppressed_pos`, `suppressed_nonpos`, `abstention_count` | — |
| `AblationDisposition` | 07 `TerminalDisposition`의 재export (값을 여기서 다시 적지 않는다) | 정의는 [07](07-orchestration.md) §4 하나(코드는 import한다) |

disposition 분류(09가 소유): **retained**(post 예측, Stage 2로 전달) = `stands`·`stands_conservative`·`forwarded_refine_exhausted`,
**killed** = `suppressed`, **abstained** = `inconclusive`. 분류는 `scoring.py`의 상수 하나(`RETAINED_DISPOSITIONS`, `KILLED_DISPOSITIONS`,
`ABSTAINED_DISPOSITIONS`)이고 `pipeline.py`·`stage1_run.py`는 이것을 import한다(로컬 `_RETAINED` 금지). 그래서 **`run_status == COMPLETED`인
런에서** 채점의 post 집합과 인계 파일의 `forwarded` 집합이 정의상 같다. 완료되지 않은 런은 둘 다 없다: 벤치마크는 채점하지 않고(§4.5) 인계는 retained
기록이 있어도 `forwarded = []`다(10 §4.2). 세 집합의 합은 `TerminalDisposition` 전체와 같아야 한다(import 시 검사). 07이 새
disposition을 추가하면 이 셋 중 하나로 분류하는 변경이 같은 변경에 들어가야 한다. 분류되지 않은 값은 실패한다(fail-closed).

### 4.2 매칭 규칙

- 매칭 가능 쌍 ⇔ 같은 `domain` ∧ 같은 `file` ∧ 같은 `entry` ∧ `label.focus_span` 안에 `focus_line` ∧ 후보 `cwe_ids` 중
  하나가 라벨 `cwe`와 View-1003 호환(`cwe_compatible`: 같은 id, 같은 클래스, 또는 조상/자손. 분류표 밖 id는 같은 id끼리만,
  catch-all 클래스 `OTHER-WEAKNESS`는 다른 id와 절대 호환 안 됨).
- **순위 키 하나.** `rank_key(c) = (밴드 내림, rank_tier 오름, candidate_id 오름)`. 매칭 간선 정렬과 dedup 동점 처리가 이 키 하나를 쓴다
  (다른 곳에 다른 동점 규칙을 두지 않는다).
- 간선 정렬: (span 겹침 내림, `rank_key`, label_id 오름).
- 최대 매칭 크기를 먼저 구하고(Kuhn), 정렬 순서대로 간선을 하나씩 고정하되 고정 뒤에도 최대 크기가 유지될 때만 고정한다.
  결과는 최대 카디널리티이면서 그 순서로 사전식 최소인 유일한 1:1 매칭이다.
- dedup 키 = (`domain`, `file`, `entry`, `focus_line`, 정렬된 CWE 집합). 같은 키 중 `rank_key`가 가장 작은 하나를 남긴다(= 높은 밴드, 같으면
  tier 0, 같으면 작은 candidate_id).
- TP = 매칭 수, FP = dedup 뒤 미매칭 예측, FN = 미매칭 라벨. 중복 candidate_id·label_id는 `ValueError`.
- **순서: arm 적격성 → dedup → 분할 → 매칭.** dedup은 arm마다 그 arm의 적격 예측 전체에서 한 번 한다. `by_threshold[t]`(밴드 ≥ t, 누적 부분집합),
  `by_domain[d]`, `by_rank_tier[k]`는 dedup이 남긴 집합의 부분집합을 **같은 라벨 전체**(by_domain은 그 도메인 라벨)에 다시 매칭한 결과다.
  그래서 `by_rank_tier."0"`과 `."1"`의 recall 분모는 둘 다 라벨 전체이고 둘의 tp를 더해도 `overall.tp`와 같다는 보장이 없다(분할 지표는
  합산하지 않는다). 비어 있는 tier는 tp=fp=0, fn=라벨 수다.

### 4.3 Critique ablation (`score_ablation`)

- **pre arm** = 런의 모든 후보의 **버전 1**(Analysis가 처음 낸 `emit`). 밴드는 `baseline_confidence`(버전 1의 등급). 버전은 인용 검사를 통과해야만 기록되므로
  (04, 07) pre 적격성에 따로 조건이 없다. Critique·REFINE 뒤 일이 pre 예측을 소급 제거하지 못한다.
- **post arm** = retained disposition만. 밴드는 `post_confidence`(처분한 버전에서, §4.4).
- FN은 매칭 안 된 라벨 수로 라벨당 1회다. abstention(`inconclusive`)은 post에서 FP·FN을 만들지 않고 `abstention_count`로 따로 센다.
- `suppressed_pos` = pre에서 라벨을 배정받은 suppressed 후보 수(TP를 죽임). `suppressed_nonpos` = pre dedup에 남았지만
  배정받지 못한 suppressed 후보 수. dedup으로 접힌 suppressed 후보는 어느 쪽에도 세지 않는다. 어느 후보가 남고 배정받는지는 §4.2의
  `rank_key` 하나로 정해진다.
- **arm별 분할.** pre arm에서는 모든 예측의 `rank_tier`가 0이다(역추적은 Critique가 하므로 버전 1 뒤에 나온다 — pre arm에 Critique의 신호를 넣지 않는다).
  post arm은 처분한 버전의 마지막 Critique 라운드의 역추적으로 tier를 정한다(§4.4). 밴드도 arm마다 다르다. 단계 ③ 코드(Analysis 루프 안 역추적)에서는 두 arm의
  tier가 같았다 — S1 전 기록은 그 규칙으로 채점된 것이고 다시 채점하지 않는다.

### 4.4 채점 다리 (`pipeline.py`)

`run_to_ablation(record) -> list[AblationCandidateV1]` — `record`는 07의 런 기록(`run_pipeline`이 돌려주는 값, [07](07-orchestration.md) §4). `run_status ==
COMPLETED`인 런에서만 부른다(아니면 `ValueError`, 호출자 결함). 처분된 후보마다 하나를 만든다. 읽는 값은 07 런 기록의 다음뿐이다:
후보의 버전 목록(버전마다 04 `CandidateV1`의 `domain`·`cwe`·`entry`·`focus`·`grade` — `versions[i].candidate.<필드>`), 07 터미널 기록 `{candidate_id, unit_id, disposition, version, grade, why, critique_verdict}`,
그 후보의 Critique 라운드(`version`, `verdict`, 06 역추적 기록의 `result`).

- `baseline_confidence = _GRADE_BAND[versions[0].candidate.grade]`. `_GRADE_BAND = {INFERRED: MEDIUM, AGENT_PROPOSED: LOW}`가 witness-free 값이다. `OBSERVED` 키도
  legacy 표도 없다. 옛 봉인 기록(`results/` 원본 JSON)은 역사 기록이고 이 다리로 다시 읽지 않는다(재채점 경로 없음). 새 런의 `by_threshold.HIGH`에는 예측이 없다.
  지표 정의는 바꾸지 않는다: `precision = None`(분모 tp+fp = 0), `recall`은 라벨이 하나 이상이면 **0.0**(모든 라벨이 그 임계에서
  미매칭), 라벨이 없을 때만 `None`. 밴드 도달 가능성은 지표와 섞지 않고 보고의 `band_reachability`로 따로 적는다(§4.5). 그 값은 상수가 아니라
  `pipeline.band_reachability()`가 `_GRADE_BAND.values()`에서 계산한다.
- `post_confidence`: retained일 때만. 출발 밴드는 **처분한 버전의 등급** `_GRADE_BAND[terminal.grade]`이고(소유자 확인 사항 27 — 등급은 신원이 아니고 버전마다
  Analysis가 정한다), `terminal.critique_verdict == weaken`이면 한 밴드 내림(`HIGH→MEDIUM→LOW→LOW`). 아니면 `None`. `critique_verdict`는 07이 기록한 **처분한
  버전**에 대한 마지막 Critique 판정이다. 그 버전이 Critique를 받은 적이 없으면 `null`이고 그때는 출발 밴드 그대로다(다른 버전의 판정으로 내리지 않는다).
- `rank_tier = 1` ⇔ 처분한 버전(`terminal.version`)에 대한 마지막 Critique 라운드의 역추적 `result == "SAFE"`, 아니면 0(그 버전에 Critique나 역추적이 없으면 0 —
  다른 버전의 `SAFE`가 처분한 버전을 강등하지 않는다). post arm 값이고 pre arm은 0이다(§4.3). 역추적 강등은 **순위 tier**다. 밴드·`confidence`·등급·disposition·
  pre/post 적격성을 바꾸지 않는다. 채점에서 쓰는 곳은 §4.2의 `rank_key`(dedup 동점·간선 순서)와 `by_rank_tier` 분할 지표뿐이다.
- **`baseline_confidence`·`post_confidence`·`rank_tier`는 dev 채점 arm에만 있다.** 제품 산출물(`stage1-handoff.json` v2, 제품 `report.json`)에는 이 밴드·tier가
  없고 이 규칙으로 계산한 값을 싣지 않는다 — `weaken` 한 단계 내림과 `SAFE` → tier 1은 채점 규칙이지 후보의 확신도나 우선순위가 아니다(결정사항 §2.4: 보안 판단과
  우선순위는 에이전트의 것, gate 1 리뷰 H8). 인계는 처분한 버전의 에이전트가 쓴 `grade`와 기록된 Critique 판정·역추적 결과를 그대로 옮기고, 그것이 시도 순서에 어떻게
  작용할지는 Stage 2 에이전트가 정한다(10 §4.2). Stage 1 안에서는 어떤 스케줄도 바꾸지 않는다.
- 위치 = 버전 1의 `focus.file`, `line_span = (focus.line, focus.line)`, `cwe_ids = (cwe,)`. 신원 여섯 필드(domain, claim_kind, cwe, entry, focus, claim)는 버전 사이에
  바뀌지 않으므로(04 REFINE 검사) 버전 1의 값이 곧 처분한 버전의 값이다.
- 후보 관문 필드(`gate`)·연결(`link`)·`unresolved`·처분 이유(`why`)는 **채점하지 않는다**(라벨에 대응 값이 없다). 보고의 `candidates[]`·`records[]`에는 그대로 실린다.
- `entry` 철자 = `"<entry.file>::<entry.func>"`, `func`가 `null`이면 `"<entry.file>"`. 라벨 어댑터도 같은 철자를 쓴다.

### 4.5 보고 (`report.json`) — 두 계약

같은 파일 이름을 쓰는 두 실행기가 있고 계약이 다르다. 공통 규칙: 지표가 생성되지 않으면 값은 `null`이고 상태 문자열
`NOT_MEASURED`를 함께 둔다(0으로 쓰지 않는다). 역할 귀속은 늘 호출자가 넘긴 **명시 phase 태그**(07 `CallPhase` 다섯 값: `recon`, `analysis_initial`,
`analysis_refine`, `critique`, `orchestration`)로 한다(프롬프트 정규식 추측 금지).

**공통 조각 (두 보고가 같은 모양으로 쓴다).**

```
Snapshot     = {"repo": str, "revision": str | null, "tree_digest": str}                     # 01 SnapshotV1에서
RunStatus    = "COMPLETED" | "RECON_FAILED" | "CLEANROOM_BREACH" | "BUDGET_EXHAUSTED" | "ORCHESTRATION_FAILED"   # 07
Breach       = null | {"code": "SURFACE" | "TOOL_USE_DETECTED", "phase": <CallPhase>,
                       "call_index": int, "session_id": str}      # 07 CleanRoomBreachV1 그대로
BandReach    = {"HIGH": "REACHABLE" | "UNREACHABLE_WITNESS_FREE", "MEDIUM": ..., "LOW": ...}     # pipeline.band_reachability()
Budget       = 08 BudgetReportV1 JSON 그대로   # phase별 calls·tokens, exhausted. 모르는 값 = null, 미계량 오프라인 런 = null (0이 아님)
Sessions     = {<CallPhase>: {"runs": int, "final": int, "llm_failed": int, "context_overflow": int, "stopped": int, "rejections": int}}
Coverage     = 03 CoverageListV1 JSON 그대로   # 모든 run_status에서 만든다(03)
```

- `Budget`의 필드와 null 규칙은 08이 정한다. 09는 다시 계산하거나 0으로 채우지 않는다. 토큰 합계가 필요한 곳(실험 기록)은 phase별 `tokens`가 모두 정수일 때만
  합을 쓰고, 하나라도 `null`이면 `NOT_MEASURED`다.
- `Sessions`: phase마다 그 phase로 연 `run_session` 호출 수(`runs`, 이어 받은 세션의 다음 호출도 하나로 센다)와 끝난 방식 — 08 `SessionEndV1.status`(`final`·
  `llm_failed`·`context_overflow`), 그리고 런 정지(예산·경계 사건)로 끝나지 못한 호출 `stopped` — 와 그 호출들에서 세션에 붙은 거부 항목 수(`rejections`). 다섯
  phase 키가 늘 있고 호출이 없으면 모두 0이다. 값은 런 기록 `budget`의 `sessions`(08 `BudgetReportV1.sessions`, `SessionLogV1` — 08 `run_session`이 반환 직전에 남긴
  행과 07 정지 처리기의 `stopped` 행)에서만 센다. 역할 결과(04 `rejections` 감사 목록 등)에서 다시 세지 않는다. `rejections`는 반환된 호출(`stopped`가 아닌 행)의
  `SessionEndV1.rejections` 합이다 — 러너 거부(`TURN_MALFORMED` 등)와 역할 검사 거부를 모두 센다.
- `Budget.by_phase.calls`는 러너에 돌아온 응답 수이고 경계 사건 호출은 들어가지 않는다(08 §4.6). 경계 사건 호출까지 센 실제 호출의 주인은 러너 어댑터의 호출
  기록이다: dev 보고는 그 기록 전체를 `calls[]`로 싣고(경계 사건 호출은 `ok: false`, `error`에 그 코드), 두 보고의 `breach.call_index`가 그 기록의 번호다.
- **완료되지 않은 런.** `run_status ≠ COMPLETED`이면 두 보고 모두 채점하지 않고(`ablation = null`, `ablation_status = "NOT_MEASURED"`), 그때까지 만든 터미널 기록
  (`records`), 받아들인 모든 후보 버전(`candidates`), 처분되지 않은 후보 id(`incomplete`)를 싣는다. 인계는 비어 있다(10). `breach`는 `CLEANROOM_BREACH`일 때만 차 있다.
  `COMPLETED` 런은 `incomplete = []`다(07: 처분되지 않은 후보가 있으면 `close_run`이 거부된다).
- **런의 담당.** 제품 런은 담당 하나다(03). 두 보고의 최상위 `domain`은 그 담당 문자열 하나다. 섞인 카탈로그는 실행기가 호출 전에 거부한다(소유자 확인 사항 20).

#### 4.5.1 제품 Stage 1 보고 (`stage1_run.py`)

라벨·ablation이 없다(제품 실행기는 채점하지 않는다). 키는 이 순서이고 그 밖의 키는 없다:

```
{"run_id": str, "mode": "dry" | "real", "domain": str, "target": str, "wall_seconds": float,
 "snapshot": Snapshot, "run_status": RunStatus, "breach": Breach,
 "run_tokens": int | null, "band_reachability": BandReach, "budget": Budget, "sessions": Sessions,
 "recon_plan": ReconPlanV1 JSON | null, "coverage": Coverage,
 "records": [07 TerminalRecordV1 JSON, ...], "candidates": [07 런 기록의 후보 JSON, ...], "incomplete": [str, ...]}
```

- `recon_plan`은 03이 받아들인 계획 그대로이고, 받아들인 계획이 없는 런(`RECON_FAILED`, recon 중 정지)은 `null`이다. `records`는 처분 순, `candidates`·`incomplete`는
  candidate_id 순이다. `candidates`의 각 항목은 07 런 기록의 후보 그대로(모든 버전, Critique 라운드, REFINE 라운드의 받아들인 응답)다.
- **실행기.** `run_stage1(target: Path, out_dir: Path, *, mode: "dry" | "real", run_tokens: int | None) -> Stage1ResultV1`,
  `Stage1ResultV1 = frozen dataclass {handoff: dict, run_status: RunStatus, breach: CleanRoomBreachV1 | None}`. 먼저 인자를 확인한다: `run_tokens`는 `None`이거나
  1 이상의 int(bool 아님)이고, `mode == "real"`이면 `None`일 수 없다(과금 런은 상한 필수, 08) — 어기면 디렉터리를 만들기 전에 `ValueError`. 그다음 어떤 호출도 하기 전에
  `mkdir(parents=True, exist_ok=False)`로 출력 디렉터리를 만든다. 경로가 이미 있으면(빈 디렉터리·파일 포함) `Stage1OutputError`로 거부하고 아무것도 쓰지 않는다
  (기본 경로는 실행 시각이 든 새 `results/stage1/<target>-<stamp>/`). harness·playbook은 02 `load_harness`·`load_playbook`으로 읽고, `RunBudget(run_tokens, context_tokens=MODEL_CONTEXT_TOKENS,
  reply_reserve_tokens=REPLY_RESERVE_TOKENS)`(08 §4.6의 유일한 값 출처, CLI로 바꾸지 않는다)를 만들어 07 `run_pipeline`에 넘긴다. `real` 모드는 어댑터를 만든 직후
  `run_pipeline` 전에 어댑터의 `preflight()`를 부른다(08 §4.1). 그 메서드는 strict_room `preflight`를 부르기 전에 08 §4.1의 operand 규칙(각 마스크·HOME·resolv 경로·
  릴리스 디렉터리 이름이 `shlex.quote(p) == p`)을 본다. 실패(`StrictRoomError` — operand 거부 포함)하면 모델 호출 없이 그 예외를 올리고 보고·인계를 쓰지 않는다(출력
  디렉터리는 남고 비어 있다). 그 새 디렉터리에 `report.json`을 **먼저** 쓰고 그다음 `stage1-handoff.json`(10 v2)을 쓴다(그 사이에 실패하면 보고만 있고 인계는
  없다). 두 파일은 완료되지 않은 런에서도 쓴다.
- **dry 모드.** 가짜 LLM이 recon에 받아들여질 빈 계획(단위 없음, 03 `ReconPlanV1` 모양)과 Orchestration `close_run`을 답한다. 사용량을 내지 않으므로 호출이 있는 phase의
  `tokens`는 08 규칙대로 `null`이다. 과금 없음.
- **CLI.** `main(argv: Sequence[str] | None = None) -> int`, 인자 `--target`(필수), `--out`, `--mode dry|real`(기본 dry), `--run-tokens N`(real에서 필수, 1 이상). 인자 오류는
  argparse 오류(종료 2, 호출 0회, 경로를 만들지 않는다). 출력 경로가 이미 있으면 1. 클린룸 preflight가 실패하면 `=== Stage 1 not started: clean room preflight failed (<StrictRoomError 메시지>) ===`
  한 줄을 쓰고 1(호출 0회, 보고·인계 없음). operand 거부면 그 메시지가 어느 경로가 셸 안전하지 않은지 이름 대므로, 사용자는 대상을 안전한 경로로 옮겨 다시 돌린다. `COMPLETED`이면 세 줄(`=== Stage 1 complete (<mode>) ===`, 처분 집계, 인계 경로)을 쓰고
  0을 돌려준다. 그 밖의 `run_status`이면 `=== Stage 1 stopped: <run_status> (<mode>) ===`, 경계 사건이면 `code=<code> phase=<phase> call_index=<n>`,
  `forwarded=0 (handoff carries no candidates)`, 보고·인계 경로를 쓰고 "complete" 줄을 쓰지 않으며 2를 돌려준다. 모듈의 `__main__` 블록은 `sys.exit(main())`이다.

#### 4.5.2 dev 벤치마크 E2E 보고 (`e2e_vulnpy_sqli.py`)

- **실행기 입력.** `main(argv: Sequence[str] | None = None) -> dict`(봉인한 보고를 돌려줌). CLI는 셋 다 **필수**다: `--run-tokens N`(1 이상, 사전등록 값),
  `--prereg-unit EXP-NNNN`(`PLANNED` 유닛), `--run-id ID`(그 유닛이 미리 고정한 run ID, §4.6). `ID`는 `sda-s1-sqli-e2e-`로 시작하고 나머지가
  `[0-9A-Za-z][0-9A-Za-z-]*`이어야 하며, 출력 디렉터리 `results/vulnpy/<ID>`가 이미 있으면 안 된다(덮어쓰지 않는다). 어기면 argparse 오류로 호출 0회에 끝난다.
  `pipeline_version = "s1"`. 출력 경로 `results/vulnpy/<ID>/`와 보고 `run_id`가 같은 값이다. 예산은 `run_tokens`와 08 §4.6 상수로 만들고(제품과 같은 출처), 어댑터를
  만든 직후 `run_pipeline` 전에 어댑터의 `preflight()`를 부른다 — 실패하면 호출 0회로 예외를 올리고 보고를 쓰지 않는다(유닛은 `NOT_MEASURED`). 모델은 `gpt-5.6-luna`/`medium`(strict_room 고정값)이고 보고에 적는다.
  모듈 docstring의 옛 no-refine 사전등록 원문은 EXP-0022·0023의 기록으로 남기고 보고에 싣지 않는다.
- 키는 이 순서이고 그 밖의 키는 없다:

```
{"run_id": str, "preregistration_unit": str, "model": str, "effort": str, "pipeline_version": "s1", "target": str,
 "wall_seconds": float, "snapshot": Snapshot, "run_status": RunStatus, "breach": Breach,
 "run_config": {"run_tokens": int}, "band_reachability": BandReach, "budget": Budget, "sessions": Sessions,
 "calls": [{"n": int, "kind": <CallPhase>, "ok": bool, "tokens": int | null, "error": str | null,
            "prompt_chars": int, "seconds": float}, ...],
 "recon_plan": ReconPlanV1 JSON | null, "coverage": Coverage,
 "records": [...], "candidates": [...], "incomplete": [...],
 "ablation": AblationV1 JSON | null, "ablation_status": "MEASURED" | "NOT_MEASURED", "labels": [...]}
```

  `ablation.pre/post`에는 `by_rank_tier`가 있다. `calls[].tokens`는 그 호출의 `LlmReply.tokens`(모르면 `null`)다.
- **완료되지 않은 런.** `ablation = null`, `ablation_status = NOT_MEASURED`이고 유닛 verdict는 `NOT_MEASURED`다(부분 기록으로 지표를 만들지 않는다). 보고는 그래도
  봉인한다(`calls[]`는 정지 호출까지). 콘솔은 `run_status=<run_status>`(경계 사건이면 `code=<code> phase=<phase> call_index=<n>`)와 보고 경로만 쓰고 tp/fp/fn 줄을 쓰지
  않는다. `cli(argv: Sequence[str] | None = None) -> int`가 `COMPLETED`이면 0, 아니면 2를 돌려주며, 모듈의 `__main__` 블록은 가져올 수 있는 모듈 객체의
  `sys.exit(cli())`다(스크립트 실행과 `python3 -m`이 한 모듈을 돌린다 — 오프라인 테스트가 `runpy`로 이 블록을 실행해 종료 코드를 확인한다).

### 4.6 실험 규율 (채점 쪽 계약)

- 실행 전에 유닛을 `PLANNED`로 만든다: run ID, 정확한 구현 커밋, baseline, 바꾼 변수, 고정 조건, 모델 역할. 벤치마크 실행기는 그 run ID를 `--run-id`로
  받아 그대로 쓴다(§4.5.2, 실행 시각으로 새로 만들지 않는다). 유닛 형식과
  검증은 [infra/experiment-registry.md](infra/experiment-registry.md)를 따른다. 같은 변수의 선례가 있으면 계보로 잇는다.
- 사전등록 항목: 가설, 대상(범위 상한), 위협모델·playbook·harness 커밋, `run_tokens`, 08 §4.6 상수 `MODEL_CONTEXT_TOKENS[<모델>]`·`REPLY_RESERVE_TOKENS`의 값과
  그 커밋(제품 경로와 같은 값 — dev 실행기도 그 상수로 예산을 만든다), 지표, 라벨과 그 근거, 알려진 한계, 중지 조건.
- terminal 갱신은 한 번이다. Analysis admission, pre/post 지표, 후보·discard·unresolved 수, 판정을 적는다. 이후 다시 쓰지 않는다.
- 측정 안 된 지표는 `NOT_MEASURED`/`INCONCLUSIVE`다. 0이 아니다. 준비 결함으로 가설을 못 쟀으면 `NOT_MEASURED`다.
- 코퍼스별로 따로 보고한다(합산 금지). VulnPy·PyGoat·BenchmarkPython·RepoPairBench dev는 `generalization: exploratory`다.
- held-out은 동결 매니페스트 + 소유자 확인 뒤에만 연다. 라벨은 예측 동결 뒤에만 채점기가 읽는다.
- raw는 `results/<target>/<run-id>/`(gitignored). 작은 요약만 `git add -f`. 미공개 raw 경로는 `results/INDEX.json`에 적는다.

## 5. 알고리즘과 데이터 흐름

1. [호스트·사람] `registry.json`에서 선례를 조회하고 유닛을 `PLANNED`로 등록한다.
2. [호스트] 실행기가 출력 디렉터리를 만들고 07 `run_pipeline`을 돈다(스냅샷 고정, recon → Orchestration 루프 → 닫기, 07). 라벨은 이 단계에 들어가지 않는다.
3. [에이전트] 파이프라인 안에서 recon·Analysis·Critique·Orchestration이 판단한다(03·04·06·07). 09는 관여하지 않는다.
4. [호스트] 런 기록을 받는다. 버전 1이 그대로 기록에 있다.
5. [호스트] `run_status == COMPLETED`이면 `run_to_ablation`으로 투영하고, 이때 처음으로 라벨을 읽어 `score_ablation`을 계산한다. 아니면 채점하지 않는다.
6. [호스트] `report.json`을 봉인한다(제품 실행기는 이어서 인계 파일을 쓴다). 실패한 호출은 `ok=false`로 남는다.
7. [사람·코디네이터] 유닛을 terminal로 한 번 갱신하고 교훈은 `PITFALLS.md`에 적는다.

## 6. 보안 불변식

- S-1 라벨은 L0–L3의 스케줄·프롬프트 구성에 영향을 주지 않는다. 예측 동결 뒤에만 채점기가 접근한다.
- S-2 분석 LLM 호출은 모두 `strict_room.strict_llm`을 거친다(대상 마스킹, 도구 차단). [08](08-budget-clean-room.md)
- S-3 채점은 결정론이다. 입력 순서가 결과를 바꾸지 않는다.
- S-4 dev 결과로 규칙·프롬프트·임계값을 다시 맞추지 않는다. 실망스러운 숫자로 재실행하지 않는다.
- S-5 held-out 대상은 매니페스트와 소유자 확인 없이 읽지 않는다.
- S-6 채점 결과는 Stage 1 출력의 신뢰도를 바꾸지 않는다. 측정은 측정일 뿐이다.

## 7. 오류 처리

| 실패 | 동작 |
|---|---|
| 중복 candidate_id/label_id | `ValueError`, 채점 중단 |
| span 역전, focus가 span 밖, CWE 중복 | 모델 검증 오류 |
| retained인데 post 밴드 없음 / 비-retained인데 있음 | 모델 검증 오류 |
| 분모 0 | 지표 `None`(0 아님) |
| 완료되지 않은 런을 `run_to_ablation`에 넘김 | `ValueError`(호출자 결함) — 실행기는 그런 런을 채점하지 않는다 |
| LLM 타임아웃·무JSON·파싱 실패 | 호출 기록 `ok=false`, 세션은 08 규칙대로(재시도 1회, 그다음 `llm_failed`). 기각으로 세지 않음 |
| 입력 준비 결함(체크아웃·intake 실패) | 유닛 verdict `NOT_MEASURED`, 고친 준비로 새 유닛 |
| 실행기 인자 오류·출력 경로 있음 | 호출 0회, argparse 오류(2) / `Stage1OutputError`(1) |

## 8. 다른 모듈과의 인터페이스

- [07](07-orchestration.md)에 의존: 런 기록(후보 버전, Critique 라운드, 세션 끝 기록, 받아들인 recon 계획), 터미널 기록 `{candidate_id, unit_id, disposition, version, grade,
  why, critique_verdict}`, `RunStatus`, `CleanRoomBreachV1`, `TerminalDisposition` 어휘(재export, 07이 단일 정의), `run_pipeline`·`PhasedLlm`.
- [06](06-critique-refine.md)에 의존: Critique 라운드의 역추적 기록 `result`(`REACHES`·`SAFE`·`UNKNOWN`).
- [08](08-budget-clean-room.md)에 의존: `strict_llm`, `RunBudget` 기본값, `BudgetReportV1`, `SessionEndV1.status` 어휘.
- [03](03-recon-coverage.md)에 의존: `CoverageListV1`, `ReconPlanV1`(보고에 그대로 싣는다).
- [02](02-threat-models.md)에 의존: `load_harness`·`load_playbook`, `meta.domain` 값이 `by_domain` 키다.
- [01](01-intake-inventory.md)에 의존: 스냅샷 신원(`repo`·`revision`·`tree_digest`).
- [10](10-stage2-dynamic.md)에 제공: `stage1_run.py`가 retained 후보만 인계 파일 v2로 넘긴다(retained 분류 상수는 이 모듈의 것 하나). `post_confidence`·`rank_tier`는 인계에 들어가지 않는다(dev 채점 전용, §4.4).
- [infra/experiment-registry.md](infra/experiment-registry.md): 유닛 형식과 생성 인덱스.

## 9. 테스트 시나리오

**오프라인(가짜 LLM, provider 호출 0회).**
- 매칭: 정확 일치, span 밖, 다른 파일·도메인·entry, CWE 비호환·조상 호환, dedup, 탐욕 소비가 카디널리티를 줄이지 않음,
  1:1, 입력 순서 무관, Wilson 값, 분모 0 → `None`, 임계 누적 부분집합, 도메인 분할, 순위 tier 분할(같은 dedup 키·같은 밴드의 tier 1 `u0000-000`과 tier 0
  `u0000-001` → `u0000-001`이 남아 라벨을 배정받음). (구현됨)
- ablation(S1-09): suppressed는 post에서 빠지고 TP/비-TP로 나뉨, inconclusive는 post에서 abstain(pre에는 남음 — 회귀로 보임), stands_conservative는 retained.
  모든 후보가 pre 예측이다(`baseline_grounded` 필드가 없음).
- 채점 다리(S1-09, 합성 런 기록): (a) 버전 1 `INFERRED`·처분 `stands` v1·Critique `stand` → pre MEDIUM·post MEDIUM. (b) v1 `INFERRED`, REFINE이 `AGENT_PROPOSED`로 바꾼
  v2를 `stands`로 처분 → pre MEDIUM·post LOW. (c) v1에 `weaken`·v2에만 `SAFE` 역추적, v1을 처분 → v1 밴드에서 한 단계 내림, tier 0. (d) 처분한 버전의 마지막
  Critique 역추적 `SAFE` → post tier 1, pre tier 0, 밴드·적격성은 tier 0과 같음. (e) 처분한 버전에 Critique 없음 → 출발 밴드 그대로, tier 0. (f) `BUDGET_EXHAUSTED` 런
  → `ValueError`. (g) 같은 완료 런의 인계 v2 항목과 제품 `report.json`에 `confidence_band`·`rank_tier` 키가 없다(dev 채점 전용).
- witness-free 밴드: `INFERRED`/`AGENT_PROPOSED`만 있는 기록 + 라벨 1개 이상 → `by_threshold.HIGH`는 tp=fp=0, fn=라벨 수, `precision=None`, `recall=0.0`.
  라벨이 0개면 `recall=None`. `band_reachability()["HIGH"] == "UNREACHABLE_WITNESS_FREE"`. `set(_GRADE_BAND) == set(get_args(ClaimedGrade))`. (구현됨)
- disposition 분류: 분류표 밖 값이 들어오면 검증 오류. 세 집합의 합 = `TerminalDisposition`. `pipeline.py`·`stage1_run.py`에 로컬 `_RETAINED`가 없음(정적 검사).
  같은 완료 런에서 post 예측 집합 = 인계 `forwarded` 집합. (구현됨, S1-09가 새 기록으로 다시 확인)
- 보고 모양(S1-09, `tests/evaluation/test_stage1_run.py`·`test_e2e_report.py`): §4.5.1·§4.5.2의 키 집합·순서·타입. (i) dry 제품 런 → `run_status=COMPLETED`, `breach=null`,
  `run_tokens=null`, `recon` phase `calls ≥ 1`·`tokens=null`, `records=[]`, `incomplete=[]`, `coverage`가 03 모양, 종료 0. (ii) 사용량이 빠진 호출 하나가 있는 완료 real 런 →
  그 phase `tokens=null`(08 규칙), 다른 phase 정수. (iii) retained 기록 하나가 이미 terminal인 뒤 Critique 호출에서 경계 사건 → 두 실행기 공통: `run_status=CLEANROOM_BREACH`,
  `breach` 채움, `records` 1개. 벤치마크만: `ablation=null`·`ablation_status=NOT_MEASURED`·콘솔에 tp/fp/fn 없음·`__main__` 종료 코드 2. 제품만: 인계 `forwarded=[]`,
  CLI 반환 2, 출력에 `Stage 1 stopped: CLEANROOM_BREACH`와 `code=`·`phase=`·`call_index=`가 있고 `Stage 1 complete`가 없음, `report.json`과 `stage1-handoff.json`이 둘 다 있음.
  (iv) 가짜 예산 거부(작은 `run_tokens`) → `BUDGET_EXHAUSTED`, `budget.exhausted=true`, 처분되지 않은 후보가 `incomplete`에, 인계 `forwarded=[]`, 종료 2. (v) recon이
  계획을 못 냄(가짜 `llm_failed`) → `RECON_FAILED`, `recon_plan=null`, `coverage`는 여전히 있음, 종료 2. (vi) `sessions`: 가짜 Analysis가 거부되는 `emit` 하나 뒤 고친
  `emit`을 냄 → `analysis_initial.rejections == 1`. 같은 세션에서 JSON이 아닌 응답 하나(러너 `TURN_MALFORMED`)를 더하면 2. 거부된 Critique 판정 하나 뒤 받아들인 판정 →
  `critique.rejections == 1`. 거부된 REFINE 답 하나 → `analysis_refine.rejections == 1`. 값은 `budget.sessions`에서 왔고 역할 반환값을 읽지 않는다. (vii) 출력 디렉터리: 이미 있는 `--out`(빈 디렉터리, 이전 인계가 든 디렉터리, 파일 각각) → 호출 0회로 `Stage1OutputError`,
  경로 불변, CLI 1. 새 디렉터리에서 보고와 인계 사이에 실패 → 보고만 있고 인계 없음. `--mode real`에 `--run-tokens` 없음 → argparse 오류, 호출 0회. 가짜 어댑터의
  `preflight()`가 `StrictRoomError` → 모델 호출 0회, 보고·인계 없음, CLI 1. real 예산의 `context_tokens`·`reply_reserve_tokens`가 08 §4.6 상수와 같고
  `reply_reserve_tokens == 16_000`. preflight operand(08 §9-13, gate 1 r2 리뷰 H5): `strict_room.preflight`·`subprocess.run`을 기록 가짜로 바꾸고 `--target`을
  `tmp_path / "my repo $(touch pwned);'x"`로 준 `main(["--target", …, "--mode", "real", "--run-tokens", "1000"])` → 반환 1, 출력 줄이 `preflight failed (`로 시작하는 이유와
  그 경로를 담음, 두 가짜 호출 0회, `pwned` 없음, 모델 호출 0회, `report.json`·`stage1-handoff.json` 없음. 같은 규칙을 dev 어댑터(`_AccountingLlm`)에서도 확인한다. 안전한
  `tmp_path / "target-1.0_x"`에서는 `strict_room.preflight`가 `(…/preflight, (str(target.resolve()),))`로 한 번 불린다.
  (viii) 벤치마크 입력: `--run-tokens`·`--prereg-unit`·`--run-id` 중 하나라도 없음, 접두어가 다른 `--run-id`, 이미 있는 출력 디렉터리 → 각각 호출 0회 argparse 오류.
  `--run-tokens 400000 --prereg-unit EXP-9999 --run-id sda-s1-sqli-e2e-20261120-000000` → `run_config.run_tokens == 400000`이 예산에 넘어감(가짜가 기록), 출력이
  `<결과 루트>/vulnpy/sda-s1-sqli-e2e-20261120-000000/report.json`이고 보고 `run_id`가 같은 값, `preregistration_unit="EXP-9999"`.
- 진입점 회귀(S1-09, `tests/evaluation/test_entrypoints.py`, §10).
- 보고: 측정 안 된 키는 `null` + `NOT_MEASURED`, 0이 아님.

**실 LLM(클린룸, 사전등록 유닛 필요).** §10의 EXP 블록 하나. 도메인별 dev E2E(authz·config·logic)는 그 위협모델이 생긴 뒤 각각 사전등록한다. 결과는 코퍼스별로만 보고한다.

## 10. 구현 단계

이 모듈과 10의 S1 Task는 **S1-09** 하나다(README "구현 단위와 리뷰 게이트"의 마지막 Task — S1-07의 런 드라이버와 런 기록 위에 선다). 10의 몫(인계 v2)은
[10 §10](10-stage2-dynamic.md)이 같은 Task의 10 쪽 acceptance를 적는다. 코퍼스 라벨 어댑터(새 `evaluation/scoring/static_domain/labels.py`, 코퍼스마다 `LabelV1[]`,
`entry` 철자는 §4.4, 문자열 쪼개기로 라벨 추정 금지, 손 라벨 3개와 바이트 동일)는 S1 밖이고 held-out 전에 따로 한다.

**S1-09 — 채점 다리, 두 보고·CLI, 인계 v2, 진입점 회귀 테스트**
- Target: `evaluation/scoring/static_domain/scoring.py`(`AblationCandidateV1`·`score_ablation`), `evaluation/scoring/static_domain/pipeline.py`의 채점 다리 부분
  (`run_to_ablation`, `_GRADE_BAND`, `_WEAKEN`, `band_reachability`, 보고 조각 함수 `sessions_json`·`breach_json`), `evaluation/scoring/static_domain/stage1_run.py`
  (`run_stage1`, `main`, dry 가짜 LLM, `build_handoff` v2 — 10 §4.2, 어댑터 `_AccountingStrictLlm.preflight()`와 08 §4.1 operand 규칙), `evaluation/scoring/static_domain/e2e_vulnpy_sqli.py`
  (`main`, `cli`, 어댑터 `_AccountingLlm.preflight()`와 같은 규칙).
- Change: §4.3의 pre 적격성(모든 후보의 버전 1, `baseline_grounded` 삭제)과 abstention 규칙, §4.4 `run_to_ablation`, §4.5 두 보고 키와 순서, 두 CLI(`--run-tokens`, 종료
  코드), 10 §4.2 인계 v2, 실행기가 02 로더로 harness·playbook을 읽고 07 `run_pipeline`을 부름. `record_to_ablation`·`records_to_ablation`·`rounds_summary`·`phase_tokens`·
  `tokens_status`·`PLAYBOOK_BY_DOMAIN`·`_select_playbook`·`--budget`·`--max-rounds`를 지운다. 진입점 회귀 테스트를 새 경로로 다시 쓴다: 한 파일 SQL injection 픽스처에서
  다섯 역할의 턴 계약을 말하는 스크립트 가짜 LLM(recon `lookup`→`plan` 단위 1개, Orchestration `decide analyze`, Analysis `lookup`→`emit`→`done`, Orchestration `critique`,
  Critique `lookup`→`verdict stand`, Orchestration `dispose stands`, `close_run`)으로 세 진입점((a) `run_pipeline`, (b) 가짜 `strict_llm`을 쓴 `run_stage1(mode="real")`,
  (c) 가짜 `strict_llm`을 쓴 `e2e_vulnpy_sqli.main`)을 끝까지 돌리고, REFINE 왕복 경로(d: Critique `weaken` → `refine` → Analysis `answer` v2 `AGENT_PROPOSED` → v2
  `critique` `stand` → `dispose stands` v2)와 정지 경로(e: Critique 호출에서 경계 사건, f: 작은 `run_tokens`로 예산 거부)를 더한다. 고정값은 터미널 기록 집합, 세 산출물
  (두 `report.json`, `stage1-handoff.json`)의 중첩 키 경로 집합, 호출 기록의 `kind`·`ok`·`error`·`tokens` 순서, 가짜가 받은 모든 프롬프트의 sha256, 산출물의 안정 값
  다이제스트다(실행 시각·임시 경로·벽시계 초는 명시적으로 제외).
- Constraints: provider 호출 없음(모든 테스트는 가짜 LLM 또는 가짜 `strict_llm`). `evaluation/harnesses/egv/strict_room.py` 불변. Ownership 밖 파일을 고치지 않는다
  (`pipeline.py`의 `PhasedLlm`·`run_pipeline`은 S1-07, `breach_of`는 08). 매칭 알고리즘·`rank_key`·retained 상수 값 불변. 단계 ③ 경로의 테스트·고정값은 남기지
  않는다(같은 S1에서 새 경로 기준으로 다시 쓴다, 옛 경로와 공존하는 단계 없음). 보안 판단 코드 없음(채점은 기록 값의 투영뿐).
- Ownership: 위 Target 파일, `tests/evaluation/test_static_domain_scoring.py`, 신규 `tests/evaluation/test_scoring_bridge.py`, `tests/evaluation/test_stage1_run.py`,
  `tests/evaluation/test_e2e_report.py`, `tests/evaluation/test_entrypoints.py`.
- Observable acceptance: `python3 -m pytest -q -p no:cacheprovider --basetemp=/var/tmp/oc-s1/09 tests/evaluation/test_static_domain_scoring.py
  tests/evaluation/test_scoring_bridge.py tests/evaluation/test_stage1_run.py tests/evaluation/test_e2e_report.py tests/evaluation/test_entrypoints.py` 통과(§9의 S1-09
  사례 전부). 진입점 (a)–(c)가 같은 터미널 기록 `{u0000-000: stands, version 1}`을 내고 세 산출물의 키 경로가 §4.5·10 §4.2와 같다. (d)에서 벤치마크 `ablation`이 pre
  MEDIUM·post LOW로 그 후보를 채점한다. (e)·(f)에서 두 보고가 각각 `CLEANROOM_BREACH`·`BUDGET_EXHAUSTED`, `ablation=null`, 인계 `forwarded=[]`. `grep -rn
  "max_rounds\|baseline_grounded\|frozen_baseline\|record_to_ablation" evaluation/scoring/static_domain tests/evaluation/test_entrypoints.py`가 아무것도 내지 않는다.
  `ruff check`가 Ownership 파일에서 통과.

**EXP (사전등록, 여기서 돌리지 않음).** S1 머지 뒤 첫 과금 런 하나. 유닛은 S1 완료가 `docs/development/experiments/units/`에 `PLANNED`로 만들고
`python3 scripts/build_experiment_registry.py`로 생성물을 갱신한다(지금 만들지 않는다). 소유자 확인 뒤에만 실행한다.
- 대상: VulnPy `src/vulnpy/trigger/sqli.py` 한 파일(dev set, 지금 실행기의 대상·손 라벨 3개 그대로). PyGoat은 다시 돌리지 않는다. held-out은 소유자가 확인하기 전에 열지 않는다.
- 비교: 새 S1 경로 대 **단계 ③ 경로의 기준 런**(소유자 결정 Q36). S1이 단계 ③ 경로를 지우기 **전에** 코드 `21a3d017`로 같은 대상·모델·라벨의
  과금 런 하나를 사전등록 유닛으로 돌려 기준을 만든다(S1-00, README). 이 기준 유닛과 S1 유닛은 같은 계보로
  [EXP-0023](../development/experiments/units/EXP-0023-vulnpy-sqli-pipeline-v1-md-knowledge.md)(구현 `39149a33`, 2 TP / 0 FP / 1 FN pre = post)에 잇는다.
  고정 조건 중 단계 ③ 경로에 없는 것(S1 상수·harness)은 기준 유닛에서 해당 없음으로 적는다.
- 고정: 모델 `gpt-5.6-luna`/`medium`(strict_room), `--run-tokens` 값(유닛이 고정), 08 §4.6 상수 `MODEL_CONTEXT_TOKENS["gpt-5.6-luna"]`·`REPLY_RESERVE_TOKENS`의
  값과 커밋(제품 경로와 같은 값), 위협모델 `injection-sql`, S1 커밋의 harness·playbook, 라벨 3개, 실행 1회.
- 바꾼 변수: 파이프라인 전체(recon 배치, 세션 누적 Analysis, Critique 세션과 REFINE 교환, Orchestration 처분).
- 지표: pre/post Critique recall·precision(§4.3), `run_status`, phase별 tokens(`budget.by_phase`, 모르면 `NOT_MEASURED`), 최종 응답 없이 끝난 세션 수(`sessions`의
  `llm_failed + context_overflow + stopped`), phase별 거부 수(`sessions.*.rejections`), 커버리지 목록의 단위 상태 분포.
- 중지 조건: 한 번 돌리고 두 arm을 채점한다. 실망스러운 숫자로 다시 돌리지 않는다. 완료되지 않은 런이면 verdict `NOT_MEASURED`, 원인은 PITFALLS에 적는다.

## 11. 완료 기준

- S1-09가 S1과 함께 머지되고 §10 acceptance, ruff, `git diff --check`가 통과한다.
- 채점이 witness-free 밴드와 처분한 버전의 등급·판정·역추적을 정확히 투영하고, 분류 밖 값은 실패한다.
- 두 보고가 §4.5 모양이고, 측정 안 된 값을 `null`/`NOT_MEASURED`로 적으며 0으로 적지 않는다. 완료되지 않은 런은 채점하지 않는다.
- 커버리지 목록이 precision·recall과 분리돼 보고된다.
- 모든 dev E2E 런에 유닛이 있고 레지스트리 `--check`가 통과한다. 어떤 문서·보고도 dev 숫자를 일반 성능으로 제시하지 않는다.

## 12. 결정 기록

- **D-01 새 매처, 옛 `scorer.py` 매칭 재사용 안 함.** 근거: 옛 채점은 counterexample id를 문자열로 쪼개 함수명과 맞춰
  SSRF 반례 8개를 참 seed로 셌다([PITFALLS 측정-1](../../PITFALLS.md#측정-1)). Wilson 구간만 재사용한다. 버린 대안: owner/method/verdict 매칭 확장.
- **D-02 최대 카디널리티 후 사전식 최소.** 근거: 탐욕 소비는 높은 우선 간선이 라벨을 먼저 먹어 매칭 수를 줄인다(테스트
  `test_greedy_consumption_does_not_reduce_cardinality`). 버린 대안: 정렬 후 탐욕.
- **D-03 `entry`는 신원과 매칭의 일부.** 같은 sink를 두 진입점에서 닿으면 두 결함이다. 대가: 에이전트가 entry를 다르게
  적으면 맞는 탐지도 FN이 된다. dev E2E가 이 한계를 사전등록에 적었다. 버린 대안: focus+CWE만으로 dedup.
- **D-04 지표 = 클래스 호환 localization.** RepoPairBench 라벨은 파일·함수·CWE만 준다. 메커니즘 정확성이 아님을 보고에 적는다.
  View-1003 호환은 분류표 밖이면 같은 id만. 버린 대안: 정확 CWE 일치(조상 CWE를 쓴 맞는 탐지를 놓침).
- **D-05 응답 실패는 기각이 아니다.** 근거: EXP-0011에서 NEG 24 중 8이 무응답이었고 이를 기각에 섞으면 precision이 부푼다
  ([EXP-0011](../development/experiments/units/EXP-0011-vulnpy-cpg-llm-traversal.md), [PITFALLS 측정-2](../../PITFALLS.md#측정-2)).
- **D-06 precision은 기저율과 함께.** 근거: 옛 witness 파이프라인 r1에서 has_path-only witness precision 0.579가 POS 기저율 0.593과
  비슷했다 — 경로 존재는 판별력이 아니었다([PITFALLS 측정-3](../../PITFALLS.md#측정-3), 이 비교의 기록처). EGV dev 실험
  [EXP-0013](../development/experiments/units/EXP-0013-vulnpy-egv-dev.md)은 다른 arm 비교다(armB 0.651 대 egv 0.933).
- **D-07 pre/post arm 적격성 독립, abstention은 FN 아님.** 근거: 나중 실패가 pre 예측을 지우면 Critique 회귀가 recall 1→0 대신
  0→0으로 숨는다. pre는 버전 1, post는 처분한 버전이다(소유자 확인 사항 27). 버린 대안: 최종 disposition으로 두 arm을 함께 거르기, 두 arm 모두 버전 1 등급
  (Analysis가 고친 등급을 무시).
- **D-08 측정 안 된 값은 `NOT_MEASURED`, 준비 결함도 `NOT_MEASURED`.** 근거: [PITFALLS 일반화-5](../../PITFALLS.md#일반화-5),
  얕은 checkout이 19/19 intake에 걸린 [EXP-0019](../development/experiments/units/EXP-0019-rpb-dev-v8-baseline-preflight.md)
  ([PITFALLS 측정-10](../../PITFALLS.md#측정-10)). 미계량 오프라인 런의 예산 값도 `null`이다(R2-I12).
- **D-09 같은 크기 묶음의 대조군.** 근거: 묶음을 ≤3 파일·≤12 KB로 줄이기만 해도 BenchmarkPython recall 0.474 → 0.719였고
  그래프 추가 이득은 CI가 0을 포함했다([EXP-0015](../development/experiments/units/EXP-0015-benchmarkpython-egv-discovery-supplement.md),
  [PITFALLS 측정-5](../../PITFALLS.md#측정-5)). ablation은 한 변수만 바꾼다.
- **D-10 큰 실험 전에 LLM 없는 kill-test.** 근거: 그래프 가치 측정 전에 그래프가 실제로 잇는지([EXP-0017](../development/experiments/units/EXP-0017-rpb-dev-graph-coverage-killtest.md), 2/9),
  기준 암이 실행 가능한지([EXP-0020](../development/experiments/units/EXP-0020-rpb-dev-v8-baseline-preflight-r2.md), 0/11) 먼저 쟀다.
- **D-11 dev는 탐색적, 일반화는 held-out만.** 근거: [PITFALLS 일반화-1](../../PITFALLS.md#일반화-1). 정적 발굴은 수정 전후를
  가리지 못했다(흐름형 9쌍 중 구분 3/9, [EXP-0021](../development/experiments/units/EXP-0021-rpb-dev-detect-given-read.md)) — 판별 개선은 Stage 2로 잰다.
- **D-12 기존 3-arm traversal·orchestrator ablation 폐기.** 근거: 결정론 바닥(`build_floor`)과 G_det traversal이 설계에서 빠졌다.
  대체: S1 경로 대 레지스트리 기준 런(§10 EXP), 그 뒤 한 변수씩 별도 사전등록. `max_rounds` 0 대 N ablation은 `max_rounds`가 없어져 무의미하다(결정사항 §2.4 최소 호스트).
- **D-13 retained 분류는 한 상수.** 근거: 독립 리뷰 M7 — 채점기와 파이프라인이 `_RETAINED`를 따로 들고 있어 post 집합과 Stage 2 전달
  집합이 갈릴 수 있었다. 버린 대안: 두 상수 + 일치 테스트(정의가 둘이면 결국 어긋난다).
- **D-14 HIGH 밴드는 지표를 바꾸지 않고 도달 가능성을 따로 보고.** 근거: 독립 리뷰 M4 — 예측이 없는 임계에서 recall은 라벨이 있으면 0이다.
  "도달 불가"를 지표 `None`으로 표현하면 지표 정의가 바뀐다. 버린 대안: HIGH recall을 `None`으로 특례 처리.
- **D-15 순위 키 하나, tier는 채점 신호 + 인계 순서 힌트.** 근거: 독립 리뷰 r2 M4 — §4.2(밴드 동점 → 작은 id)와 §4.4(tier 0 먼저)가 다른 동점
  규칙이라 어느 id가 pre 배정을 받는지, 그래서 suppression 집계가 갈릴 수 있었다. 하나의 `rank_key`로 합치고 dedup → 분할 순서를 고정했다.
  tier는 에이전트 역추적 판정의 투영이므로 순위 신호로 쓸 수 있지만, retained 집합과 전달은 바꾸지 않는다. 버린 대안: tier로 retained를
  거르거나 인계 순서를 바꾸기(역추적 SAFE가 kill이 되는 우회로), 두 동점 규칙 유지.
- **D-16 pre arm의 순위 tier는 0.** 근거: 결정사항 §2.4로 역추적이 Critique 몫이 되어 버전 1 뒤에 나온다. pre arm에 Critique의 신호를 넣으면 "Critique 전"
  측정에 Critique가 섞인다. 버린 대안: 두 arm 같은 tier 유지(pre arm 오염), 역추적이 없으니 tier 폐기(post arm의 순위 신호를 잃음).
- **D-17 보고 wire는 S1에서 정한다(R2-I12).** 예산은 08 `BudgetReportV1`을 그대로 싣고 09가 다시 계산하지 않는다. 완료되지 않은 런은 채점하지 않고 종료 코드 2.
  버린 대안: 구현 Task가 키 배치를 정하기(소비자가 계약 없이 구현됨), phase 토큰을 09가 따로 합산(정의가 둘이 됨).
- **D-18 밴드·순위 tier는 dev 채점 arm에만 둔다(gate 1 리뷰 H8).** `weaken` 한 단계 내림과 역추적 `SAFE` → tier 1은 채점을 위한 결정론 투영이다. 그것을 제품 인계의
  `confidence_band`·`rank_tier`로 내보내면 호스트가 계산한 확신도·우선순위가 Stage 2의 출발점이 되어 결정사항 §2.4(보안 판단과 우선순위는 에이전트의 것)에 어긋난다.
  인계는 처분한 버전의 에이전트 등급과 기록된 Critique 판정·역추적 결과를 그대로 옮기고, 순서 판단은 Stage 2 에이전트에게 둔다. retained 집합과 `forwarded[]`의
  candidate_id 순서는 그대로다. 버린 대안: 힌트로만 쓰라는 문장을 붙여 두 값을 유지.
- **D-19 예산 값과 preflight의 자리(gate 1 리뷰 H11·M6, r2 리뷰 H5·M4).** 두 실행기가 08 §4.6 상수 하나로 예산을 만들고(응답 몫 `16_000`) 진입 어댑터가 preflight를
  부른다. 어댑터는 strict_room이 셸에 넣는 경로를 먼저 셸 안전성으로 걸러 안전하지 않은 대상을 호출 0회에 거부한다(`strict_room.py` 불변). 실제 호출 수는 어댑터
  호출 기록이 진다(`calls[]`, `breach.call_index`). 세션 행은 08 `budget.sessions` 하나에서 센다. 버린 대안: 제품 CLI에 컨텍스트·응답 몫 인자, 예산 보고에 경계 사건 호출을
  따로 더하기, 역할 반환값에서 거부 수 다시 세기.
