# 01-intake-inventory — 대상 수집과 구조 인벤토리 (L0)

## 1. 목적과 책임

이 모듈은 **호스트 전용**이다. 판단하는 에이전트가 없다. 호스트가 하는 일은 넷이다. (1) 분석할 정확한 스냅샷을
고정한다. (2) 스냅샷의 모든 파일을 인벤토리한다(`RepoInventoryV1`). (3) 선택 도구인 Joern 투영으로 `RepoMapV1`을
만든다. (4) 싼 AST·정규식 스캔으로 **구조적 표면 인벤토리**(`SurfaceInventoryV1`)를 만든다. 구조적 표면 후보는
"여기에 진입점·입력·민감 동작처럼 생긴 코드가 있다"는 **구조 사실**일 뿐이다. 어떤 파일·영역을 분석할지, 취약 여부, 우선순위, 담당 유형,
신뢰경계의 의미는 모두 에이전트(recon, Analysis, Critique)가 판단한다(결정사항 §2.4). 표면 인벤토리는 **배치 입력도 커버리지 분모도 아니다**: 그 쓰임은
하나, [03](03-recon-coverage.md)이 recon 세션 접두부에 "구조 힌트, 계획 아님"이라는 표지를 달아 싣는 inventory digest의 재료다. 커버리지는 03의
`CoverageListV1`(recon의 `not_placed`와 단위별 Analysis 상태)로 보고하고, 이 인벤토리와 대조하지 않는다.
(5) 디코드·줄 규칙과, Python 파서 줄을 스냅샷 줄로 바꾸는 대응표(`parser_line_map`, §4.5)를 소유한다 — 08의 `defs` 도구가 쓴다.

## 2. 범위

**포함**
- 스냅샷 고정: 파일 집합 결정, 바이트 1회 읽기, `content_hash`, `tree_digest`, git `revision`.
- 파일 분류: 서빙 여부(`served`), 구체 제외 사유(`excluded_reason`), 출처 태그(`provenance`).
- `RepoMapV1` 조립과 무결성 검사. Joern 투영은 선택 도구이며, 실패는 typed gap이다.
- 구조적 표면 인벤토리: `Entrypoint`·`TrustBoundary`·`InputSource`·`SensitiveOp` 후보와 미스캔 파일 기록.

**제외**
- 어떤 표면을 누가 볼지 정하는 배치, inventory digest의 렌더와 줄 상한, 커버리지 목록 — [03](03-recon-coverage.md).
- 위협모델 적용과 유형 판단 — [02](02-threat-models.md).
- 에이전트용 읽기 도구와 과금 — [08](08-budget-clean-room.md). 이 모듈은 고정된 바이트만 넘긴다.
- Joern CPG 기질 내부 계약 — [infra/cpg-substrate.md](infra/cpg-substrate.md).
- 사용자 제외 정책(explicit exclusion). Stage 1에는 아직 없다. 생기면 `excluded_reason`에 값을 더한다.

## 3. 현재 상태와 목표 간극

**구현됨**
- **스냅샷 고정(단계 ③ 선행).** `core/repo_map.py`: `pin_snapshot`·`pin_contents` → `PinnedSnapshot`(1회 읽기, 서빙 파일 바이트만,
  읽기 전용 매핑), `SnapshotV1{source, worktree_dirty, revision}`, `InventorySkipV1`·`RepoInventoryV1.skipped`, `UNDECODABLE`, §4.5
  `decode_served`. `build_repo_inventory`는 `pin_snapshot`의 인벤토리다(그래프 호출자가 준 `revision`만 덮어쓴다). `served`와
  `provenance`는 독립 축이다.
- `graph/cpg/discovery.py`: `collect_complete`(완전 스냅샷 1회 읽기 + 건너뛴 이름과 사유 + `source` + HEAD `revision`·객체 기준 dirty 재료),
  `SnapshotUnpinnable`. `collect_inventory(complete=True)`는 `collect_complete`의 파일 바이트만 돌려준다(기존 호출자 불변).
  기본 순회(`complete=False`)는 그대로다.
- `evaluation/scoring/static_domain/pipeline.py`는 `pin_snapshot` 하나로 돌고(`_served_text` 삭제), Verifier 스냅샷은 §4.5 규칙과
  고정 해시로 만든다. `stage1_run.py`는 한 번 고정한 스냅샷을 파이프라인에 넘기고 그 `revision`을 인계에 싣는다.
- `graph/repo_graph.py`: `RepoMapV1`과 참조 무결성 검사(`build_repo_map`).
- `graph/joern_projection.py`: `build_repo_map_with_joern`, `JoernProjectionError`(코드 12개),
  `project_graph_or_gap`/`GraphGap`. 도구 실패는 gap, `SNAPSHOT_CHANGED`만 전체 실패다.

**남은 것 (S1 목표와의 간극)**
1. `provenance="generated"`는 타입에만 있고 아무 규칙도 붙이지 않는다. vendor 판정은 `graph/cpg/discovery.py`의 `is_vendor_path`
   (`node_modules`·`bower_components`)뿐이라 Python식 벤더링(`_vendor/`, `third_party/` 등)은 `first_party`로 찍힌다. recon digest의 트리 요약이
   vendor·generated 개수를 보이므로(03) S1-01이 고친다.
2. 구조적 표면 인벤토리가 없다. 지금은 `core/dispatch.py`의 `build_floor`가 위협모델 정규식으로 (파일×위협모델)을 전수 열거하고
   `evaluation/scoring/static_domain/pipeline.py`의 `run_pipeline`이 그 단위로 돈다.
