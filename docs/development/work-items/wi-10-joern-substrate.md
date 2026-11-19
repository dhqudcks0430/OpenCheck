# WI-10 — Joern CPG → Stage I substrate

## State

- Risk: high · Status: `IMPLEMENTED — Codex 리뷰·재리뷰·2차 재리뷰(트리-합 메모리) 수정, 재리뷰 대기` (branch `impl/joern-cpg-substrate`, baseline `a09dffaa`)
- Spec: [joern-cpg-substrate/detailed-spec.md](../../design/infra/cpg-substrate.md) · 결정잠금 2026-11-13 §1·§3 (U1·U2·U3)
- Owner: Orca 구현 워커 (task_730cad540263) · Experiment: [EXP-0006](../experiments/units/EXP-0006-joern-cpg-substrate-e2e.md)

## Goal and non-goals

Goal: Joern CPG를 Stage I 기본 substrate로, Python-ast를 Python 모듈 폴백으로 둔다(`src/agent_workflow/cpg_substrate/`, WI-06 전 임시 위치).
Non-goals: 기존 `AnalysisGraphV1`/`BenignTaintGraphV1` 생산 매핑(U3), ④ 정책 변경, 동적/IAST, tier-1 밖 언어.

## Acceptance criteria → 상태

1. `CpgProjectionV1`·`CpgBuildTelemetryV1`·envelope·`CpgStageIViewV1` 구현·`schemas/v2` 등록·로드 시 검증(fail-closed) — 충족.
2. `SUPPORTED_FRONTENDS`=검증 집합(jssrc2cpg·pysrc2cpg), javasrc2cpg PROVISIONAL(smoke 플래그만) — 충족(T4).
3. E2E: DVNA(JS)·PyGoat(Python) r12 엔진 후보 누락 0, VulnPy 사유부 비동등(코디네이터 옵션 A 승인) — 충족(EXP-0006 PASS).
4. 폴백 T5·모노레포 T9·결정론 T7·보안 T8·T11·T12·T13·T14 오프라인 green — 충족.
5. 독립 Codex 리뷰 C/H 0 — 1차 High 5·Medium 1 중 High1–4·Medium 수정(task_658ddbbde84a), High5(VulnPy 0/14)는 코디네이터 §12.3/T3 amendment; 재리뷰 대기.

## Verification evidence

- Offline: `tests/cpg_substrate` 133 passed(T4·T5·T7·T8·T9·T11·T12·T13·T14·limits·runner·discovery), `tests/arch/test_cpg_substrate_direction.py` 4 passed;
  ruff clean·compileall OK(mypy 미설치); `build_structure_docs.py --check`·`test_build_structure_docs.py` 44 passed; `git diff --check` clean.
- E2E [EXP-0006](../experiments/units/EXP-0006-joern-cpg-substrate-e2e.md) @`2d813464`: DVNA 5/5·PyGoat 7/7 누락 0, VulnPy 0/14(사유: getattr 디스패치 + ④ 소스 표현 불가),
  바이트 결정론 DVNA·VulnPy 2/2·PyGoat 6/6, telemetry 25–28s·420–440MB·0.3–0.8MB(projection 밖). 경위: checkpoint-log 2026-11-13.
- 리뷰 수정: `tests/cpg_substrate` 151 passed(+20 `test_review_regressions.py`, −2 폐기 HOP_LIMIT/`line_path`)·`tests/arch` 포함 192 passed; ruff clean;
  structure/registry `--check` OK. 실 Joern 러너 smoke(소형 fixture, 실험 아님): netns 격리, cap 없음·3072MB OK, 300MB → FAILED·Python 폴백.
  2차 재리뷰 수정: `tests/cpg_substrate`+`tests/arch` 246 passed(+35 `test_third_review_regressions.py`; 재리뷰 repro는 HEAD `9628ea18` 러너에서 5/5 채택 확인 →
  수정 후 limit_exceeded, 25회 반복 green); ruff clean(mypy 미설치); structure/registry `--check`·`git diff --check` OK. 실 Joern 4.0.677 smoke(실험 아님):
  cgroup scope·4096MB PARSED(peak 524MB), 트리-only·4096MB PARSED(peak 599MB); 64/300MB는 JVM 기동 실패 FAILED(종전과 동일, 원인 미주장).
  EXP-0006 수치는 `2d813464` 계약 기준 — 이번 계약 변경으로 projection 바이트/`projection_id`가 바뀌고, 중간 hop이 더는 flow를 버리지 않으므로 후보는 같거나 늘 수 있음(재실행 미수행).
- 사전 결함(기준 `a09dffaa`에서도 실패, 본 유닛 무관): `test_managed_schema_directory…`(analysis-output 등 4 스키마 드리프트), `test_no_markdown_link…`(plans README 링크).

## 구현 결정 — 스펙 amendment 제안 (스펙은 본 워커 소유 아님)

