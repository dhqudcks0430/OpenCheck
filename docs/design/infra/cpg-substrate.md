# Joern CPG → Stage I Substrate 상세 설계 (WI-10 / 설계 ⑤)

- Status: `owner-RESOLVED` (구현 전; Codex 리뷰 H4·M2 반영본; U1·U2·U3 owner-RESOLVED 결정잠금 2026-11-13 §1·§3; Codex 재리뷰 대기)
- Risk: HIGH (Stage I 정적 역량·계약 substrate 교체)
- Work item: [wi-10-joern-substrate](../../development/work-items/wi-10-joern-substrate.md)
- 근거: 설계 백로그 §6(설계⑤), `WI-topology-migration` WI-10, Joern 다언어 PoC 설계노트
- 단위 분류: 기존 stage-i 명세의 scope(Python-ast baseline)가 다루지 않는 **독립 capability(substrate 교체)** 이므로
  amend가 아닌 신규 단위. 기존 `analysis_graph`/`taint_graph` 계약은 변경하지 않는다.

## 1. 목적

Stage I 정적 발견의 기본 substrate를 Python `ast`에서 **Joern CPG + CPGQL `reachableByFlows`** 로 전환한다.
CPG를 하나의 어댑터로 Stage I 계약 형태(SYMBOL/FILE/source→sink flow)에 투영하고, Python-ast 경로는
"CPG 불가 시에만 쓰는 Python 폴백"으로 강등한다. 발견은 계속 결정론(Joern)이며 LLM으로 되돌리지 않는다.

## 2. 범위

**포함:** `CpgProjectionV1` 계약; `SUPPORTED_FRONTENDS`(검증 집합)/`PROVISIONAL_FRONTENDS` 선언; CPG→Stage I 투영 어댑터;
폴백 정책; CPG 빌드 비용 벤치 기록 요건과 모노레포 모듈 분할; 테스트·완료 기준.

**제외:** 동적/IAST 층 변경; 발견 로직의 LLM 이관; 위협모델 2층(설계④ — 본 단위는 ④가 공급하는
source/sink 정책을 CPGQL로 **소비**만 한다); provenance 등급 체계 자체(설계①); Analysis/Critique 계약 변경;
tier-1 밖 언어(Go/C/C++/Kotlin/PHP/TS 등) 지원; 기존 `AnalysisGraphV1`/`BenignTaintGraphV1`을 CPG에서 생산하는 매핑(§5.3, U3); 동적 디스패치 갭을 정적으로 메우는 일
(UNOBSERVABLE→approximation-edge→IAST 경로의 책임).

## 3. 현재 → 목표 갭

| 항목 | 현재 | 목표 |
| --- | --- | --- |
| substrate | `analysis_graph/python_analyzer.py`·`taint_graph/python_analyzer.py` (Python ast, Python 전용) | CPG(기본) + ast(폴백) |
| 언어 | Python만 | 검증 tier-1: jssrc2cpg·pysrc2cpg; javasrc2cpg는 PROVISIONAL(T6 전) |
| Joern 코드 위치 | `evaluation/`·`results/` 러너 안의 PoC(`generic_discover.py` 등, `joern-parse` subprocess) | `src/opencheck/` 내 단일 어댑터 + 계약 |
| 계약 | PoC JSON(비등록) | `CpgProjectionV1`(`schemas/` 등록·로드 시 검증; 모듈 단위 substrate, telemetry 분리) |
| flow 출처 | LLM-over-graph-view(r11) 또는 PoC 쿼리 | `reachableByFlows` 결과, provenance `OBSERVED` |
| 빌드 비용 | VulnPy 1회(~10s, v6 보고) 외 미측정 | 타깃별 벤치 레코드 필수 |

알려진 한계(투영 대상 아님): 런타임 바인딩 경계(`getattr(module,"do_"+name)` 등)는 CPG도 잇지 못한다
(실측 `do_*` callIn=0). 이는 올바른 동작이며 본 단위가 해결하지 않는다.

## 4. 계약

### 4.0 설계 원칙 (리뷰 반영)

1. **입력 identity와 실행 telemetry 분리.** `projection_id`는 *재현 가능한 입력*(소스 인벤토리, frontend·Joern 버전,
   모듈 분할, 쿼리 집합, 한도, 모듈별 결과 콘텐츠)에만 결속한다. `wall_ms`/`peak_rss_mb`/`cpg_bytes`/호스트 한도 같은
   실행 telemetry는 별도 `CpgBuildTelemetryV1`로 분리하며 `projection_id`·투영 바이트에 **포함하지 않는다**. 같은 입력의
   반복 실행은 telemetry가 달라도 `projection_id`와 `CpgProjectionV1` 직렬화 바이트가 동일하다(T7).
2. **substrate/fallback은 모듈 단위.** 단일 projection이 substrate를 하나만 갖는 모델을 폐기한다. 모듈마다 substrate·
   fallback_reason·build·flows가 속하고 projection은 모듈 목록의 결정론적 묶음이다(모노레포에서 모듈별로 CPG/ast 혼재 가능,
   단 한 모듈 안에서는 혼합 금지 — §6).
3. **기존 consumer 계약과 분리.** `CpgProjectionV1`은 `AnalysisGraphV1`/`BenignTaintGraphV1`을 생산하지 않으며 이들의 대체물도
   아니다(§5.3). 기존 계약 필드·검증기는 불변.

### 4.1 공통 타입

```python
class SpanV1(FrozenModel):                 # Joern line/column은 1-based line, column은 선택
    start_line: int                        # >=1
    end_line: int                          # >= start_line
    start_column: int | None               # >=0, Joern이 주지 않으면 None (0 위조 금지)
    end_column: int | None

Frontend = Literal["jssrc2cpg", "pysrc2cpg", "javasrc2cpg"]     # 지원 후보 어휘 (§4.3 tier와 별개)
ModuleStatus = Literal[
    "OK", "PARTIAL", "FAILED", "TIMEOUT",
    "UNSUPPORTED",        # 모듈 언어가 어휘 밖 / 지원 선언 밖 — 빌드 시도 없음
    "UNAVAILABLE",        # Joern 런타임 부재/버전 불일치 — 빌드 시도 없음
    "DISCOVERY_FAILED",   # manifest 탐지/모듈 분할 실패 — frontend 미정
]
FallbackReason = Literal["CPG_BUILD_FAILED", "CPG_BUILD_TIMEOUT", "CPG_PARTIAL", "JOERN_UNAVAILABLE"]
CpgTruncationCode = Literal[
    "MODULE_LIMIT", "FILE_LIMIT", "SYMBOL_LIMIT", "CALL_LIMIT", "FLOW_LIMIT", "HOP_LIMIT", "PARSE_TIMEOUT", "QUERY_TIMEOUT",
]
```

- `FallbackReason`은 **Python 모듈에만** 허용된다. `PYTHON_AST_FALLBACK`을 갖는 모듈의 `language`는 반드시 `python`
  (검증 실패 시 `PROJECTION_SCHEMA_INVALID`). `JOERN_UNAVAILABLE`도 Python 모듈 한정이며, 비-Python 모듈은 `UNAVAILABLE` 상태로
  종결(폴백 없음).
- `CpgLimitsV1`(모든 필드 required, 투영에 기록되어 `projection_id`에 결속):