3. 파서 줄 대응표가 없다. 08 뷰의 `MeteredSnapshotView.defs`(`core/metered_view.py`)는 `ast.parse("\n".join(self.lines(path)))`의 `lineno`를 스냅샷 줄로
   그대로 쓴다. `decode_served`는 `\n`으로 나눈 각 줄에서 **끝 CR 하나만** 지우므로, 다시 이은 텍스트는 CRLF 경계의 CR은 잃지만 줄 **안의** 단독 CR은
   그대로 갖는다. 파서는 그 안쪽 CR을 줄 바꿈으로 세므로 그 뒤 정의의 `lineno`가 스냅샷 줄보다 커진다(독립 리뷰 r2 M4, R2-I13). 예: `x = 1\rdef f():\n    return 2\n`의
   스냅샷 줄 1은 `x = 1\rdef f():`인데 파서는 `def f`를 줄 2로 센다. §4.5 `parser_line_map`이 고친다(S1-01, 08 `defs`가 S1-08a에서 쓴다).
4. `RepoMapV1`에 그래프 상태 필드가 없다(§4.3). S1의 런은 Joern을 부르지 않으므로 S1 범위 밖이다 — Joern을 Stage 1 런에 다시 넣는 단위가 함께 맡는다.

**재사용·변경·삭제 (S1)**
- 재사용: `pin_snapshot`·`pin_contents`·`PinnedSnapshot`·`decode_served`·`RepoInventoryV1`·`collect_complete`, `RepoMapV1`과 Joern 투영(그대로).
- 변경: `core/repo_map.py`의 provenance 분류(§4.2), `graph/joern_projection.py`의 어휘 상수를 `core/surface_rules.py`에서 import(동작 불변).
- 신규: `parser_line_map`(§4.5), `core/surface_rules.py`·`core/surface_inventory.py`(§4.4).
- 삭제(소유 03, S1-03): `core/dispatch.py`의 `build_floor`·`_taint_seed_scan`·`WorkUnitV1`(결정사항 §2.4: 정규식 floor 배치 폐기).

## 4. 입력·출력 계약

입력은 대상 저장소 루트 경로 하나와 `repo_label`이다. 라벨·정답지·실험 결과 경로는 입력이 아니다.

### 4.1 스냅샷 (`core/repo_map.py`)

`SnapshotV1`

| 필드 | 타입 | 규칙 |
|---|---|---|
| `repo` | `str` | 비어 있지 않음. 사람이 읽는 이름 |
| `revision` | `str \| None` | git이면 `HEAD` 커밋 40자 hex, 아니면 `None` |
| `source` | `"git" \| "filesystem"` | 파일 집합을 정한 방법 |
| `worktree_dirty` | `bool \| None` | git이면 추적 파일에 커밋되지 않은 변경이 있는지. filesystem이면 `None` |
| `tree_digest` | `str` | 64자 hex. 경로순으로 `"{path}:{bytes}:{content_hash}\n"`을 이은 바이트의 sha256 |

내용의 신원은 `tree_digest`다. `revision`은 참고값이다. `worktree_dirty=true`여도 실패가 아니다. 기록만 한다.

`PinnedSnapshot` (frozen dataclass, 직렬화하지 않음) = `inventory: RepoInventoryV1` + `contents: Mapping[str, bytes]`
(읽기 전용 매핑, 서빙 파일만). 하류 모듈은 디스크를 다시 읽지 않고 이 `contents`만 쓴다. 예외는 Joern 스테이징이다.
스테이징은 바이트를 `content_hash`와 다시 대조한다.

### 4.2 인벤토리 (`core/repo_map.py`)

`InventoryEntryV1`

| 필드 | 타입 | 규칙 |
|---|---|---|
| `path` | `str` | 저장소 상대 POSIX 경로. `..`·절대 경로 불가 |
| `lang` | `str \| None` | 확장자로만 정한 소스 언어. 매니페스트는 `None` |
| `bytes` | `int ≥ 0` | |
| `content_hash` | `str` | sha256 64자 hex |
| `served` | `bool` | `excluded_reason is None`과 정확히 같다 |
| `excluded_reason` | `"BINARY" \| "OVERSIZE" \| "UNDECODABLE" \| None` | 비서빙의 구체 사유. 다른 값은 없다 |
| `provenance` | `"first_party" \| "vendor" \| "generated"` | 출처 태그. `served`에 영향 없음 |
| `provenance_rule` | `str \| None` | 태그를 붙인 규칙 id(예: `dir:node_modules`, `marker:@generated`). `first_party`면 `None` |

- `BINARY`: 앞 8 KiB에 NUL 바이트. UTF-16/32 BOM으로 시작하면 바이너리가 아니다.
- `OVERSIZE`: `bytes > max_served_bytes`(기본 `DEFAULT_MAX_SERVED_BYTES = 120_000`).
- `UNDECODABLE`: 바이너리·과대가 아닌데 UTF-8(BOM 허용)과 BOM이 가리키는 UTF-16/32로 모두 디코드 실패.

`InventorySkipV1 {path, reason}`: 스냅샷에 이름은 있지만 정규 파일이 아닌 항목. `reason ∈ {"SYMLINK", "GITLINK",
"SPECIAL_FILE", "MISSING_TRACKED"}`. 읽지 않고 기록만 한다.

`RepoInventoryV1 {snapshot, entries, skipped, served_count, excluded_count, bytes_total}`. `entries`는 경로순·중복 없음,
`skipped`와 경로가 겹치지 않음, 카운트는 `entries`와 일치 — 유일한 생성자 `pin_contents`가 구성으로 보장한다(모델 검증기는 두지 않는다).
`skipped`는 `tree_digest`에 들어가지 않는다. `SnapshotV1`의 `source`·`worktree_dirty`는 모델 기본값(`"filesystem"`, `None`)이 있고
`pin_contents`가 늘 채운다.

**provenance 규칙**(경로·헤더만 본다. 처음 맞는 규칙이 이긴다).
1. vendor 디렉터리 세그먼트: `node_modules`, `bower_components`, `vendor`, `vendors`, `_vendor`, `third_party`,
   `site-packages`, `dist-packages` → `vendor`, `provenance_rule="dir:<segment>"`.
