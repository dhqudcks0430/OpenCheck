# Experiment Registry 상세 설계 — 실험 유닛 + 생성 인덱스

- 상태: `IMPLEMENTED_PENDING_REVIEW` (Phase 1: units, builder, schema, AGENTS.md amendment, 대표 백필)
- 위험도: high (거버넌스·convention 변경)
- Work item: [experiment-registry](../../development/work-items/experiment-registry.md)
- 확장 대상 규칙: 프로젝트 `AGENTS.md`의 `## E2E experiment comparison record`
  (`### Amendment — 2026-11-12: experiment registry (unit + generated index)`). 기존 규칙을 대체하지 않는다.

## 1. 목적

실험을 1실험=1유닛(`units/EXP-<id>-<slug>.md`)으로 관리하고, 유닛에서 결정론적으로 생성되는 조회 스파인
`registry.json`과 README 표 블록을 만든다. 에이전트와 사람은 새 E2E/성능 실험을 계획하기 전에 registry를 조회해
같은 target·changed variable 선례의 verdict를 확인하고, 선례가 있으면 새 유닛을 forking하지 않고 계보에 잇는다.
관리 대상은 코드가 아니라 실험 결과·교훈 지식이다. 실험을 실행하는 코드(`evaluation/`, `results/` 하네스)는 바꾸지 않는다.

## 2. 포함 범위

- 유닛 frontmatter 계약과 본문 세 절(`## 가설`, `## 결과`, `## 결론`), 유닛 60줄 상한.
- `scripts/build_experiment_registry.py`: `build`(기본), `--check`/`check`, `validate`, `query --target --var [--json]`.
- `schemas/experiment-registry.schema.json`: registry 루트 스키마와 `$defs/unit_frontmatter`; build·validate·query가
  로드할 때마다 강제한다.
- README의 marker 구획 생성 블록, `units/_TEMPLATE.md`, 대표 실험 5개 TERMINAL 백필.
- AGENTS.md 실험 기록 절 끝의 amendment 하위절.

## 3. 제외 범위

- 설계 지시서 §10 Control Room 연결(observability `experiments` endpoint, RunCatalog, 그래프 강조, 대시보드): 별도 WI.
- 기존 README 표 전체의 유닛 백필과 기존 표의 삭제·재작성. `results/` raw의 삭제·이동.
- `PITFALLS.md` 생성과 교훈 추출: 파일이 아직 없으므로 백필 유닛의 `lessons`는 빈 목록이다.
  - 의존성: 설계 지시서 §5-6의 `lessons`↔PITFALLS 앵커 연결·조회는 Phase 0 브랜치(`sevengill`, 루트 `PITFALLS.md`)
    머지 후 활성화한다. 그 전에는 이 브랜치에 앵커가 없으므로 `lessons`에 앵커를 넣지 않으며 validate도 앵커를 검사하지 않는다.
- 기존 하네스(`scripts/heldout_v1/run_heldout.py`의 README arm 검사, revision gate의 README 허용 경로)의 유닛 전환.
- Notion 실험 기록 계약(`notion-recording-contract.md`)의 변경. 외부 의존성 추가(PyYAML, jsonschema 런타임 의존 없음).

## 4. 현재 → 목표

| 항목 | 현재 | 목표 |
| --- | --- | --- |
| 원천 | README 평면 표의 행(열 구성이 절마다 다름) | `units/EXP-*.md` frontmatter + 본문 |
| 조회 | 170 KB 표를 사람이 읽음 | `registry.json` 로드, `query --target --var` |
| 가설·결론 | 표 셀 안의 narrative | 유닛 본문 세 절 |
| 드리프트 | 검사 없음 | `--check`가 registry.json·README 블록 불일치 시 exit 1 |
| 일반화 경계 | 셀 문구("exploratory") | `generalization` enum 필수 (`exploratory`/`held-out`) |
| 계보 | Baseline 셀 문구 | `baseline`·`supersedes` id 참조, `superseded_by`는 생성 시 유도 |

## 5. 입력·출력 계약

### 5.1 유닛 (`docs/development/experiments/units/EXP-<4자리>-<slug>.md`)

파일명 `^EXP-[0-9]{4}-[a-z0-9]+(-[a-z0-9]+)*\.md$`, `id`와 파일명 id 일치. `_`·`.`로 시작하는 파일은 무시
(`_TEMPLATE.md`), 그 외 이름은 오류. frontmatter는 `---` 사이의 한 줄 한 필드이며 값은 scalar, `null`,
`[a, b]`, `{k: v}`만 허용한다(쉼표를 포함한 항목 불가). 공백 뒤 `# ...`는 주석, 중복 필드는 오류.