| 필드 | 값 | 근거 |
| --- | --- | --- |
| `parse_timeout_s` | 900 | 기존 PoC 코드 값(잠정 기본값, 결정잠금 §3) |
| `query_timeout_s` | 600 | 〃 |
| `max_modules` | **64** (잠정; 결정잠금 §3 U2) | 모노레포 상한, 넉넉. T10 벤치 후 amendment로 조임 |
| `max_files_per_module` | **2000** (잠정; U2) | ast용 `max_files=256`과 무관(CPG는 더 큼). T10 벤치 후 확정 |
| `max_symbols`·`max_calls` | **50000 · 200000** (잠정; U2) | 결정잠금 §3. T10 벤치 후 확정 |
| `max_flows`·`max_hops` | **10000 · 64** (잠정; U2) | 결정잠금 §3. T10 벤치 후 확정 |
| `min_parse_coverage` | **`0.8`** (잠정; 결정잠금 §3 U1) | 파싱 성공 파일/전체 파일 비율. 미만이면 모듈 `PARTIAL`. 1.0은 단일 파싱실패에도 폴백 과다 → 0.8로 시작, T10 벤치로 확정 |
| `max_memory_mb`·`max_cpg_bytes`·`max_loc` | `None`=`NOT_MEASURED` | 결정잠금 §3: 호스트 cgroup/ulimit로 제한하고 값은 telemetry에 기록. 수치는 T10 벤치 후 amendment |

  한도 초과는 조용히 자르지 않는다: 해당 모듈의 `coverage.truncations`에 `CpgTruncationCode`를 기록하고 `truncated=True`.
  *위 count 한도는 **owner-RESOLVED 잠정치**(결정잠금 2026-11-13 §3)로 구현 차단을 해제한다. T10 벤치(최소 3개 규모 구간) 후 amendment로 확정하며, 그때까지 상한 초과는 fail-closed(Python 모듈 폴백 / 비-Python 실패 종결).*

```python
class CpgFileCoverageV1(FrozenModel):
    file_id: Hash
    status: Literal["PARSED", "PARSE_FAILED", "SKIPPED_UNSUPPORTED", "SKIPPED_LIMIT"]
    failure_code: str | None               # status != PARSED일 때만 non-None

class CpgCoverageV1(FrozenModel):          # 모듈 단위
    files_total: int
    files_parsed: int                      # == count(PARSED)
    files: list[CpgFileCoverageV1]         # file_id 정렬, 모든 소스 파일 1개씩 (무기록 누락 금지)
    truncations: list[CpgTruncationCode]   # 정렬·중복 없음
    gaps: list[CpgGapV1]                   # 교차 모듈 flow, 저신뢰 DDG, 동적 디스패치 등 비-후보 사실
    parse_ratio: str                       # "files_parsed/files_total" 정수 비율 표기 (float 직렬화 비결정성 회피)
```

무결성 규칙(검증기) — `status`는 **표현된 사실의 순수 함수**이며 검증기가 재계산한다(파생 `status`/`failure_code`를 신뢰하지 않음). 사실: `discovery`, `detected_language`, `joern_available`, `build_outcome`, `files_total`, `files_parsed`(`== #PARSED`), `truncations`.

언어↔frontend 매핑(토큰을 frontend id와 직접 비교하지 않는다): `LANGUAGE_TO_FRONTEND = {"python":"pysrc2cpg", "javascript":"jssrc2cpg", "java":"javasrc2cpg"}`. `effective_supported_frontends = VERIFIED_FRONTENDS ∪ ({"javasrc2cpg"} if provisional_smoke else ∅)`. **"지원 언어"** = `detected_language`가 `LANGUAGE_TO_FRONTEND`에 있고 그 frontend ∈ `effective_supported_frontends`. (그 외 토큰 go/c/… 및 smoke 아닌 java는 미지원.)

**(0) 입력 well-formedness 선검사** — 아래 제약 위반 사실 조합은 status를 계산하지 않고 `PROJECTION_SCHEMA_INVALID`로 거부한다(표현 가능하나 무효한 입력): `files_total==0` ⟹ `discovery=="FAILED"`; `discovery=="FAILED"` ⟺ `detected_language is None`; `build_outcome=="NOT_ATTEMPTED"` ⟺ (`discovery=="FAILED"` ∨ 비지원 언어 ∨ `joern_available==False`); 역으로 **`discovery=="IDENTIFIED"` ∧ 지원 언어 ∧ `joern_available==True` ⟹ `build_outcome ≠ NOT_ATTEMPTED`**(빌드가 시도됐어야 함); **`build_outcome=="NOT_ATTEMPTED"` ⟹ `files_parsed==0`(PARSED 파일 0) ∧ `truncations` 비어 있음 ∧ 빌드 산출 `symbols/calls/flows` 비어 있음**(빌드 미시도 모듈은 파싱 산출이 없다 — bogus parsed-coverage 금지, T4와 일치). 단 **`coverage.files` per-file 레코드는 모든 소스 파일에 대해 유지**되며(§4.2 "무기록 누락 금지") 각 `status`는 비-`PARSED`(예: `SKIPPED_UNSUPPORTED`)다 — per-file 인벤토리는 빌드 산출이 아니다; `provisional_smoke==True` ⟹ `detected_language=="java"`; `0 ≤ files_parsed ≤ files_total`. 선검사를 통과한 입력에만 아래를 적용한다.

status는 아래 **순서로 정확히 하나**(앞이 뒤를 가림):
1. `discovery=="FAILED"` → `DISCOVERY_FAILED` (`build_outcome==NOT_ATTEMPTED`, `substrate=NONE`, 폴백 없음; 진공 OK 금지).
2. `discovery=="IDENTIFIED"` ∧ 비지원 언어 → `UNSUPPORTED` (`build_outcome==NOT_ATTEMPTED`, `language=="unknown"`, `frontend=None`, `substrate=NONE`; §4.3).
3. (이하 IDENTIFIED + 지원 언어) `joern_available==False` → `UNAVAILABLE` (`build_outcome==NOT_ATTEMPTED`).
4. (이하 빌드 시도됨) `build_outcome ∈ {PARSE_TIMEOUT, QUERY_TIMEOUT}` → `TIMEOUT`.
5. `build_outcome ∈ {BUILD_ERROR, QUERY_ERROR}` → `FAILED` (10/10 파싱 후 쿼리 오류 포함).
6. `build_outcome=="PARSED"`이고 `files_parsed==0`(전 파일 PARSE_FAILED/SKIPPED) → `FAILED`.
7. `build_outcome=="PARSED"`, `files_parsed==files_total`, `truncations` 비어 있음 → `OK`.
8. `build_outcome=="PARSED"`, 그 외(`files_parsed≥1` ∧ (미파싱 파일 존재 ∨ `truncations` 비어있지 않음)) → `PARTIAL`.
(선검사 통과 후 1–8은 `build_outcome` 6값과 세부 조건으로 전부를 덮고 상호배타다: NOT_ATTEMPTED→1–3, 두 TIMEOUT→4, 두 ERROR→5, PARSED→6–8.)

실패류(1–6)·UNSUPPORTED는 **admitted CPG 결과 없음**(`symbols/calls/flows` 비어, `substrate≠CPG`). substrate 매핑(§4.2·§6 동일): `FAILED/TIMEOUT/UNAVAILABLE`은 Python 소스가 있으면 `PYTHON_AST_FALLBACK`/아니면 `NONE`; `DISCOVERY_FAILED/UNSUPPORTED`는 폴백할 소스가 없어 항상 `NONE`(후보 0). PARTIAL 후보 채택은 아래 fail-closed 규칙.