2. 생성물 디렉터리·이름: `__pycache__`, `.mypy_cache`, `.pytest_cache`, `.ruff_cache`, `.tox`, `.venv`, `venv`,
   `*_pb2.py`, `*_pb2_grpc.py`, `*.min.js`, `*.min.css` → `generated`, `dir:`/`name:` 규칙 id.
3. 생성물 표식: 앞 2 KiB에 `@generated`, `Code generated`, `DO NOT EDIT`, `autogenerated` 중 하나(대소문자 무시) →
   `generated`, `marker:<표식>`.
4. 그 외 `first_party`.

태그는 배제가 아니다. 읽을 수 있는 vendor·generated 텍스트도 `served=true`이고 표면 스캔 대상이며 도구로 읽힌다.

### 4.3 저장소 지도 (`graph/repo_graph.py`)

`RepoMapV1 {snapshot, input_inventory, entry_points, call_edges, security_context, stats, graph_status, graph_gap}`.
기존 필드(`EntryPointV1`, `CallEdgeV1`, `SecurityContextV1`, `RepoMapStatsV1`)와 참조 무결성 규칙은 그대로다.
추가 필드:

- `graph_status ∈ {"NOT_REQUESTED", "PROJECTED", "GAP"}`.
- `graph_gap: GraphGapV1 | None`. `GraphGapV1 {code, detail}`. `code ∈ TOOL_FAILURE_CODES`, `detail` ≤ 500자.
- 불변식: `GAP ⇔ graph_gap ≠ None`. `NOT_REQUESTED`·`GAP`이면 `entry_points`·`call_edges`·`security_context`가 비어 있다.

Stage 1 기본값은 `NOT_REQUESTED`다. Joern은 선택 도구다. 그래프 확장은 에이전트 추론이고(witness-free), 모든
족적 엣지는 `llm_inferred`다([05](05-footprint-graph.md)). Joern 사실은 에이전트에게 주는 맥락일 뿐 등급 근거가 아니다.

Joern 오류 코드(`graph/joern_projection.py`의 `ERROR_CODES`):

| 분류 | 코드 | 동작 |
|---|---|---|
| 경계 실패 (`BOUNDARY_FAILURE_CODES`) | `SNAPSHOT_CHANGED` | 전체 런 fail-closed |
| 도구 실패 (`TOOL_FAILURE_CODES`) | `JOERN_UNAVAILABLE`, `NO_PROJECTABLE_FILES`, `JOERN_PARSE_FAILED`, `JOERN_QUERY_FAILED`, `JOERN_OUTPUT_INCOMPLETE`, `JOERN_OUTPUT_MALFORMED`, `CPG_FILE_MISMATCH`, `CPG_REFERENCE_UNKNOWN`, `SOURCE_UNPARSEABLE`, `CPG_COVERAGE_GAP`, `AMBIGUOUS_FILE_PATH` | `graph_status="GAP"`, Analysis는 read/search로 계속 |

### 4.4 구조적 표면 인벤토리 (`core/surface_inventory.py`, 신규)

`SurfaceCandidateV1`

| 필드 | 타입 | 규칙 |
|---|---|---|
| `id` | `str` | `"{kind}:{path}:{line}:{rule_id}"`. 결정론. 런 안에서 유일 |
| `kind` | `"Entrypoint" \| "TrustBoundary" \| "InputSource" \| "SensitiveOp"` | |
| `subkind` | `str` | 규칙 계열(아래 표). 닫힌 어휘 |
| `path` | `str` | 서빙 파일 |
| `line` | `int ≥ 1` | |
| `symbol` | `str \| None` | 둘러싼 함수·클래스 qualname. 모듈 수준이면 `None` |
| `rule_id` | `str` | 맞은 규칙 id |
| `detail` | `str` | ≤ 120자. 맞은 이름(예: `subprocess.run`) |

| kind | subkind 예 | 규칙 원천 |
|---|---|---|
| `Entrypoint` | `route`, `class_view`, `wsgi_app`, `asgi_app`, `cli`, `main_guard`, `task`, `event` | 라우트·뷰·CLI·태스크·이벤트 데코레이터, 앱 생성 호출, `__main__` 가드 |
| `TrustBoundary` | `auth_decorator`, `auth_call`, `csrf_exempt`, `http_hook`, `permission_class` | 인증·권한 데코레이터와 호출, CSRF 예외, 요청 훅 |
| `InputSource` | `request_attr`, `handler_param`, `argv`, `stdin`, `env`, `socket_recv` | `request.args/form/json/...`, 진입점 함수의 인자, `sys.argv`, `input()`, `os.environ`/`getenv`, `recv` |
| `SensitiveOp` | `sink.sql`, `sink.command`, `sink.code_eval`, `sink.deserialization`, `sink.template`, `sink.file_path`, `sink.http_request`, `sink.redirect`, `sink.ldap`, `sink.xpath`, `state.write`, `config.setting` | `SINK_RULES`, ORM 저장·삭제 호출, 보안 관련 설정 키 |

`SurfaceScanGapV1 {path, reason}`. `reason ∈ {"NO_RULESET", "SYNTAX_ERROR", "AST_LIMIT", "CAP_REACHED"}`.

`SurfaceInventoryV1 {tree_digest, rules_version, candidates, scanned, gaps, counts_by_kind}`.
- `tree_digest`는 4.1과 같아야 한다.
- `rules_version`: 규칙 어휘를 정렬 직렬화한 sha256 앞 16자.
- `candidates`: `(path, line, kind, rule_id)` 순 정렬.
- **스캔 누락 금지**: 모든 서빙 파일은 `scanned`에 있거나 `gaps`에 있다. 둘 다이거나 둘 다 아니면 검증 실패.
  `CAP_REACHED`만 `scanned`와 `gaps`에 함께 있을 수 있다.