- `min_parse_coverage`는 10진 문자열 `"0.8"`(canonical JSON이 float 금지; `Fraction` 비교). `parse_ratio`와 같은 이유.
- `CpgGapV1 = {kind, count}`; kind 닫힌 집합: CROSS_MODULE_FLOW·UNMAPPED_FLOW_HOP·MALFORMED_FLOW/STRUCTURE_RECORD·UNMAPPED_STRUCTURE_RECORD·UNLOCATED_RECORD·OVERSIZE_RECORD·DYNAMIC_CALL_TARGET·FOREIGN_LANGUAGE_FILES·NON_ADOPTED_CPG_RESULTS.
- `CpgFileCoverageV1.failure_code` 닫힌 집합(status별): PARSE_FAILED={FILE_NOT_IN_CPG, CPG_BUILD_FAILED, CPG_BUILD_TIMEOUT}, SKIPPED_UNSUPPORTED=모듈 코드, SKIPPED_LIMIT=FILE_LIMIT.
- 미채택 모듈(substrate≠CPG)은 symbols/calls/flows를 비우고 버린 수를 `NON_ADOPTED_CPG_RESULTS`로 남긴다 → 잘린 flow는 유효 투영에 나타날 수 없음.
- 모듈 수 > `max_modules`는 `LIMIT_EXCEEDED`(투영 전체 실패). `MODULE_LIMIT` 코드는 어휘에만 남음.
- `FlowHopV1.symbol_id`는 항상 None(④ flow emit v2가 enclosing method를 싣지 않음 — 추론 위조 금지).
- T7: pysrc2cpg CPG 빌드는 단일 CPU로도 비결정(PyGoat 6빌드: 끝점·symbols·calls 동일, 중간 경로 10~12종) → 끝점-only FLOWHOP 판독(재리뷰 D),
  `code_digest` = 인벤토리 소스 줄 해시.
- **(리뷰 H1·H2) §4.2/§5.3 끝점-only witness**: `SourceSinkFlowV1.route_projection: Literal["ENDPOINTS_ONLY"]` 신설, `hops` = `(source, sink)`
  또는 동일 줄이면 `(source,)`(max 2, 검증기 강제). 중간 경로는 투영·admission(매핑/위치 검사)·`HOP_LIMIT`·status·`flow_id`·`projection_id`
  어디에도 쓰지 않음(끝점만). `GapKind`에 `FLOW_ROUTE_NOT_PROJECTED`(count = 모듈 flow 수, 검증기 강제). view `hop_count` →
  `projected_hop_count`(1..2) + `route_projection`. `truncated`/`max_hops`는 계약에 남지만 어댑터에서 `HOP_LIMIT`은 발생 불가.
- **(H3) §7/§8 샌드박스 fail-closed**: Joern은 private netns(`unshare --user --map-root-user --net`)에서만 실행. 불가(또는 `isolate_network=False`)면
  `joern_version=None` → 모듈 `UNAVAILABLE`(`JOERN_UNAVAILABLE`, Python 폴백), telemetry `network_isolated=0`·`sandbox_refused=1`;
  `CpgExecutor.network_isolated` 파이프라인 게이트 + `_argv` 이중 거부.
- **(H4) 결정잠금 §3 자원 상한**: `max_memory_mb` → `ulimit -d`(RLIMIT_DATA; RLIMIT_AS는 JVM이 4GiB에서도 기동 불가라 기각) + 프로세스 그룹 RSS 워치독;
  stdout 256MiB 상한(executor 상수), stderr 4KiB tail. 상한 위반 → 그룹 kill, 단계 `BUILD_ERROR`/`QUERY_ERROR`(모듈 FAILED, Python 폴백),
  telemetry `limit_exceeded ∈ {max_memory_mb, max_output_bytes}`·`rlimit_data_mb`/`rss_watchdog_mb`(미적용 = None). ulimit로 JVM 기동 실패는 원인 미주장 FAILED.
- **(재리뷰 H1·H2·D) 결정잠금 §3·§4.0**: `max_memory_mb` 채택 판정은 아래 2차 재리뷰 항목의 3-게이트(`ru_maxrss`는 개별 프로세스 하한으로만;
  판독 불가면 fail-closed). 양수 `max_loc`(Joern 전, `build.loc` 기준·검증기 교차검증)·`max_cpg_bytes`(parse 후, 쿼리 전)는 강제 →
  `BUILD_ERROR`, telemetry `limit_exceeded ∈ {…, max_loc, max_cpg_bytes}`·`host_limits.max_loc/max_cpg_bytes`. flow 채택·`flow_id`는 ④ 파서 대신
  `endpoint_flows`(hop 0·최대 hop 레코드만 검증; 중간 홉 malformed/누락/중복은 무영향, 끝점 판정 불가 flow만 `MALFORMED_FLOW_RECORD`).