**PARTIAL 후보 채택(fail-closed, 결정잠금 §3)**: PARTIAL 모듈의 CPG 후보는 `truncations`가 비어 있고 `parse_ratio ≥ min_parse_coverage`일 때만 채택한다. (a) `parse_ratio < min_parse_coverage` 또는 (b) `truncations` 비어있지 않음이면 **Python 모듈은 `PYTHON_AST_FALLBACK`(사유 기록), 비-Python 모듈은 CPG 후보를 채택하지 않고 coverage/telemetry만 보존**한다(잘린 CPG를 OK 결과처럼 소비하지 않는다). 이 규칙은 §4.2 교차검증·§5.3 view 채택·§6 폴백 트리거에서 동일하게 강제한다.

### 4.2 모듈 단위 계약

```python
class FileNodeV1(FrozenModel):
    file_id: Hash        # canonical_hash("cpg-file-v1", source_inventory_hash, path) — projection_id에 의존하지 않는다
    path: str            # repo-relative, POSIX, 1..4096 UTF-8 bytes, no abs/.. segment
    content_hash: Hash   # 파일 바이트 sha256 (소스 인벤토리 결속)

class SymbolNodeV1(FrozenModel):        # cpg.method (isExternal=false만)
    symbol_id: Hash      # canonical_hash("cpg-symbol-v1", module_id, file_id, full_name|name, span)
    file_id: Hash
    name: str            # 1..256 bytes
    full_name: str | None   # Joern fullName 원문 (frontend별)
    span: SpanV1

class CallEdgeV1(FrozenModel):          # cpg.call → callee. 구조 관계, flow 증거 아님
    call_id: Hash
    file_id: Hash
    span: SpanV1                        # call site
    caller_symbol_id: Hash | None       # 최상위 코드면 None
    callee_symbol_id: Hash | None       # 내부 해석 성공 시만; 외부/미해석이면 None
    callee_name: str                    # 1..256 bytes, 외부 stub 이름 (후보 근거 금지)
    resolved: bool                      # callee_symbol_id is not None

class FlowHopV1(FrozenModel):
    file_id: Hash
    span: SpanV1
    symbol_id: Hash | None
    code_digest: Hash                   # 원문 대신 해시; 원문은 source-slice 도구가 읽음

class SourceSinkFlowV1(FrozenModel):
    flow_id: Hash                       # (module_id, query_id, hop 시퀀스) 결정론 해시
    query_id: str                       # 정책(설계④) 쿼리 식별자
    source: FlowHopV1
    sink: FlowHopV1
    hops: list[FlowHopV1]               # source..sink 순서, max_hops 이하
    provenance: Literal["OBSERVED"]     # 에이전트 제안 엣지는 이 목록에 들어올 수 없다
    truncated: bool                     # True면 해당 모듈 coverage.truncations 비어있지 않아야 함(§4.2 검증) → 모듈 status PARTIAL, OK 아님

class CpgBuildInputV1(FrozenModel):     # 재현 가능한 빌드 사실만 — projection_id에 결속. status는 아래 사실들의 순수 함수(검증기 재계산)
    joern_available: bool               # Joern 런타임 존재+버전 호환. False면 빌드 미시도(→UNAVAILABLE 후보)
    provisional_smoke: bool             # 명시적 T6 smoke 플래그로 PROVISIONAL frontend(javasrc2cpg)를 활성화한 실행만 True(§4.3). 지원 주장·지표 제외
    build_outcome: Literal[             # 빌드 시도의 표현된 결과(독립 검증용 fatal 판별자)
        "NOT_ATTEMPTED",                #   DISCOVERY_FAILED/UNSUPPORTED/UNAVAILABLE (빌드 안 함)
        "PARSED",                       #   parse+query 수행됨 → status는 files_parsed/truncations로 파생
        "PARSE_TIMEOUT", "QUERY_TIMEOUT",   #   → TIMEOUT
        "BUILD_ERROR", "QUERY_ERROR"]       #   → FAILED (10/10 파싱 후 쿼리 오류도 여기)
    frontend: Frontend | None           # 지원 frontend 매핑 시 그 값; UNSUPPORTED/DISCOVERY_FAILED/UNAVAILABLE이면 None
    frontend_version: str | None        # 빌드 미시도(build_outcome==NOT_ATTEMPTED)이면 None
    joern_version: str | None           # joern_available==False이면 None
    status: ModuleStatus                # 파생값(§4.1); 검증기는 신뢰하지 않고 위 사실들로 재계산
    failure_code: str | None            # 닫힌 집합, status에 1:1 결속(§4.2); OK이면 None, 그 외 필수
    file_count: int
    loc: int | None                     # 미측정 None (0 금지)

class ModuleProjectionV1(FrozenModel):
    module_id: Hash                     # canonical_hash("cpg-module-v1", source_inventory_hash, module_root)
    module_root: str                    # repo-relative; 모듈이 아니라 단일 프로젝트면 "."
    discovery: Literal["IDENTIFIED", "FAILED"]   # 모듈/언어 탐지 결과. FAILED면 언어 식별 불가
    detected_language: str | None       # 식별된 언어 토큰(소문자 1..32, 예 "go"/"python"/"java"); discovery==IDENTIFIED이면 non-None, FAILED이면 None
    language: Literal["python", "javascript", "java", "unknown"]  # 지원-frontend 버킷: detected_language가 지원 frontend로 매핑되면 그 값, 아니면 "unknown"
    substrate: Literal["CPG", "PYTHON_AST_FALLBACK", "NONE"]   # NONE = 분석 불가 (UNSUPPORTED 등)
    fallback_reason: FallbackReason | None   # substrate==PYTHON_AST_FALLBACK일 때만 non-None (그리고 language=="python")
    build: CpgBuildInputV1
    files: list[FileNodeV1]
    symbols: list[SymbolNodeV1]
    calls: list[CallEdgeV1]
    flows: list[SourceSinkFlowV1]       # substrate=="CPG"일 때만 비어있지 않을 수 있음
    coverage: CpgCoverageV1

class CpgProjectionV1(FrozenModel):
    schema_version: Literal["cpg-projection-v1"]
    projection_id: Hash                 # canonical_hash("cpg-projection-v1", source_inventory_hash, query_set_hash,
                                        #   limits(CpgLimitsV1), 정렬된 modules[] 전체 직렬화) — telemetry 미포함
    source_inventory_hash: Hash         # 기존 Stage I 인벤토리 해시와 동일 정의
    query_set_hash: Hash                # 고정 CPGQL 쿼리 집합 + 정책(설계④) 선언 데이터 해시
    limits: CpgLimitsV1
    modules: list[ModuleProjectionV1]   # module_id 정렬, 최소 1개 (모듈 탐지 실패도 DISCOVERY_FAILED 모듈 1개로 기록)

class CpgBuildTelemetryV1(FrozenModel):   # projection_id·CpgProjectionV1 바이트 밖. projection_id로 참조
    projection_id: Hash
    module_id: Hash
    wall_ms: int | None                 # 미측정 None (0 금지)
    peak_rss_mb: int | None
    cpg_bytes: int | None
    host_limits: dict[str, int | None]  # 적용된 cgroup/ulimit 값, 미설정 None
```