- 한도: 파일당 후보 `MAX_SURFACE_PER_FILE = 200`. 넘으면 앞 200개를 남기고 `CAP_REACHED`. 정규식은 줄 길이
  2,000자까지만 본다. 런 전체 후보 수에는 상한이 없다 — recon에게 보이는 줄 수는 03 digest가 정하고 접는다(표시 상한이지 거르기가 아니다).

규칙 어휘는 `core/surface_rules.py`(신규) 한 곳에 둔다. `graph/joern_projection.py`의 데코레이터·호출·`SINK_RULES` 상수를
이 모듈로 옮기고 Joern 투영은 import해서 쓴다. 어휘에 대상 프로젝트 이름·경로는 없다.

### 4.5 디코드와 줄 규칙 (`core/repo_map.py`)

**단계.** 디코드 규칙은 단계 ③ 선행으로 구현됐고 유일한 규칙이다. 옛 `pipeline._served_text`·`prompt_common._render_file`은 지워졌다. `parser_line_map`은 S1-01이 더한다.

서빙 파일의 바이트를 텍스트·줄로 바꾸는 규칙은 **하나**이고 파서(03·04)·렌더러(08 metered view)·Verifier 스냅샷(07 `SnapshotFileV1`)이
모두 이 함수를 쓴다. 각자 디코드하지 않는다.

`decode_served(raw: bytes) -> DecodedTextV1{text: str, encoding: "utf-8" | "utf-8-sig" | "utf-16" | "utf-32", lines: tuple[str, ...]}`.
- 인코딩: UTF-32 BOM → `utf-32`, UTF-16 BOM → `utf-16`, UTF-8 BOM → `utf-8-sig`(BOM 제거), 그 외 `utf-8`(strict). 실패는 `UNDECODABLE`(§4.2)이고
  그런 파일은 서빙되지 않으므로 이 함수가 서빙 파일에서 실패하는 일은 없다(실패하면 배선 결함).
- 줄: `text`를 `\n`으로만 나누고 각 줄 끝의 `\r` 하나를 지운다. 텍스트가 `\n`으로 끝나면 마지막 빈 조각은 줄이 아니다. 줄 번호는 1부터의
  **절대 번호**다(지금 `_lines`와 같은 규칙). U+2028 같은 다른 줄 구분 문자는 줄을 나누지 않는다(렌더러가 `⟪U+XXXX⟫`로 표시).
- **해시는 원래 바이트의 것이다.** 파일의 `content_hash`는 늘 `sha256(raw)`(§4.2)이고 디코드한 텍스트를 다시 인코딩한 값의 해시가 아니다.
  렌더 머리·`CitationV1.content_hash`·`SnapshotFileV1.content_hash`가 모두 이 값이다.
- **파서 줄 대응표 (M4).** `parser_line_map(text: str) -> tuple[int, ...]`는 디코드한 원문 `text`(`DecodedTextV1.text`)에서 Python 파서가 세는 줄 k(1부터)를
  스냅샷 줄 번호로 바꾸는 표다(`result[k-1]`). 원문을 한 번 훑으며 두 카운터를 1에서 시작한다: LF는 양쪽을, CRLF(CR 바로 뒤 LF)는 양쪽을 한 번, **단독 CR**은
  파서 카운터만 올린다. 파서 줄 k의 스냅샷 줄은 그 파서 줄이 시작될 때의 스냅샷 카운터다. 그래서 단독 CR로 나뉜 두 파서 줄은 같은 스냅샷 줄을 가리킨다.
  파서는 다른 줄 구분자(U+2028 등, form feed)를 줄로 세지 않으므로 표에 영향이 없다. 표 밖의 파서 줄(텍스트 끝을 넘음)은 변환할 수 없고, 08 `defs`는 그
  정의를 위치 미확인으로 돌려준다. 파서에는 표를 계산한 바로 그 원문 `text`를 넘긴다. `lines`를 `\n`으로 다시 이은 텍스트는 각 줄 끝 CR 하나씩을 잃어
  원문과 다른 텍스트이므로(줄 안의 단독 CR은 남는다, §3) 그 텍스트의 파서 줄에는 이 표가 맞지 않는다.
  예: `x = 1\rdef f():\n    return 2\n` → 파서 줄 1·2·3이 스냅샷 줄 1·1·2. `def f`(파서 2)는 스냅샷 1이다.
- 해시 호환: 단계 ③ 이전 렌더러는 `sha256(text.encode("utf-8"))`를 썼다. 두 값은 **원래 바이트가 BOM 없는 UTF-8인 파일에서만** 같다. BOM·UTF-16/32
  파일은 이 규칙이 정의다.

## 5. 알고리즘과 데이터 흐름

모든 단계가 **[호스트]** 다. 에이전트 단계는 이 모듈에 없다.

1. **[호스트] 파일 집합 결정.** 루트가 실제 디렉터리인지 확인한다. 루트가 git 작업 트리 안이면(`git ls-files -s -z --cached -- .` 성공)
   그 인덱스 항목(모드, 객체 id, 스테이지, 경로)이 진실이다(루트가 저장소의 하위 디렉터리여도 같다). 루트에 `.git`이 있는데 그 명령이
   실패하면 `SNAPSHOT_UNPINNABLE`로 멈춘다. 작업 트리가 아니면 VCS 디렉터리만 건너뛰는 순회를 한다. 모든 git 하위 프로세스는
   `-c core.fsmonitor=false`로 실행하고 객체·인덱스만 읽는 명령(`ls-files`, `ls-tree`, `rev-parse`)만 쓴다 — 대상 `.git/config`가
   지정한 fsmonitor 훅이나 clean/smudge 필터 명령은 고정 중에 실행되지 않는다.