필수 필드(추가 필드 금지): `id`, `title`, `status`(`PLANNED`|`RUNNING`|`TERMINAL`), `date`(실제 달력 날짜),
`target`(slug 또는 slug 목록), `run_ids`(1개 이상, 전 유닛에서 유일), `impl_revision`(`^[0-9a-f]{7,40}$`),
`baseline`(유닛 id 또는 null), `changed_vars`(snake_case 식별자 1개 이상), `unchanged`, `model_roles`
(`{role: model@effort}`), `raw_path`(`results/` 아래 정규화 경로), `spec`(저장소 파일 또는 null),
`generalization`(`exploratory`|`held-out`), `verdict`(`PASS`|`FAIL`|`INCONCLUSIVE`|`NOT_MEASURED`|`PLANNED`),
`supersedes`(유닛 id 또는 null), `lessons`(문자열 목록).

설계 지시서 §3과의 의도적 차이:
- `superseded_by`는 frontmatter에 쓰지 않는다(쓰면 unknown field 오류). 다른 유닛의 `supersedes`에서 생성 시 유도한다.
  그래야 후속 실험이 생겨도 TERMINAL 유닛을 고칠 필요가 없어 터미널 불변이 유지된다.
- `baseline`/`supersedes`의 "없음"은 `null`로만 쓴다.
- `target`은 다중 타깃 실행을 위해 목록도 허용한다. 실제 effort를 고정하지 않은 실행은 `@unpinned`로 쓴다.

### 5.2 상태·판정 규칙 (validate)

- `PLANNED`/`RUNNING` → `verdict: PLANNED`. `TERMINAL` → `PASS`/`FAIL`/`INCONCLUSIVE`/`NOT_MEASURED`.
- verdict는 등록된 가설의 판정이다: PASS 지지, FAIL 비지지, INCONCLUSIVE 혼재·불충분, NOT_MEASURED 지표 미생성.
  기존 표의 판정(`IMPROVED`, `MIXED`, `NOT_IMPROVED`, `PARTIAL`)을 옮길 때는 본문 `## 결과`에 원 판정을 함께 적는다.
- `RUNNING`/`TERMINAL`이면 `raw_path`가 존재해야 한다. `PLANNED`는 아직 없는 경로를 허용한다.
- `baseline`/`supersedes`는 자기 자신이 아닌 기존 유닛이어야 한다. 한 유닛은 최대 한 유닛에 의해서만 supersede되며
  (계보는 가지치지 않는다), supersedes 사슬은 순환하지 않는다.
- dedup: 같은 target 집합 + 같은 `changed_vars` 집합의 두 유닛은 `baseline`/`supersedes` 간선으로 연결된 경우에만
  허용한다. 아니면 "instead of forking" 오류.

### 5.3 생성물

- `registry.json`: `{"_generated": <수기편집 금지 문구>, "schema": "experiment-registry-v1", "units": [...]}`.
  JSON은 주석이 없으므로 §4의 배열 대신 객체로 감싸 생성물 표시를 첫 키에 둔다. 각 entry는 `id`, `title`, `status`,
  `date`, `target`, `run_ids`, `impl_revision`, `verdict`, `generalization`, `changed_vars`, `baseline`, `supersedes`,
  `superseded_by`, `raw_path`, `lessons`, `unit`(유닛 경로)이며 id 순이다. 쓰기 전에 루트 스키마로 검증한다.
- README: `<!-- BEGIN GENERATED BLOCK: experiment-registry ... -->`와 `<!-- END GENERATED BLOCK: experiment-registry -->`
  사이만 생성한다(없으면 H1 다음에 삽입, marker가 1쌍이 아니면 오류). 블록 밖의 기존 표는 바이트 그대로 보존되는
  동결 기록이다. 기존 표가 다른 하네스·테스트의 입력이기 때문에 전체 교체 대신 블록 방식을 택했다.

### 5.4 CLI

`python3 scripts/build_experiment_registry.py [--root R] [--check] [build|check|validate|query ...]`.
exit 0 성공, 1 드리프트 또는 validate 문제, 2 유닛·스키마·registry가 계약을 깨 생성할 수 없음.
`query`는 `registry.json`을 스키마로 검증한 뒤 target 포함·changed variable 정확 일치(AND)로 거른다.

## 6. 데이터 흐름

`units/*.md` → parse(frontmatter subset) → 스키마(`$defs/unit_frontmatter`) + 교차 규칙 → registry 문서 → 루트 스키마 검증
→ `registry.json` + README 블록. `--check`는 같은 결과를 메모리에서 만들어 바이트 비교만 한다. `query`는
`registry.json` → 루트 스키마 → 필터.

## 7. 보안·무결성 불변식