- 최상위 직렬화 단위 `CpgProjectionEnvelopeV1 = {projection: CpgProjectionV1, telemetry: list[CpgBuildTelemetryV1]}`.
  벤치 기록(§7, T10)과 지표는 telemetry를 읽는다. 동일 입력 반복 시 `projection`은 바이트 동일, `telemetry`는 달라도 된다.
- 규칙: 모든 id는 canonical hash(순환 의존 금지: `file_id`·`module_id`는 `projection_id`를 입력으로 쓰지 않는다); 목록은 결정론적
  정렬; 수 제한 초과는 조용히 자르지 않고 `coverage.truncations`에 기록; `Frontend` 밖 값·미지 필드는 거부(`extra="forbid"`,
  frozen). 기존 `AnalysisGraphV1/V2`, `BenignTaintGraphV1` 필드는 불변.
- 교차 검증(검증기): 모든 `file_id`/`symbol_id` 참조는 같은 모듈 내 존재해야 한다; `substrate`와 `build.status`의 허용 조합 표를 위반하면 `PROJECTION_SCHEMA_INVALID`:
  - `substrate==CPG` ⇔ `status==OK`, **또는** `status==PARTIAL`이면서 `truncations` 비어 있고 `parse_ratio ≥ min_parse_coverage`(= §4.1 채택 조건). truncation 있거나 저커버리지인 PARTIAL은 CPG로 채택 불가.
  - `substrate==PYTHON_AST_FALLBACK` ⇔ `language=="python"` 그리고 폴백 사유 존재(`FAILED|TIMEOUT|UNAVAILABLE`, 또는 PARTIAL이면서 truncation/저커버리지).
  - `substrate==NONE` ⇔ 비-Python 실패/미지원(`UNSUPPORTED|DISCOVERY_FAILED`, 또는 비-Python 모듈의 `FAILED|TIMEOUT|UNAVAILABLE`/truncation-저커버리지 PARTIAL). 이때 후보 0.
  - **status 재계산(독립 검증, 파생값 불신)**: 검증기는 §4.1 순수-함수를 표현된 사실(`discovery`·`detected_language`·`effective_supported`·`joern_available`·`build_outcome`·`files_total`·`files_parsed`·`truncations`)로 재계산하고, 기록된 `status`와 불일치하면 `PROJECTION_SCHEMA_INVALID`. 이로써 동일 `file_count`의 Go-`UNSUPPORTED`(`discovery=IDENTIFIED`,`detected_language="go"`)와 `DISCOVERY_FAILED`(`discovery=FAILED`,`detected_language=None`), 10/10 파싱 후 `QUERY_ERROR`→`FAILED`를 모두 사실로 구분한다. 추가 불변식: `build_outcome==NOT_ATTEMPTED` ⇔ `status∈{DISCOVERY_FAILED,UNSUPPORTED,UNAVAILABLE}`; `frontend≠None` ⇔ `status∈{OK,PARTIAL,FAILED,TIMEOUT}`(빌드 시도된 지원 언어)이고 그 값은 `detected_language`의 지원 매핑과 일치; `provisional_smoke==True`는 `detected_language=="java"`에서만 허용.
  - **`failure_code` 닫힌 결속(1:1)**: `OK`→`None`; `DISCOVERY_FAILED`→`MODULE_DISCOVERY_FAILED`; `UNSUPPORTED`→`UNSUPPORTED_LANGUAGE`; `UNAVAILABLE`→`JOERN_UNAVAILABLE`; `TIMEOUT`→`CPG_BUILD_TIMEOUT`(parse) / `CPG_QUERY_TIMEOUT`(query); `FAILED`→`CPG_BUILD_FAILED`(build/0-parse) / `CPG_QUERY_FAILED`(query); `PARTIAL`→`CPG_PARTIAL`. `failure_code`가 재계산된 `status`·`build_outcome`과 불일치하면 `PROJECTION_SCHEMA_INVALID`.
  - **flow–coverage 연동**: 어떤 `SourceSinkFlowV1.truncated==True`이면 그 모듈의 `coverage.truncations`가 비어 있지 않아야 하고(따라서 status는 `PARTIAL`·`substrate≠CPG`로 채택 제외), 위반(예: `OK`+빈 `truncations`인데 truncated witness)은 `PROJECTION_SCHEMA_INVALID`. 이로써 잘린 witness가 OK 모듈을 통해 §5.3 view로 새지 않는다.

### 4.3 `SUPPORTED_FRONTENDS` — 검증 집합과 PROVISIONAL 분리

```python
VERIFIED_FRONTENDS = frozenset({"jssrc2cpg", "pysrc2cpg"})       # tier-1: 타깃 E2E 실증됨
PROVISIONAL_FRONTENDS = frozenset({"javasrc2cpg"})               # 후보: Java smoke(T6) 통과 전까지 지원 선언 아님
SUPPORTED_FRONTENDS = VERIFIED_FRONTENDS                          # 지원 판정(§7 frontend 선택)은 이 집합만 사용
```

- 지원 판정은 **`SUPPORTED_FRONTENDS`(= 검증 집합)만** 사용한다. `PROVISIONAL_FRONTENDS` 언어(Java)는 T6 통과 및 별도
  amendment 전까지 모듈 `UNSUPPORTED`로 종결하고(빌드 시도 없음) coverage에 `UNSUPPORTED_LANGUAGE`를 남긴다. 단 T6 smoke 실행
  자체는 명시적 실험 플래그로만 `PROVISIONAL`을 활성화할 수 있고, 그 결과는 지원 주장·지표에 포함하지 않는다.
- 근거: jssrc2cpg(DVNA, hook-server, nextjs), pysrc2cpg(VulnPy, PyGoat, EyalSec, Vulpy)만 실증. javasrc2cpg는 본 단위 E2E 없음.
  `Frontend` 타입 어휘(javasrc2cpg 포함)는 계약 안정을 위한 것이며 tier 선언과 무관하다.
- 목록에 없는 언어(`.go/.c/.cpp/.kt/.php/.ts` 단독 레포 등)는 **명시적 미지원**: 모듈 `status=UNSUPPORTED`, `substrate=NONE`,
  `build.frontend=None`·`frontend_version=None`, `failure_code=UNSUPPORTED_LANGUAGE`; 임의 frontend 추측·자동 선택 금지.
  승격은 별도 스펙 amendment 필요.
- Python 외 언어에는 ast 폴백이 없다 → 미지원/빌드 실패는 "정적 후보 없음 + 사유"로 종결.

## 5. CPG→Stage I 투영 어댑터

위치(권고): `src/opencheck/graph/cpg/` 신설 후보이나 WI-06이 끝나기 전에는 `src/opencheck/graph/cpg/`
로 시작하고 WI-06에서 `graph/cpg/`로 재배치한다(구 경로 재-export 쉼 1릴리스). `evaluation/`·`results/`
는 이 모듈을 import만 한다(역방향 금지, WI-01 규칙).