2. **[호스트] 1회 읽기.** git 스냅샷은 작업 트리 항목을 건드리기 전에 인덱스 모드로 먼저 가른다: 모드 `160000`은 `GITLINK`(그 경로에
   무엇이 있든 읽지 않는다), `120000`은 `SYMLINK`(읽지 않는다). 정규 모드 항목은 경로의 모든 구성요소를 `lstat`한다: 없으면
   `MISSING_TRACKED`, 심볼릭 링크 구성요소가 있으면 `SYMLINK`, 있지만 정규 파일이 아니면(디렉터리, fifo 등) `SPECIAL_FILE`.
   filesystem 순회는 심볼릭 링크를 `SYMLINK`, 정규 파일이 아닌 항목을 `SPECIAL_FILE`로 남긴다. 건너뛴 항목은 `skipped`에 사유와 함께
   남기고 읽지 않는다. 정규 파일만 바이트를 읽는다.
3. **[호스트] 분류.** `content_hash` → `excluded_reason`(BINARY → OVERSIZE → UNDECODABLE 순) → provenance 규칙(4.2).
4. **[호스트] 고정.** `tree_digest`, `revision`(`git rev-parse HEAD`), `worktree_dirty`를 계산해 `PinnedSnapshot`을 만든다.
   `worktree_dirty`는 객체만 읽는 명령으로 정한다: 인덱스 항목(1단계)과 HEAD 항목(`git ls-tree -r -z HEAD -- .`)을 비교해 다음 중
   하나라도 참이면 `true` — 인덱스와 HEAD의 경로 집합이 다르다, 한 경로의 (모드, 객체 id)가 다르다, 스테이지 ≠ 0인 인덱스 항목이 있다,
   정규 모드 추적 항목이 건너뛰어졌다(`MISSING_TRACKED`·`SPECIAL_FILE`, 또는 작업 트리에서 심볼릭 링크로 바뀌어 `SYMLINK`), 읽은 파일의 고정 바이트의 git blob id
   (`"blob <len>\0" + bytes`, 인덱스 객체 id가 40자리 hex면 SHA-1, 64자리면 SHA-256)가 인덱스 객체 id와 다르다. 필터를 적용하지 않으므로
   autocrlf나 필터 때문에 바이트가 객체와 다른 파일은 dirty로 읽힌다. 심볼릭 링크·gitlink 항목의 작업 트리 내용은 비교하지 않는다.
   HEAD가 없으면 `revision`·`worktree_dirty`는 `None`이다.
5. **[호스트] 표면 스캔.** 서빙 파일마다 한 번.
   - `lang == "python"`: `ast.parse`로만 읽는다(실행·import 없음). 데코레이터·호출·속성 접근·대입을 4.4 규칙과 맞춘다.
     별칭 import(`from subprocess import run as r`)는 파일 안에서 풀어 맞춘다.
   - 설정 파일(`.yaml/.yml/.toml/.ini/.cfg/.env/.json`, `settings*.py`의 모듈 대입): 보안 관련 키 정규식(`debug`,
     `secret`, `verify`, `ssl`, `cors`, `allowed_hosts`, `password`, `token`, `csrf`, `session` 계열) → `config.setting`.
   - 그 외 서빙 파일: `NO_RULESET` gap. 후보는 없다. 이 모듈은 gap을 `SurfaceInventoryV1.gaps`에 올리기만 한다. gap은 "이 파일은 스캔 규칙이 없다"는
     구조 사실이고, recon에게 어떻게 보일지는 03 digest가 정한다.
6. **[호스트] 그래프(선택, S1 밖).** `graph_mode="joern"`일 때만 `project_graph_or_gap(build_repo_map_with_joern ...)`을 부른다.
   결과를 4.3 `graph_status`로 기록한다. 기본은 `NOT_REQUESTED`. S1의 런은 이 단계를 부르지 않는다.
7. **[호스트] 산출.** 결과는 메모리 값(`PinnedSnapshot`, `SurfaceInventoryV1`)이다. 런 디렉터리에 따로 쓰지 않는다. 보고와 인계는 스냅샷 신원
   (`repo`·`revision`·`tree_digest`)만 싣는다(09 §4.5, 10 §4.2).

데이터 흐름: `repo_root → PinnedSnapshot → SurfaceInventoryV1 → 03 recon digest`, `PinnedSnapshot → 08 도구(recon·Analysis·Critique의 읽기) · 07 인용 검사`.

## 6. 보안 불변식

1. **조용한 누락 금지.** 스냅샷의 모든 이름은 `entries` 또는 `skipped`에 있다. 비서빙은 구체 사유가 있을 때만이다.
2. **태그는 배제가 아니다.** `provenance`는 `served`·표면 스캔을 바꾸지 않는다.
3. **호스트는 판단하지 않는다.** 표면 후보에는 등급·심각도·취약 여부·우선순위가 없다. 후보 수가 많아도 호스트가 거르지 않는다. 표면 인벤토리는
   배치·커버리지·후보 어디에도 조건으로 쓰이지 않는다(recon digest의 힌트일 뿐이다).
4. **대상 코드 미실행.** `ast.parse`와 바이트 읽기만 한다. 대상 모듈을 import하지 않는다. Joern은 `JoernExecutor`(네트워크 격리)로만 돈다.
5. **경계.** 저장소 밖 경로와 심볼릭 링크는 따라가지 않는다. 경로 철자 위반(`..`, 절대 경로)은 fail-closed다.
6. **대상 토큰 금지.** `surface_rules.py`와 provenance 규칙에 특정 대상의 이름·경로가 없다(정적 테스트).
7. **결정론.** `SurfaceInventoryV1`의 JSON 직렬화는 같은 스냅샷 바이트(`tree_digest`)와 같은 `rules_version`이면 바이트 단위로 같다. `RepoInventoryV1`·`RepoMapV1`은
   `SnapshotV1` 메타데이터(`revision`, `worktree_dirty`, `source`, `repo`)도 담으므로, 같은 트리 바이트라도 HEAD가 다르거나 작업 트리 상태가
   다르면 달라진다. 그 둘의 결정론 조건은 "같은 바이트 + 같은 스냅샷 메타데이터 + 같은 `rules_version`"이다.