- **(2차 재리뷰 H) 결정잠금 §3 메모리 = 트리 합**: `ru_maxrss`는 개별 프로세스 peak라 동시 자식 2×53MiB가 64MiB 상한을 통과했다. 채택 = 3게이트 모두 충족:
  ①트리-합 RSS(그룹 ∪ ppid 후손의 동시 `statm` 합, 50ms 샘플, peak 추적, 초과 즉시 그룹 kill) ②개별 `ru_maxrss` 하한 ③cgroup v2 —
  런타임 probe로 systemd user 매니저 위임 서브트리가 있으면 측정 부모를 transient scope(`memory.max`=상한·`memory.swap.max`=0)에서 실행,
  scope `memory.peak`>상한·`oom_kill`>0·판독 불가 → fail-closed. telemetry `host_limits`: `rss_watchdog_mb`(=트리-합 게이트)·`rss_watchdog_poll_ms`·
  `cgroup_memory_max_mb`(③ 미적용 = None). 이 상한은 보안 경계가 아니라 자원 고갈 가드(타깃 코드 미실행). **잔여 한계**: ③ 없이(위임 없는 호스트)
  샘플 간격(50ms) 미만 스파이크는 ①이 놓칠 수 있고 ②는 개별 하한뿐 — 갭 없는 하드 강제는 cgroup 위임 필요. 이 프로세스의 `/non-systemd` cgroup은
  root 소유라 직접 생성·이주는 비권한 거부(WSL), systemd-run `--user --scope`만 가능 확인. 공유 페이지는 프로세스마다 셈(보수적 과대).
  끝점 경계: `hop_idx`가 읽히는 중간 레코드는 payload와 무관하게 무영향, `hop_idx` 부재·판독 불가 레코드는 그 flow만 제외(종전 부재는 flow 채택 + 미귀속 1).
  스펙 §3·§8.1·텔레메트리 키 목록 amendment 제안(`CpgBuildTelemetryV1` docstring은 `schemas/v2` 생성물이라 코디네이터 반영).
- **(Medium) §4.3**: `provisional_smoke`는 모듈별(`detected_language=="java"`)로만 적용 — 혼합 모노레포 smoke가 비-Java에서 무결성 오류 안 냄.
- ast 폴백은 주입 runner(`run_ast_fallback`) — CPG 층이 상위 `taint_graph`/`analysis_graph`를 import하지 않음(§11 방향).
- 모듈 분할: manifest 목록·deepest-root·언어 동점/0파일=DISCOVERY_FAILED·타 언어 파일=FOREIGN gap. 심볼릭 링크=PATH_ESCAPE.

## 후속 제안

- ④ 확장(별도 유닛): 파라미터 소스 `cpg.method.name(<regex>).parameter.index(<n>)`를 선언 필드(예 `source_params:[{method_regex,index}]`)로 컴파일 + Python 정적 탐지 레시피. VulnPy T3 동등성 전제.
- T10 벤치 3개 규모 구간 후 CpgLimits amendment; T6 javasrc2cpg smoke; WI-06 `graph/cpg/` 이동.

## Review disposition

1차 독립 Codex 리뷰: High1(홉 손실 은폐)·High2(중간 경로→status/identity)·High3(netns fail-open)·High4(자원 상한 미적용)·Medium(smoke 전역) 수정·회귀 고정;
High5(VulnPy 0/14) 코디네이터 계약 amendment로 처리. 재리뷰 잔존 High1(peak RSS 폴링 갭·mmap)·High2(`max_loc`/`max_cpg_bytes` 미강제)·결정론(중간 홉 malformed) 수정·회귀 19건(`test_rereview_regressions.py`, cpg+arch 211 passed); High3·High5는 코디네이터 amendment.
2차 재리뷰 잔존 High(개별 `ru_maxrss` ≠ 트리 합) 수정: 트리-합 워치독 + cgroup v2 scope(가용 시) + 끝점 경계 고정, 회귀 35건.

## 리빙문서 delta (제안 — 코디네이터 반영)

- 통합 명세서 156행: 상태 → `IMPLEMENTED_PENDING_REVIEW` (계약·어댑터·`CpgStageIViewV1`·Python 폴백 구현, 오프라인 계약 테스트 green, EXP-0006 DVNA·PyGoat 누락 0/VulnPy 사유부 비동등; 독립 Codex 리뷰 대기), 마지막 열 → `work item (removed: `development/work-items/wi-10-joern-substrate.md`)`.
- 통합 명세서 170행 "설계 ①~⑤·WI-01·WI-10 항목은 모두 … 코드는 없다"에서 ⑤/WI-10 제외(구현됨, 위치 `src/agent_workflow/cpg_substrate/`). 179행 요약 끝에 "기존 AnalysisGraph/Taint 생산 매핑은 비목표(U3); 소비자는 `CpgStageIViewV1`".
- 현재_구현_상태 194행 → `| Joern CPG Substrate (⑤ / WI-10) | IMPLEMENTED_PENDING_REVIEW | 계약·어댑터·view·폴백 구현(SUPPORTED=jssrc2cpg·pysrc2cpg, javasrc2cpg PROVISIONAL). EXP-0006: DVNA 5/5·PyGoat 7/7, VulnPy 0/14(getattr 디스패치·④ 파라미터 소스 부재). hop은 재현 가능한 끝점만(pysrc2cpg 빌드 비결정). 한도는 잠정치, T10 3구간 벤치 미실행 |`.