데이터 흐름:
```
Phase0 취득 소스(content-hash 고정)
 → 언어/모듈 판별(§7 모듈 분할) → frontend 선택(SUPPORTED_FRONTENDS 검사)
 → joern-parse (격리 서브프로세스, 타임아웃·RSS 계측) → CPG
 → 어댑터 쿼리(고정 CPGQL): cpg.file / cpg.method / cpg.call
 → 정책(설계④) source/sink → reachableByFlows → flows
 → 정규화(경로 상대화·해시·정렬·제한) → CpgProjectionV1 (+schema 검증)
 → 모듈별 `ModuleProjectionV1` 조립 → `CpgProjectionV1`(결정론) + `CpgBuildTelemetryV1`(분리)
 → Stage I 후보 경로용 `CpgStageIViewV1`(§5.3) — 기존 AnalysisGraph/Taint 계약 생산이 아님
```

투영 대응(CPG → `CpgProjectionV1` 필드):

| Stage I 요소 | CPG 원천 | `CpgProjectionV1` 위치 |
| --- | --- | --- |
| FILE | `cpg.file` (외부 stub 제외) | `FileNodeV1` |
| SYMBOL | `cpg.method` (`isExternal=false`) | `SymbolNodeV1` |
| call 관계 | `cpg.call.callee` | `CallEdgeV1` (구조 관계 — flow 증거로 쓰지 않음; 외부 callee는 `callee_symbol_id=None`) |
| source→sink | `sink.reachableByFlows(sources)` | `SourceSinkFlowV1` → 후보 witness |
| 낮은 신뢰 엣지·교차 모듈 | CPG 저신뢰 DDG 등 | 후보 근거 금지; `coverage.gaps`로만 기록 |

### 5.3 기존 consumer 계약과의 관계 (범위 교정)

실측 사실(코드 재확인): `AnalysisNodeV1`은 `module_id`·`call_context`·`branch_context`·`ordinal`(0..9999 연속)·`node_id`를
필수로 갖고, `AnalysisGraphV1` 검증기는 노드 identity 재유도(`derive_node_id`)·relation identity·call-site/branch 문맥 연쇄·witness
문맥 추적을 모두 재계산한다(`analysis_graph/contracts.py`의 `validate_graph`). `BenignTaintGraphV1`도 `context_hash`·
`caller/callee_context_hash`·witness `context_trace`를 요구한다(`taint_graph/contracts.py`). Joern CPG는 Python-ast 분석기의
call-context(k-CFA식 호출 문맥)·branch alternative·바인딩 버전 개념을 공급하지 않는다 → **`CpgProjectionV1`에서 기존 두 계약을
정직하게(위조 문맥 없이) 생산하는 매핑은 본 단위가 제공하지 않는다.**

따라서 본 단위의 소비자 계약은 **별도 호환 view `CpgStageIViewV1`** 로 한정한다:
- `CpgStageIViewV1` = `CpgProjectionV1`의 읽기 전용 파생 view(후보 witness 목록 = `SourceSinkFlowV1`, 위치·해시, substrate/모듈
  가시화). Stage I 후보 생성 경로가 이 view만 소비한다. `analysis_graph`/`taint_graph` 검증기·스키마는 호출·변경하지 않는다.
  **채택 필터(fail-closed, §4.1과 동일)**: view는 §4.1 채택 조건을 통과한 모듈의 CPG witness만 후보로 노출한다 — 즉 `substrate==CPG`(OK, 또는 truncation 없고 ≥`min_parse_coverage`인 PARTIAL) 모듈의 flow만. truncation/저커버리지로 CPG 미채택인 비-Python 모듈의 flow는 후보로 노출하지 않고 coverage/`gaps`로만 가시화한다(잘린 CPG를 witness로 위장 금지).
- 기존 `AnalysisGraphV1`/`BenignTaintGraphV1`을 CPG에서 만드는 매핑(call_context/ordinal/계약 ID 유도 포함)은 **본 단위의
  비목표**이며, 필요 시 별도 상세 설계가 계약 테스트(재검증·witness 문맥 연쇄 통과)와 함께 정의한다(§14 U3).
- 계약 테스트 T11/T13: 기존 두 스키마 diff 0, `CpgStageIViewV1`이 기존 검증기에 입력으로 전달되지 않음을 정적 검사로 고정.
- 폴백(`PYTHON_AST_FALLBACK`) 모듈은 기존 ast 분석기 출력을 그대로 사용하며 `CpgStageIViewV1`에는 `substrate`·`fallback_reason`과
  함께 "해당 모듈 후보는 ast 경로" 표지만 둔다(두 경로를 합쳐 한 flow 목록으로 위장 금지).

어댑터 요건: 순수 함수형(같은 CPG+쿼리→같은 투영, 바이트 동일); 쿼리는 코드 상수이며 타깃·모델 출력으로 바뀌지
않는다; 타깃 소스·경로 문자열을 쿼리 문자열에 보간하지 않는다(CPGQL 인젝션 방지 — 값은 파라미터/리터럴 이스케이프).
기존 소비자(`taint_graph/projection.py`·`analysis_graph/projection.py` redaction 규약)와 동일하게 원문 코드는 투영에
싣지 않고 해시+위치만 싣는다.

## 6. Python-ast 폴백

- **기본은 CPG.** 폴백 발동 조건은 아래 둘뿐이며 **모두 `language=="python"` 모듈 한정**이다. (1) CPG 빌드가 `FAILED/TIMEOUT`, 또는 `PARTIAL`이고
  **(`parse_ratio < min_parse_coverage` 또는 `truncations` 비어있지 않음)** — 즉 §4.1 채택 조건을 통과하지 못한 PARTIAL. (2) Joern 런타임 자체 부재/버전 불일치(`JOERN_UNAVAILABLE`, 모듈 `UNAVAILABLE`). 비-Python 모듈과
  미지원 언어는 폴백 대상이 아니다(§4.3) — 해당 모듈은 CPG 미채택 시 `substrate=NONE`으로 종결한다(후보 0, coverage만 보존).
- 폴백 시 `substrate=PYTHON_AST_FALLBACK`, `fallback_reason` 필수(`CPG_BUILD_FAILED|CPG_BUILD_TIMEOUT|CPG_PARTIAL|JOERN_UNAVAILABLE`).
  **조용한 폴백 금지**: 리포트·상태 표면에 폴백 사실과 사유를 노출한다.
- **혼합 금지**: 한 모듈 안에서 CPG flow와 ast flow를 섞지 않는다. substrate·`fallback_reason`은 `ModuleProjectionV1`의 필드이며
  모노레포에서 모듈별로 다를 수 있다(§4.2 검증기가 모듈 내 혼합·`fallback_reason`/`substrate` 불일치를 거부).
- ast 폴백은 기존 `analysis_graph`/`taint_graph` 코드를 변경 없이 호출한다(삭제 금지, WI-06에서 `graph/taint/` 등으로 이동).
- 폴백 결과는 CPG 동등 품질을 주장하지 않는다: 리포트에 substrate 필드를 싣고 지표 비교 시 분리한다.
- CPG 결과가 0 flow인 것은 폴백 사유가 **아니다**(정상 결과; 폴백으로 후보를 "만들어 내기" 금지).

## 7. 빌드 비용 벤치 요건과 모노레포 분할

- 모든 CPG 빌드는 `CpgBuildInputV1`(재현 사실: frontend/Joern 버전, 파일 수, LOC, 상태)과 별도 `CpgBuildTelemetryV1`
  (wall time, peak RSS, CPG 바이트, 적용 호스트 한도)을 남긴다. telemetry는 `projection_id`에 결속되지 않는다(§4.0).
  측정 못 하면 `None`(= NOT_MEASURED); **0으로 인코딩 금지**(실험 레지스트리 규칙과 동일).