8. **라벨 비접근.** 이 모듈은 대상 루트 밖을 읽지 않는다. 정답지·`results/`는 입력이 아니다.
9. **계층 방향.** `core/surface_inventory.py`·`core/surface_rules.py`는 `opencheck.graph.cpg`를 import하지 않는다
   (`tests/arch/test_graph_cpg_direction.py`의 허용 importer는 `core/repo_map.py`와 `graph/joern_projection.py`뿐).

## 7. 오류 처리

| 실패 | 동작 |
|---|---|
| 루트가 디렉터리 아님, 경로 철자 위반 | fail-closed `PathEscapeError` |
| `.git` 있음 + `git ls-files` 실패 | fail-closed `SNAPSHOT_UNPINNABLE` |
| 심볼릭 링크·gitlink·특수 파일·사라진 추적 파일 | 보존: `skipped`에 기록, 런 계속 |
| 바이너리·과대·디코드 불가 | 보존: `served=false` + 사유 |
| Joern 도구 실패(`TOOL_FAILURE_CODES`) | typed gap: `graph_status="GAP"`, 런 계속 |
| `SNAPSHOT_CHANGED`(스테이징 바이트 ≠ `content_hash`) | fail-closed, 전체 런 중단 |
| Python `SyntaxError` | typed gap: `SYNTAX_ERROR`, 파일은 서빙되고 도구로 읽힌다 |
| `RecursionError`·`MemoryError`(깊은 AST) | typed gap: `AST_LIMIT` |
| 파일당 후보 200 초과 | typed gap: `CAP_REACHED`, 앞 200개 보존 |
| 서빙 Python 파일 0개 | 실패 아님. Joern을 요청했으면 `NO_PROJECTABLE_FILES` gap |

## 8. 다른 모듈과의 인터페이스

| 모듈 | 받는 것 / 주는 것 |
|---|---|
| [02](02-threat-models.md) | `lang`·`provenance`를 위협모델 언어 적용 판단의 입력으로 준다 |
| [03](03-recon-coverage.md) | `SurfaceInventoryV1`과 `RepoInventoryV1`을 준다. 03은 이것으로 recon 접두부의 inventory digest(트리 요약·표면 후보 줄)를 렌더하고, `check_recon_plan`이 계획의 `inventory_refs`가 이 인벤토리의 후보 id인지 본다. 03이 읽는 필드는 `SurfaceCandidateV1{id, kind, subkind, path, line, symbol, detail}`, `SurfaceScanGapV1{path, reason}`, `InventoryEntryV1{path, lang, served, provenance}`이다. 배치 입력도 커버리지 분모도 아니다. 이 모듈은 span(`line_end`)을 주지 않는다 |
| [04](04-analysis-agent.md), [06](06-critique-refine.md) | `PinnedSnapshot.contents`를 08 호스트 도구(`ls`·`grep`·`read`·`defs`·`refs`)를 통해 준다. Joern은 S1에서 쓰지 않는다 |
| [05](05-footprint-graph.md) | 노드 id `file:line[:symbol]`와 같은 좌표계를 쓴다. 호스트는 표면 후보로 그래프 노드를 만들지 않는다(그래프는 빈 채로 시작, 05) |
| [07](07-orchestration.md) | `verify_citations`의 스냅샷은 `contents`와 `content_hash`로 만든다. 인용의 `content_hash`도 이 파일 해시다(창이 부분이어도) |
| [08](08-budget-clean-room.md) | 08의 도구는 디스크가 아니라 `contents`와 서빙 집합 위에 선다. `defs`가 §4.5 `parser_line_map`을 쓴다. digest 렌더는 장부에 아무것도 과금하지 않는다(증거 키는 08의 `path:`·`dir:`·`line:<n>:<path>`뿐) |
| [09](09-scoring-experiments.md), [10](10-stage2-dynamic.md) | 보고와 `stage1-handoff.json` v2의 `snapshot{repo, revision, tree_digest}`에 이 모듈의 스냅샷 신원을 넣는다 |

## 9. 테스트 시나리오

이 모듈에는 LLM 호출이 없다. **실 LLM 테스트는 해당 없음** — 판단 단계가 없기 때문이다. 모두 오프라인이다.
실 Joern은 opt-in 통합 테스트(기존 `tests/graph/test_joern_projection.py` 패턴)로만 돈다.

- 인벤토리: 텍스트·바이너리·UTF-16 BOM·과대·디코드 불가 파일이 각 사유로 분류됨. `served ⇔ excluded_reason is None`. (구현됨)
- provenance(S1-01): `pip/_vendor/x.py`→`vendor`·`dir:_vendor`, `api_pb2.py`→`generated`·`name:*_pb2.py`, `# @generated` 헤더→`generated`·`marker:@generated`,
  셋 다 `served=true`. `first_party`면 `provenance_rule=None`. 기존 픽스처의 `served` 값 불변.
- 누락 없음: git 픽스처에 심볼릭 링크·서브모듈·삭제된 추적 파일 → 각각 `skipped` 사유. 파일시스템 픽스처의 심볼릭 링크도 같은 사유. (구현됨)
- `.git` 있고 `git` 실행 실패(PATH 조작) → `SNAPSHOT_UNPINNABLE`. (구현됨)
- 고정: 같은 트리 두 번 → 같은 `tree_digest`. 한 바이트 변경 → 다름. 더러운 작업 트리 → `worktree_dirty=true`. (구현됨)
- dirty·명령 경계: 깨끗함 → `false`, 스테이지 안 된 수정·스테이지만 된 수정·삭제된 추적 파일 → `true`. 대상 `.git/config`의
  `core.fsmonitor`·clean 필터 스크립트는 고정 중 실행되지 않음(마커 파일 미생성). 인덱스 gitlink(`160000`)는 체크아웃이 없거나
  그 경로에 정규 파일이 있어도 `GITLINK`이고 바이트를 서빙하지 않음. 디렉터리로 바뀐 정규 추적 파일 → `SPECIAL_FILE`. (구현됨)