- 생성물은 유닛에서만 나온다. 시계·환경·네트워크에 의존하지 않는다(결정론).
- 스키마 검증기는 구현한 키워드만 받고 모르는 키워드가 있으면 exit 2로 거부한다(조용한 무시 금지).
- `raw_path`·`spec`은 정규화된 저장소 상대 경로만 허용하며 `..`·절대경로를 거부한다. raw 내용은 읽거나 복사하지 않는다.
- NOT_MEASURED/INCONCLUSIVE를 0으로 쓰지 않는다: verdict enum은 숫자를 받지 않고, 본문 규칙은 템플릿과 리뷰로 지킨다.
- TERMINAL 유닛 불변은 기계적으로 강제하지 않는다(git 이력 비교 필요). 후속 연결이 TERMINAL 유닛 수정을 요구하지
  않도록 `superseded_by`를 유도 필드로 만든 것이 이 계약의 구조적 보장이다.

## 8. 오류 동작

validate는 모든 문제를 `path: message`로 모아 출력하고 exit 1. build/check는 유닛이 유효하지 않으면 아무것도 쓰지 않고
exit 2. 파싱 오류(닫히지 않은 frontmatter, `key: value`가 아닌 줄, 빈 값)는 해당 유닛 문제로 보고된다.
문자열이 아닌 `id`·`baseline`·`supersedes`·`status`·`verdict`·`run_ids` 항목(목록·맵)은 스키마 문제로만 보고되고
dict 키·집합 원소로 쓰이지 않는다. `id`가 문자열이 아닌 유닛은 계보·dedup·인덱스에서 제외된다. 어떤 입력에서도 validate는
예외로 종료하지 않는다(exit 1 + 전체 문제 보고), build는 exit 2.

## 9. 테스트 시나리오 (`tests/scripts/test_build_experiment_registry.py`)

저장소 `--check`·`validate` 통과; 백필 EXP-0001~0005가 id로 존재하고 TERMINAL·60줄 이하·exploratory와 held-out 모두
포함(전체 유닛 수 상한 없음: 저장소 사본에 6번째 정상 유닛을 추가해도 build/`--check`/validate 통과); 비문자열
id·baseline·supersedes·status 유닛은 예외 없이 validate exit 1·build exit 2; 임시 트리에서
블록 삽입과 기존 표 바이트 보존, 재빌드 멱등; registry.json·README 블록 수기편집과 미재빌드 유닛 변경을 `--check`가 탐지;
불량 유닛 18종(enum, 숫자 verdict, 필수 누락, `superseded_by` 기입, 상태·판정 불일치, raw 부재·범위 밖·이탈, 달력 날짜,
revision 형식, 파일명 불일치, 본문 절, 60줄, 미존재 baseline, effort 없는 model role, 파싱 불가 줄) 거부와 build 미기록;
dedup·계보 분기·순환·run id 중복; PLANNED raw 미존재 허용; query 필터와 로드 시 스키마 위반 거부; 미구현 스키마 키워드
거부; jsonschema가 설치된 환경에서 Draft 2020-12 참조 검증기와의 일치; AGENTS.md amendment 위치.

## 10. 완료 기준

- `python3 scripts/build_experiment_registry.py --check` exit 0, `validate` exit 0, 위 테스트 green.
- 대표 백필 5개(EXP-0001~0005) TERMINAL, registry.json·README 블록은 build 산출물.
- AGENTS.md 변경은 실험 기록 절 끝의 amendment 추가로 한정. 두 living document 반영은 work item의 제안 텍스트로
  코디네이터가 수행. 독립 Codex 리뷰의 unresolved Critical/High 0.

## Amendment — 2026-11-14: Phase 3 connection boundary

§3의 "§10 Control Room 연결: 별도 WI"는 Control Room Phase 3 Connection
단위다. 그 단위는 `registry.json`을 읽기 전용으로 소비만 하며, 이 명세의 스키마·생성 규칙·터미널 불변·held-out 구분은 바뀌지 않는다.

## Amendment — 2026-11-17: unpublished raw archives

`results/` is no longer published in git (owner decision, repository cleanup). A TERMINAL or SUPERSEDED unit's
`raw_path` now satisfies the existence rule if the path exists on disk **or** is listed in `results/INDEX.json` as
`{"unpublished_raw_paths": [{"path": "results/<...>", ...}]}`. Each listed `path` must be a normalized `results/` path
without a trailing slash; a malformed index is a validation problem. A raw path that is neither on disk nor indexed is
still rejected (`does not exist`). PLANNED units are unchanged (their raw path may be absent). Tests:
`test_terminal_unit_raw_path_may_be_an_indexed_unpublished_archive`, `test_unpublished_index_rejects_non_results_paths`.