- 벤치 요건: tier-1 승격 타깃마다 최소 1회 기록, 실험 README의 `PLANNED` 행에 baseline·변수·모델 역할 고정 후 실행.
  현재 증거는 VulnPy 약 10s(v6, 메모리 미측정)뿐이므로 **엔터프라이즈 규모 한계는 미측정**이며 명세는 한계를 단정하지 않는다.
  벤치 결과가 쌓이면 `§10 DECISION ⑤(b)`의 상한을 amendment로 확정한다.
- 모노레포: 모듈 루트(`package.json`/`pyproject.toml`/`pom.xml`/`setup.py` 등 manifest 기준, 결정론적 탐지)별로 CPG를
  따로 빌드·투영한다. 모듈 CPG 간 flow는 만들지 않는다(교차 모듈은 GAP으로 기록). 모듈 수 상한은 `CpgLimitsV1.max_modules`(수치는 U2), 병렬도는 구현 설정이며 결과·`projection_id`에 영향을 주지 않는다. 모듈 탐지 실패는 `DISCOVERY_FAILED` 모듈로 기록한다(빈 성공 금지).
- 빌드는 샌드박스된 서브프로세스(네트워크 없음, 타깃 코드 비실행 — `joern-parse`는 정적 파싱만), 자원 제한 적용.

## 8. 보안 불변식·오류 동작

1. 타깃 소스는 데이터다. CPG 빌드는 타깃 코드를 실행·import하지 않는다(Python 폴백 ast도 `ast.parse`만).
2. `flows[*].provenance`는 `OBSERVED` 고정. Joern 결과와 에이전트 제안(AGENT_PROPOSED/approximation edge)은 타입·목록이 분리된다.
3. 프롬프트·모델 출력이 CPGQL 쿼리 텍스트를 바꿀 수 없다. 정책(설계④)은 선언적 데이터로만 쿼리를 파라미터화한다.
4. 경로는 repo-relative로 정규화하고 심볼릭 링크/상위 탈출은 거부한다.
5. 투영은 원문 코드를 담지 않는다(해시+span). 원문 접근은 기존 read-only 증거 도구 경유.
6. 출력은 fail-closed: 스키마 검증 실패 = 실패 처리(부분 투영을 성공으로 내보내지 않음).
7. 폴백·미지원·빌드 실패는 항상 coverage/상태에 가시화된다. "발견 0"과 "분석 실패"를 구분한다.

오류 코드(안, `failure_code` 닫힌 집합 §4.2): `UNSUPPORTED_LANGUAGE`, `JOERN_UNAVAILABLE`, `CPG_BUILD_FAILED`, `CPG_BUILD_TIMEOUT`,
`CPG_QUERY_FAILED`, `CPG_QUERY_TIMEOUT`, `CPG_PARTIAL`, `MODULE_DISCOVERY_FAILED`, `PROJECTION_SCHEMA_INVALID`, `PATH_ESCAPE`, `LIMIT_EXCEEDED`.

## 9. 테스트 시나리오

| ID | 시나리오 | 기대 |
| --- | --- | --- |
| T1 | JS E2E: DVNA(고정 커밋) jssrc2cpg → 투영 → 후보 | `CpgProjectionV1` 검증 통과; 엔진 후보 수 ≥ r12 engine-discovered **5**(PoC raw 3 candidate/12 flow 대비도 누락 0). "6개 injection graph-verified"는 raw 재확인 불가로 기준에서 제외 |
| T2 | Python E2E: VulnPy pysrc2cpg → 투영 → 후보 | **substrate 비교 기준 = r12 engine-discovered 14**(`out_vulnpy.json` `candidates_discovered=14`). 12 RETAIN/2 DISCARD는 LLM 판정 결과로 substrate 동등성 기준이 아니다(별도 Stage I judge 회귀로 기록 가능). 14개와의 후보 집합 포함 관계를 diff로 기록 |
| T3 | 회귀 동등성: 각 타깃(VulnPy 14·DVNA 5·PyGoat 7 engine candidates, r12 raw)의 누락 목록 | 누락 0 또는 누락 항목마다 사유 기록(비동등이면 완료 불가). 비교 대상 정책(handler-param 근사 포함)을 동일하게 고정하고 기록 |
| T4 | 미지원 언어(예: Go 레포) 및 PROVISIONAL(Java) | 모듈 `UNSUPPORTED`/`substrate=NONE`/`UNSUPPORTED_LANGUAGE`, 폴백 없음, 후보 0, 사유 노출, `files_parsed==0` |
| T5 | pysrc2cpg 빌드 실패/타임아웃/부분(`parse_ratio<min`)/Joern 부재 주입 | Python 모듈 `PYTHON_AST_FALLBACK` + 해당 `fallback_reason`; JS 동일 주입(포함 Joern 부재)은 폴백 없이 `substrate=NONE`로 종결; 비-Python에 `fallback_reason` 설정 시 검증 실패 |
| T6 | javasrc2cpg smoke 타깃 1개 (명시적 실험 플래그) | 통과 전엔 PROVISIONAL(지원 선언·지표 제외), 통과 시 별도 amendment로 tier-1 승격 |
| T7 | 결정론: 같은 입력 2회 투영(telemetry 값은 서로 다르게 강제) | `CpgProjectionV1` 바이트 동일·`projection_id` 동일, telemetry만 상이; telemetry 필드(wall_ms/peak_rss_mb 등) 변경이 `projection_id`를 바꾸지 않음; 입력(소스 1바이트/쿼리 집합/한도) 변경은 `projection_id`를 바꿈 |
| T8 | 보안: 악성 경로명/쿼리 문자열 타깃, 모델 출력으로 쿼리 변경 시도 | 거부(`PATH_ESCAPE`)·쿼리 불변 |
| T9 | 모노레포 2모듈(Python+JS 혼합, 한 모듈 빌드 실패 주입 포함) | **모듈별** `ModuleProjectionV1`(substrate/fallback_reason/build/coverage 독립), 모듈 간 flow 없음(교차는 `gaps`), 한 모듈의 폴백이 다른 모듈 substrate를 바꾸지 않음 |
| T10 | 벤치 기록 | T1·T2 빌드가 `CpgBuildTelemetryV1`(wall/RSS/size) 작성, 미측정은 None, telemetry가 projection 바이트에 없음 |
| T11 | 계약 | `schemas/` 등록 및 로드 시 검증, 기존 AnalysisGraph/Taint 스키마 diff 0 |
| T12 | provenance 분리 | flows 목록에 non-OBSERVED 항목 주입 시 검증 실패 |
| T13 | consumer 경계 | `CpgStageIViewV1`이 기존 `AnalysisGraphV1`/`BenignTaintGraphV1` 검증기·생성기를 import/호출하지 않음(정적 검사), view는 `substrate`·`fallback_reason` 노출 |
| T14 | 무결성·fail-closed | `status`/`substrate`/`fallback_reason`/`files_parsed` 불일치, 미존재 `file_id` 참조, `DISCOVERY_FAILED`인데 빈 성공으로 위장한 입력은 모두 `PROJECTION_SCHEMA_INVALID`. **상태 분할**: `files_total==0`은 OK 불가(→`DISCOVERY_FAILED`); 전부 PARSED이나 `truncations` 있음 → `PARTIAL`(OK 거부). **truncation 채택**: truncated PARTIAL은 Python→`PYTHON_AST_FALLBACK`(`CPG_PARTIAL`)/비-Python→`substrate=NONE`·후보 0이며 `substrate==CPG`로 기록하면 검증 실패; `CpgStageIViewV1`은 truncated/저커버리지 모듈 witness를 후보로 노출하지 않음(coverage만). **치명오류 우선**: 전부 파싱(10/10)됐더라도 비-타임아웃 쿼리/빌드 오류면 `FAILED`(OK 아님)이고 `symbols/calls/flows` 비어·`substrate≠CPG`; 이를 OK/CPG로 기록하면 `PROJECTION_SCHEMA_INVALID`. **0/N 파싱**: `files_total≥1`인데 전 파일 PARSE_FAILED/SKIPPED(`files_parsed==0`)·치명오류 미선언이면 `FAILED`(Python→`PYTHON_AST_FALLBACK`/비-Python→`NONE`), OK/PARTIAL 불가. **PROVISIONAL**: javasrc2cpg 평상 실행은 `UNSUPPORTED`(smoke 플래그 아닌 한). **모듈 탐지 실패**: 소스 파일이 있어도 탐지 실패(`discovery==FAILED`, `detected_language=None`)면 `DISCOVERY_FAILED`·`substrate=NONE`. **Go-UNSUPPORTED vs DISCOVERY_FAILED**: 동일 `file_count`에서 `discovery==IDENTIFIED`·`detected_language=="go"`→`UNSUPPORTED`, `discovery==FAILED`→`DISCOVERY_FAILED`를 검증기가 표현된 필드로 구분(파생 status 불신). **well-formedness 거부**: `build_outcome==NOT_ATTEMPTED`인데 `files_parsed>0`(PARSED 파일 존재) 또는 `truncations`/`symbols`/`calls`/`flows` 비어있지 않음, 또는 `IDENTIFIED+지원 언어+joern_available`인데 `NOT_ATTEMPTED` 등 무효 사실조합은 `PROJECTION_SCHEMA_INVALID`. 단 `coverage.files` per-file 레코드는 모든 소스 파일에 대해 유지(비-PARSED status)되며 그 존재는 거부 사유가 아니다. `flow.truncated==True`인데 `coverage.truncations` 비어 있으면 검증 실패 |