- 1회 읽기: `PinnedSnapshot` 생성 뒤 디스크 파일을 바꿔도 `contents`는 그대로. Joern 스테이징은 `SNAPSHOT_CHANGED`. (구현됨)
- 표면(S1-01): Flask 라우트·Django 뷰·Click 명령·`@login_required`·`request.args`·`subprocess.run`·`cursor.execute`·`DEBUG = True`
  픽스처에서 기대 후보(kind·subkind·line)가 나옴. 별칭 import도 잡음.
- 표면 gap(S1-01): `SyntaxError` 파일, 깊은 중첩 파일, 후보 201개 파일, README → 각 `reason`. 스캔 누락 금지 위반 입력 → 검증 실패.
- 결정론(S1-01): 같은 입력 두 번 → `SurfaceInventoryV1` JSON 바이트 동일. `rules_version`은 어휘가 바뀔 때만 바뀜. 같은 트리 바이트에서 커밋만 다른
  두 git 픽스처 → `SurfaceInventoryV1`은 같고 `RepoInventoryV1`은 `revision`만 다름.
- 디코드(§4.5): BOM 없는 UTF-8·UTF-8 BOM·UTF-16 LE BOM·UTF-32 BOM·CRLF·끝 개행 없음 파일 각각 → `lines`와 절대 줄 번호, `content_hash = sha256(raw)`.
  UTF-8 BOM 파일 → 그 파일에서 인용한 줄이 07 `verify_citations`를 통과. (구현됨)
- 정적 검사(S1-01): `surface_rules.py`·provenance 규칙 문자열에 픽스처·코퍼스 대상 이름이 없음.
- 계층: `tests/arch/test_graph_cpg_direction.py` 통과.
- 파서 줄 대응표(S1-01, M4): `x = 1\rdef f():\n    return 2\n` → `(1, 1, 2)`. LF만·CRLF만 파일 → 항등 표. 단독 CR 둘 연속 → 파서 세 줄이 같은 스냅샷 줄.
  `x\r\r\n` 끝 → 파서 줄 1·2가 스냅샷 1, 파서 3이 스냅샷 2. 끝 개행 없는 파일. 실제 `ast.parse(text)`의 정의 `lineno`를 표로 바꾼 값이 그 정의가 있는
  스냅샷 줄과 같다(픽스처는 무해한 합성 코드). 08 `defs`가 이 표로 단독 CR 파일에서 스냅샷 줄을 돌려주는 사례는 08 테스트가 소유한다.

## 10. 구현 단계

이 모듈의 S1 Task는 **S1-01** 하나다(README "구현 단위와 리뷰 게이트" 순서 1). S1-08a의 `defs`와 S1-03의 recon digest·`check_recon_plan`이 이 Task의
결과를 쓴다. 스냅샷 고정(`pin_snapshot`, §4.1·§4.2의 `skipped`·`UNDECODABLE`, §4.5 `decode_served`)은 단계 ③ 선행으로 이미 구현됐다.
S1 밖: §4.3 `RepoMapV1.graph_status`·`graph_gap`은 Joern을 Stage 1 런에 다시 넣는 단위가 함께 구현한다(S1의 런은 Joern을 부르지 않는다).

**S1-01 — 파서 줄 대응표, provenance 태그, 구조 표면 인벤토리**
- Target: `src/opencheck/core/repo_map.py`의 `parser_line_map(text: str) -> tuple[int, ...]`와 provenance 분류,
  신규 `src/opencheck/core/surface_rules.py`(규칙 어휘·`rules_version`)와 `src/opencheck/core/surface_inventory.py`의
  `build_surface_inventory(pinned: PinnedSnapshot) -> SurfaceInventoryV1`.
- Change: (a) §4.5 대응표(순수 함수, 원문 텍스트를 한 번 훑는다). (b) §4.2 provenance 규칙 1–4와 `provenance_rule` 필드, `generated` 실제 부여.
  (c) §4.4 타입(`SurfaceCandidateV1`·`SurfaceScanGapV1`·`SurfaceInventoryV1`)과 §5-5 스캔. `graph/joern_projection.py`의 데코레이터·호출·`SINK_RULES` 상수를
  `surface_rules.py`로 옮기고 Joern 투영은 import해서 쓴다(동작 불변).
- Constraints: 이 모듈에는 LLM 호출이 없다(테스트에 provider 호출 없음). `evaluation/harnesses/egv/strict_room.py`는 바꾸지 않는다. Ownership 밖 파일은
  고치지 않는다. `decode_served`의 줄 규칙·해시 불변. 대상 코드 미실행(`ast.parse`만, `parser_line_map`은 `ast`도 부르지 않는다). `opencheck.graph.cpg`
  import 금지(`surface_*`). 대상 토큰 금지. 후보에 등급·점수·우선순위 없음. `graph/cpg/discovery.py`의 `VENDOR_DIRS`·`EXCLUDED_DIRS`(그래프 순회용)는
  바꾸지 않는다. `build_floor` 삭제는 이 Task가 아니다(S1-03). 새 의존성 없음.
- Ownership: `src/opencheck/core/repo_map.py`, `src/opencheck/core/surface_rules.py`, `src/opencheck/core/surface_inventory.py`,
  `src/opencheck/graph/joern_projection.py`, `tests/core/test_repo_map.py`, `tests/core/test_surface_inventory.py`.
- Observable acceptance: `python3 -m pytest -q -p no:cacheprovider --basetemp=/var/tmp/oc-s1/01 tests/core/test_repo_map.py tests/core/test_surface_inventory.py
  tests/graph/test_joern_projection.py tests/arch` 통과. 그 안에 §9의 S1-01 사례가 있다: `parser_line_map("x = 1\rdef f():\n    return 2\n") == (1, 1, 2)`,
  `ast.parse` `lineno`를 표로 바꾼 값 = 스냅샷 줄, provenance 세 사례와 `served` 불변, 표면 픽스처의 기대 후보, gap 네 사유, 결정론 바이트 동일, 대상 토큰
  정적 검사. `tests/graph/test_joern_projection.py`는 고치지 않은 채 통과. `ruff check`가 Ownership 파일에서 통과. S1-03이 `SurfaceInventoryV1`을 import해 쓸 수 있다.

## 11. 완료 기준

- S1-01이 S1과 함께 머지되고 오프라인 스위트·ruff·`git diff --check`가 통과한다.
- 스냅샷의 모든 이름이 `entries` 또는 `skipped`에 있고, 모든 서빙 파일이 `scanned` 또는 `gaps`에 있다(테스트로 강제).
- 08 `defs`가 `parser_line_map`으로 좌표를 바꾸고(S1-08a), recon digest가 `SurfaceInventoryV1`에서 렌더되며 `build_floor`가 지워졌다(S1-03).
- 두 리빙 문서와 구조 페이지가 이 상태를 반영한다.

## 12. 결정 기록

**D-01-1 vendor·generated는 태그이지 배제가 아니다.**
근거: [결정사항 §3.4](../OpenCheck_OSS_분석_파이프라인_결정사항.md#34-repository-tool-harness) — 저장소 안 텍스트는 출처와 무관하게
read/search 가능. 실제 CVE는 라이브러리·설정 코드에도 있다: [EXP-0018](../development/experiments/units/EXP-0018-rpb-dev-e1-map-coverage.md)에서
진입점 규칙이 못 닿은 쌍 5/19가 라이브러리·ORM·설정 코드였다([PITFALLS#측정-9](../../PITFALLS.md#측정-9)).
버린 대안: 비-vendor만 인벤토리(옛 L0 계약). 벤더링된 코드의 결함을 조용히 잃는다.

**D-01-2 Joern은 선택 도구이고, 실패는 typed gap이다.**
근거: [EXP-0017](../development/experiments/units/EXP-0017-rpb-dev-graph-coverage-killtest.md) — RepoPairBench dev 흐름형 9쌍에서 Joern이
진입 source→라벨 함수를 파일 너머로 이은 것은 2쌍(KILL, [PITFALLS#측정-8](../../PITFALLS.md#측정-8)).
[EXP-0020](../development/experiments/units/EXP-0020-rpb-dev-v8-baseline-preflight-r2.md) — 그래프 생성에 묶인 옛 Stage I는 실제 저장소 내용 동일
11쌍에서 preflight 0/11(intake 트리·크기 상한·그래프 도구 비정상 종료, [PITFALLS#측정-11](../../PITFALLS.md#측정-11)).
버린 대안: "Joern 불가 → 전체 fail-closed"와 전체 CPG 순회를 발견 엔진으로 쓰기. 비용이 크고 실제 코드에서 잇는 흐름이 드물다.

**D-01-3 `build_floor`를 recon 배치로 바꾸고, 구조 표면 인벤토리는 recon digest 재료로만 둔다.**
근거: 결정사항 §2.4 — 어떤 파일·영역을 분석할지는 recon 에이전트가 정한다(정규식 floor 배치 폐기). 사전 바닥은 read allowlist가 된다
([결정사항 §3.2](../OpenCheck_OSS_분석_파이프라인_결정사항.md#32-analysis-agent)). [EXP-0021](../development/experiments/units/EXP-0021-rpb-dev-detect-given-read.md)은
병목이 읽기 순서가 아니라 "무엇을 짚느냐"임을 보였다([PITFALLS#측정-12](../../PITFALLS.md#측정-12)) — 짚는 판단은 에이전트 몫이다.
버린 대안: (파일×위협모델) 정규식 전수 열거. 과하고, 교차 파일·디스패치를 배치에 못 쓴다.

**D-01-4 표면 인벤토리는 진입점만이 아니라 입력·민감 동작·경계 후보를 함께 깐다.**
근거: [EXP-0018](../development/experiments/units/EXP-0018-rpb-dev-e1-map-coverage.md) — 진입점에서 닿는 영역이 비테스트 토큰의 중앙값 66%였고
5/19는 미도달. 진입점만 보이는 digest는 recon을 진입점 근처로 끌어 그 밖의 결함을 놓치게 한다.
버린 대안: 전체 CPG에서 진입점→sink 경로를 계산해 digest에 넣기(D-01-2와 같은 이유로 버림).

**D-01-6 AST 분모와 대조는 없앤다 — 결정사항 §2.4 최소 호스트.** 표면 인벤토리는 recon digest 재료로만 남고, 커버리지는 03 `CoverageListV1`
(recon의 `not_placed`·notes와 단위별 Analysis 상태)로 보고한다. 분모 대조는 의무·영수증·대조표 기계장치가 있어야 성립했다. 옛 소유자 확인 사항 4(AST 분모 유지)는 무의미해졌다.

**D-01-7 파서 줄은 대응표로만 스냅샷 줄이 된다.** 근거: 독립 리뷰 r2 M4·R2-I13. 디코드 규칙은 하나이고(§4.5), 파서 좌표는 그 규칙으로 변환한 뒤에만 쓴다.
버린 대안: 파서에 줄을 다시 이은 텍스트를 넘기기(끝 CR만 잃고 안쪽 단독 CR은 남아 파서가 여전히 더 많은 줄을 센다 — 단계 ③의 어긋남 그대로),
디코드 규칙을 단독 CR에서도 나누게 바꾸기(해시·인용·렌더 줄 번호가 모두 바뀜).

**D-01-5 비서빙은 구체 사유(BINARY·OVERSIZE·UNDECODABLE)로만.**
근거: [결정사항 §3.4](../OpenCheck_OSS_분석_파이프라인_결정사항.md#34-repository-tool-harness)의 access class(BINARY_METADATA_ONLY·UNREADABLE).
버린 대안: 디코드 실패를 파이프라인에서 따로 거르기(옛 `_served_text`). 사유가 인벤토리에 남지 않는다.