실험 실행은 `docs/development/experiments/README.md`의 `PLANNED` 행 선기록 규칙을 따른다(실제 Joern 실행은 구현 단계).

## 10. DECISION NEEDED ⑤

**(a) Python-ast 폴백 범위 — RESOLVED(권고 채택 제안).** 폴백은 "Python 대상 + CPG 빌드 실패/타임아웃/부분/Joern 부재"에서만,
기본은 CPG, 모듈 단위·가시화·혼합 금지. 근거: ast는 Python 전용이라 다언어 일관성 없음, CPG가 ast가 못 잇던 클로저/
고차함수 체인을 연결(7/7), 폴백은 가용성 보험이지 품질 경로가 아님. 안전 기본값 존재(= 기존 코드 보존).

**(b) CPG 빌드 비용 상한 — owner-RESOLVED (결정잠금 2026-11-13 §3: 잠정 한도 채택).**
- 정책 구조: 타깃별 벤치 레코드 필수, 모노레포 모듈 분할, 상한 초과는 **fail-closed**(`CPG_BUILD_TIMEOUT`/`LIMIT_EXCEEDED`→Python 모듈이면 폴백, 아니면 실패 종결). 시간 상한은 기존 PoC 코드의 값
  (parse 900s, query 600s)을 잠정 기본값으로 채택(이미 3개 타깃 E2E에서 사용, 상한 초과 사례 없음).
- **owner-RESOLVED:** count 한도(`max_modules=64`, `max_files_per_module=2000`, `max_symbols=50000`, `max_calls=200000`, `max_flows=10000`, `max_hops=64`)는 §4.1 표의 **잠정치**로 구현 차단을 해제(결정잠금 §3). 메모리(RSS)·CPG 크기·LOC 상한은 `None`=`NOT_MEASURED`로 두고
  호스트 환경 제한(cgroup/ulimit)을 구현 단계에서 설정, 그 값을 build record에 남긴다. 모든 수치 확정은 T10 벤치(최소 3개 규모 구간) 후 amendment.

## 11. WI-06(graph 통합)과의 관계

WI-06은 6개 `*_graph`를 `src/opencheck/graph/` 하위 레이어(`cpg/taint/evidence/analysis_flow/repository/working`)로
통합한다. 본 단위의 어댑터·계약은 그 **`cpg` 레이어**가 된다: WI-10이 먼저 착지하고(WI-06은 구조 WI 중 최후), WI-06은
이를 흡수·재배치만 한다(계약 병합 없음, 재-export 쉼). 레이어 순서상 `cpg`는 최하위 관측 층이며 상위 레이어에서
하위로의 의존만 허용한다. WI-10 구현 시점에 `graph/cpg/`로 임시 배치하되 import 방향 규칙을 처음부터 지켜 WI-06 이동이 기계적이게 한다.

## 12. 완료 기준

1. `CpgProjectionV1`·`CpgBuildTelemetryV1` 및 하위 계약이 구현·`schemas/` 등록·로드 시 검증되고 T7·T11·T12·T13·T14 통과.
2. `SUPPORTED_FRONTENDS`가 검증 집합(jssrc2cpg·pysrc2cpg)만 선언(javasrc2cpg는 `PROVISIONAL_FRONTENDS`, T6 통과 전 지원 주장 금지), 미지원 언어가 T4처럼 명시적 종결.
3. JS·Python 각 1 타깃 E2E(T1·T2)가 CPG 경로로 후보 생성, T3 동등 이상.
4. 폴백 T5·모듈별 T9 통과, 혼합 금지·가시화 확인.
5. §14 U1·U2·U3 owner-RESOLVED(결정잠금 §1·§3): count 한도·`min_parse_coverage`는 §4.1 잠정치로 구현하고, T10 벤치 레코드 생성 후 amendment로 확정(잠정치는 구현 착수를 막지 않음).
6. 독립 Codex 리뷰 Critical/High 0, 광범위 검증(lint/typecheck/tests/`git diff --check`) 통과.
7. 리빙 문서 2종 + `docs/structure/src/` stage-i 모듈 HTML 갱신(§13), checkpoint-log 기록.

## 13. 통합 명세서·구조 문서 반영 제안(본 작업은 리빙문서 미수정)

통합 명세서: Stage I substrate 항목을 "CPG 기본, Python-ast 폴백"으로 개정하고 개발 단위 표에 본 상세 설계 링크·상태·의존(WI-06 선행/흡수, 설계④ 소비) 추가.
구조 문서: stage-i 모듈 HTML에 CPG 어댑터 경계와 폴백 분기를 "지정됨·미구현"으로 표기.

## 14. 설계결정 — **owner-RESOLVED (결정잠금 2026-11-13 §1·§3)**

세 항목 모두 owner 결정으로 해소. 수치는 구현 차단 해제용 **잠정치**이며 T10 벤치 후 amendment로 확정한다.

- **U1 — `min_parse_coverage` = `0.8`** (잠정, 결정잠금 §3). `1.0`은 단일 파싱 실패에도 폴백 과다로 Joern 목적을 훼손 → 0.8로 시작, T10 벤치로 확정.
- **U2 — `CpgLimitsV1` count 한도 = §4.1 표의 잠정치** (결정잠금 §3: `max_modules=64`, `max_files_per_module=2000`, `max_symbols=50000`,
  `max_calls=200000`, `max_flows=10000`, `max_hops=64`). 메모리·CPG 크기·LOC 상한은 `None`=`NOT_MEASURED`(호스트 cgroup/ulimit + telemetry). 전부 T10 벤치 후 amendment로 조임.
- **U3 — 기존 `AnalysisGraphV1`/`BenignTaintGraphV1` 생산 매핑 = NON-GOAL 유지** (결정잠금 §1). 본 단위는 별도 view(`CpgStageIViewV1`) 평행 생산만 하고,
  기존 계약(call_context·ordinal 미공급)으로의 전환은 정직한 매핑이 불가하므로 **별도 후속 설계**로 둔다(위조 문맥 금지).

## Amendment — 2026-11-14: 구현·독립 리뷰(C/H=0) 반영 계약 조정

owner-RESOLVED 경로 구현과 독립 Codex diff 리뷰에서 확정된 계약 델타. 기존 조항과 충돌하지 않는 정밀화:

- **§4.2/§5.3 끝점-only witness (리뷰 H1·H2·D):** pysrc2cpg CPG 빌드는 단일 CPU로도 중간 경로가 비결정(PyGoat 6빌드: 끝점·symbols·calls 동일, 중간 경로 10~12종)이다. 따라서 `SourceSinkFlowV1.route_projection: Literal["ENDPOINTS_ONLY"]` 신설, `hops = (source, sink)`(동일 줄이면 `(source,)`; max 2, 검증기 강제). **중간 경로는 투영·admission·`HOP_LIMIT`·status·`flow_id`·`projection_id` 어디에도 쓰지 않는다(끝점만).** 손실은 은폐하지 않는다: `GapKind`에 `FLOW_ROUTE_NOT_PROJECTED`(count=모듈 flow 수, 검증기 강제), view `hop_count`→`projected_hop_count`(1..2)+`route_projection`. `truncated`/`max_hops`는 계약에 남되 어댑터에서 `HOP_LIMIT`은 발생 불가.
- **flow 파서(결정론):** flow 채택·`flow_id`는 `endpoint_flows`(hop 0·최대 hop 레코드만 검증). 중간 홉 malformed/누락/중복은 무영향; 끝점 판정 불가 flow만 `MALFORMED_FLOW_RECORD`로 정직히 제외. ⇒ 같은 끝점 `[2,4]`와 `[2,bogus,4]`는 같은 flow·`projection_id`.
- **§4.1 failure_code 닫힌 집합(status별):** PARSE_FAILED={FILE_NOT_IN_CPG, CPG_BUILD_FAILED, CPG_BUILD_TIMEOUT}, SKIPPED_UNSUPPORTED=모듈 코드, SKIPPED_LIMIT=FILE_LIMIT. 모듈 수 > `max_modules`는 `LIMIT_EXCEEDED`(투영 전체 실패); `MODULE_LIMIT`은 어휘에만.
- **§3·§7 자원 상한(리뷰 H4 + 재리뷰 H1·H):** `max_memory_mb` 채택 = **3게이트 모두 충족**: ①**트리-합 RSS**(프로세스 그룹 ∪ ppid 후손의 동시 `statm` RSS 합, 50ms 샘플, peak 추적, 초과 즉시 그룹 kill — `ru_maxrss` 개별 peak가 동시 자식 합을 놓치는 틈을 닫음) ②개별 `ru_maxrss`(프로세스별 하한) ③cgroup v2(런타임 probe로 systemd user 매니저 위임 서브트리가 있으면 측정 부모를 transient scope `memory.max`=상한·`memory.swap.max`=0에서 실행, scope `memory.peak`>상한·`oom_kill`>0·판독 불가→fail-closed). `RLIMIT_AS`는 JVM이 4GiB에서도 기동 불가라 기각, `ulimit -d`(RLIMIT_DATA)는 보조. 양수 `max_loc`(Joern 전, `build.loc`·검증기 교차검증)·`max_cpg_bytes`(parse 후, 쿼리 전)는 **강제**(초과→`BUILD_ERROR`, fail-closed). telemetry `host_limits`: `rss_watchdog_mb`(트리-합)·`rss_watchdog_poll_ms`·`cgroup_memory_max_mb`(③ 미적용=None)·`max_loc`/`max_cpg_bytes`, `limit_exceeded ∈ {max_memory_mb, max_output_bytes, max_loc, max_cpg_bytes}`(미적용=None, 거짓 0 금지). stdout 256MiB·stderr 4KiB tail bound. **이 상한은 보안 경계가 아니라 자원 고갈 가드(타깃 코드 미실행). 잔여 한계:** cgroup 위임 없는 호스트에서 50ms 미만 스파이크는 ①이 놓칠 수 있고(갭 없는 하드 강제는 cgroup 위임 필요), 공유 페이지는 보수적으로 중복 계산된다.
- **§8 네트워크 격리 fail-closed (리뷰 H3):** private network namespace(`unshare --user --map-root-user --net`) 불가 또는 `isolate_network=False`면 Joern을 **실행하지 않는다**(`joern_version=None`→`UNAVAILABLE`→Python 폴백/비-Python 종결, telemetry `sandbox_refused=1`). 비격리 실행 모드는 없다(파이프라인 게이트+argv 거부 이중 차단).
- **§4.3 provisional_smoke(Medium):** 모듈별(`detected_language=="java"`)로만 적용 — 혼합 모노레포 smoke가 비-Java 모듈에서 무결성 오류를 내지 않는다.

### §12.3 / §9 T2·T3 완료기준 교정 (High5 — owner 옵션 A, 2026-11-13)

Python E2E 동등성 실증 타깃을 **PyGoat**로 한다(r12 엔진 7/7 누락 0, call-소스라 ④로 표현 가능, 결정론 Joern·LLM 0). **VulnPy는 사유부 비동등으로 종결**: (1) `get_trigger` getattr 디스패치 = §3이 명시한 CPG 비해결 한계(올바른 동작), (2) handler-param 소스(`cpg.method.name("do_.*").parameter.index(1)`)가 ④ `compile_cpgql`(call-code 전용)로 표현 불가. VulnPy T3 동등성은 **④ 파라미터-소스 확장(별도 후속 유닛)** 착지 후 재측정한다(§후속). DVNA(JS) 5/5 + PyGoat(Python) 7/7 + VulnPy 사유부 비동등으로 §12.3 "T3 동등 이상"의 의도를 충족한다.

## Amendment — 2026-11-15: F1 registration producer boundary

`CpgStageIViewV1`을 Control Room 등록용 owner-only 파일로 직렬화하는 producer(`build_stage_i_view` 호출)는 신규 단위
Control Room Registration Producer가 소유한다. 이
명세의 §5.3 in-memory view 계약·adoption 필터는 불변이다. CPG view는 run·target 결속이 없어 그 수령증은 파일-무결성(swap/tamper)만 보장하고
연관 등급을 올리지 않는다(`OWNER_ASSERTED` 유지). 커밋된 CPG 실행 드라이버 배선은 범위 밖(defer).
