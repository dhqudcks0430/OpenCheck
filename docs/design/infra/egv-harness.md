# Evidence-Graded Verification (EGV) — 상세 설계

상태: `SPECIFIED` r4 (2026-11-15; Codex r1·r2·r3 반영 — r3의 held-out 진입점 지적은 T8에서 구현 후 재리뷰). 위험 등급: **high**(새 독립 개발 단위, held-out 측정 계약 포함). 위치: 평가 하니스
`evaluation/harnesses/egv/` — 제품(`src/`) 계약은 바꾸지 않는다. 계획:
[plans/platform/evidence-graded-verification](egv-harness.md). work item:
[evidence-graded-verification](../../development/work-items/evidence-graded-verification.md).

## 1. 목적

검증 계층의 역할 분담을 측정 가능한 형태로 재구성한다: **LLM 발굴(recall) → 결정론 그래프 witness(증거) → 결정론 클래스 검사기
(판정 가능한 클래스) → LLM 검증자(잔여, 자기일관성)**, 그리고 각 판정에 **증거 등급**을 붙인다. 핵심 질문은 하나다: 그래프와
결정론 검사기가 **무그래프 LLM 검증(Arm B)보다 precision을 올리는가**(recall 손실 없이). 근거: VulnPy에서 has_path-only witness의
precision 0.579는 POS 기저율 0.593과 같았고(PITFALLS#측정-3), Arm B는 recall 0.914·precision 0.711, FP 13 중 12가 ReDoS
1클러스터였다(EXP-0012).

## 2. 범위

포함:
- 공유 발굴(소스 읽기, 레포 전체, 파일 묶음 단위 ≤ 40 KB) → 타입이 있는 주장 `egv-claim-v1`.
- 역할 인지 witness: 주장된 sink 호출의 **주장된 인자**로의 `reachableByFlows`(파일·라인으로 호출을 특정).
- 결정론 검사기 3종: ReDoS(패턴 해석 + 실제 API 모드 실행 측정), 약한 원시 함수(정책), 효과 후속(결과가 실행 sink로 가야 위험한 호출).
- LLM 검증자 k=3 다수결, witness 경로·코드 슬라이스를 입력으로.
- 증거 등급, 두 export(정식 답지 채점기 행, Semgrep 형식 JSON), BenchmarkPython 개발 채점기.
- 비교 arm(전부 같은 공유 발굴): `armB`(파일 소스 읽기, k=1 — EXP-0012 계열), `nograph_k3`(k=3, egv와 같은 슬라이스, 그래프 정보
  없음 — k·컨텍스트 교란 통제), `egv`(k=3, 같은 슬라이스 + witness·검사기 관찰, ReDoS CONFIRMED 판정 규칙). 파생 ablation
  `egv_nochecks`(같은 egv 투표, 판정 규칙 무시)는 추가 호출 없이 계산한다.
- held-out 사전등록 프로토콜(§11).

제외: 제품 파이프라인 연결, Stage II 동적 확정, LLM Wiki 자기진화 연결(역할 사양 카탈로그는 하니스 로컬 데이터로만),
taint 외 클래스(IDOR·인증 누락·CSRF·하드코딩 비밀)의 전용 검증, DVGA(`heldout_reserved`, `heldout-registration-v2` 전용).

## 3. 현재 → 목표 간극

| 항목 | 현재 | 목표 |
| --- | --- | --- |
| witness | by-name `cpg.call.name(X).argument.reachableByFlows(param)` — 어떤 인자든, 어디의 동명 호출이든 | 주장된 파일·라인의 호출, 주장된 인자 index로의 흐름(`ROLE_FLOW`) vs 다른 인자(`OTHER_ARG_FLOW`) 구분 |
| ReDoS | luna 판정, 재실행 일치 8/16 | 패턴을 결정론으로 해석하고 실제 API 모드로 공격 문자열 실행 시간 측정 |
| 판정 | k=1, 무응답을 기각으로 혼동 | k=3 다수결, 무응답=`MISSING` |
| 증거 | 판정만 | 판정마다 `evidence_grade` + 근거(경로·검사 결과·표) |
| 발굴 범위 | 64 사전 후보(답지 seed와 ~1:1) | 레포 전체에서 발굴, 후보 미제공 |

## 4. 입출력 계약

### 4.1 `egv-claim-v1` (발굴 출력, 한 주장)

`{claim_id, file, line, function, cwe, vuln_class, source: {kind: PARAM|EXPR, text, function, file}, sink: {code, callee,
arg_index|null, arg_role, arg_name|null}, rationale}`. `file`·`line`은 sink 호출 위치(레포 루트 상대, 1-base), `source.function`·
`source.file`은 신뢰할 수 없는 입력이 들어오는 진입 함수와 그 파일(`function` = `source.function`, 정식 채점기 행이 사용). `callee`는 마지막 이름(`execute`,
`urlopen`). `arg_index`는 0-base 위치 인자 index, `arg_name`은 키워드 인자 이름(둘 다 없으면 불명). `arg_role`은 자유 텍스트 짧은 역할(`destination`,
`command`, `query`, `path`, `code`, `pattern`, `data`). 검증 실패(필드 누락·파일 없음·라인 범위 밖)는 버리고 사유별 개수를 기록한다.

### 4.2 `egv-witness-v1`

`status`: `ROLE_FLOW`(주장 인자로 흐름) | `OTHER_ARG_FLOW`(같은 호출의 다른 인자로만) | `UNSPECIFIED_ARG_FLOW`(주장에 인자 위치가 없고
어떤 인자로든 흐름) | `NO_FLOW` | `SINK_UNRESOLVED`(파일·라인±2에 callee 호출 없음) | `SINK_AMBIGUOUS`(최소 거리 후보가 2개 이상) |
`SOURCE_UNRESOLVED` | `QUERY_FAILED`(타임아웃·Joern 오류 — `NO_FLOW`와 구분). 인자 매핑: 위치 인자 i(0-base) = Joern
`argumentIndex` i+1(0은 수신자), 키워드 인자는 `arg_name` = Joern `argumentName`. 추가: `n_paths`, 최단 경로
1개(`[{file,line,method,code}]`), `sink_call {code, line, callee_external, arg_codes}`. 경로 정렬은 (길이, 렌더 문자열)로 결정론.
source: `PARAM`은 주장 함수의 같은 이름 파라미터, `EXPR`은 그 함수 안에서 code가 `text`와 같은 call/identifier.

### 4.3 `egv-check-v1`

`{checker: redos|weak_primitive|effect_followup, outcome: CONFIRMED|UNRESOLVED, evidence}` (REFUTED는 계약상 없음).
검사기는 **관찰**을 만든다. 판정 권한은 ReDoS의 `CONFIRMED` 하나뿐이고, 나머지 결과는 모두 `UNRESOLVED` + 근거(관찰)로 검증자에게
전달된다(§4.4).
- **redos**(CWE-1333/400/730 + callee가 `re` 매칭 API): 패턴 인자가 문자열 리터럴이거나, Joern이 찾은 대입(`re.compile(X)`
  수신자, 함수·모듈 수준 상수)을 거쳐 리터럴로 해석되면 분석한다. 반복 원자에서 공격 계열(접두 리터럴 + 반복부 × n + 실패 접미사
  `!`·`\x00`·`\n`)을 만들고, **주장된 API 모드**로 n = 8·16·…·4096을 각 3회 측정해 최솟값을 쓴다.
  - 식별: 호출이 표준 `re`여야 한다 — 수신자가 `re` 모듈(`module` 형식)이거나 `re.compile(...)`로만 바인딩된 이름(`compiled` 형식).
    그 외(사용자 정의 `search` 등)는 `UNRESOLVED`. 매칭 대상 인자 index: `module` 형식은 1(`sub`·`subn`은 2), `compiled` 형식은 0
    (`sub`·`subn`은 1).
  - `CONFIRMED`: witness가 `ROLE_FLOW`이고 주장 인자 index가 위 매칭 대상 index와 같으며(공격자 입력이 매칭 문자열에 도달), 어떤 계열에서 n을 2배로 늘릴 때 시간 비 ≥ 3이며
    그 측정이 ≥ 0.5 s이거나 n ≤ 128에서 프로세스가 타임아웃.
  - 그 외 전부 `UNRESOLVED`. **REFUTED는 내지 않는다**: 생성한 계열이 선형이고 공격 위치에서 수락되더라도 모든 입력에 대한 안전 증명이
    아니다. 이 관찰(패턴, API, 계열별 시간, 수락 여부)은 근거로 검증자에게 간다.
- **weak_primitive**(CWE-327/328/916/330/338): 호출 코드가 표준 모듈 수신자(`hashlib.`·`random.`, 또는 같은 파일 import 별칭)이고
  callee가 약한 원시 함수 표에 있는지, `usedforsecurity=False`가 있는지를 관찰로 낸다(`UNRESOLVED` + 관찰). 보안 용도 여부는 검증자가 판단한다.
- **effect_followup**(CWE-94/95, callee ∈ {compile}): compile 결과가 exec·eval 인자로 흐르는지 관찰로 낸다(`UNRESOLVED` + 관찰).
  두 정적 흐름은 공격자 코드 실행의 증명이 아니므로 판정하지 않는다.

표(약한 원시 함수·매칭 API·후속 실행 sink)는 언어 런타임 사실이며 대상 레포 토큰을 담지 않는다.

### 4.4 LLM 검증자

모델 `gpt-5.6-luna`, effort `medium`, `codex exec --sandbox read-only --skip-git-repo-check -C <빈 임시 디렉터리>`,
`OPENAI_API_KEY` 제거. k=3 독립 호출. 두 k=3 arm은 **같은 코드 슬라이스**(sink·entry 함수 + 그 파일들의 import·모듈 상수, 40 KB 상한)를 쓴다.
`egv`는 여기에 witness 상태·경로 렌더와 검사기 관찰(§4.3, 판정 아님)을 더한다. `nograph_k3`는 슬라이스만. 따라서 두 arm의 차이는
그래프·검사기 정보뿐이다. 출력 `{"verdict": CONFIRMED|REFUTED|UNCERTAIN, "reason"}`.
다수결: 유효 표 ≥2개가 같은 verdict면 그 verdict, 유효 표 <2면 `MISSING`, 그 외 `UNCERTAIN`.
Arm B 검증자: 같은 모델·effort, k=1, 입력은 주장 + 그 파일 전체 소스(60 KB 상한) — EXP-0012 프롬프트 계열.

### 4.5 `egv-result-v1` (주장별 최종)

`{claim, witness, checks[], votes[], verdict, evidence_grade, decided_by}`.
`evidence_grade`: `CHECKED`(결정론 검사기가 판정) | `WITNESSED`(LLM 다수결 + `ROLE_FLOW`) | `LLM_ONLY`(그 외).

### 4.6 export

- 정식 답지 채점기 행: `{method: function, loc: "file:line", verdict}`.
- Semgrep 형식 JSON(RealVuln 채점기 입력): `verdict == CONFIRMED`인 주장만, `{results: [{check_id: "egv/<cwe>", path, start:{line},
  extra:{message, severity:"high", metadata:{cwe:[cwe]}}}]}`.

## 5. 판정 규칙 (사전등록 고정)

1. 권한 있는 검사기(`redos`만)가 `CONFIRMED`면 → `CONFIRMED`, `CHECKED`. 다른 검사기의 결과는 어떤 값이어도 판정에 쓰지 않는다.
2. 아니면 LLM 검증자 다수결 → witness가 `ROLE_FLOW`면 `WITNESSED`, 아니면 `LLM_ONLY`.
3. 그래프는 LLM verdict를 **뒤집지 않는다**(has_path에 판별력이 없다는 실측 때문). 기여 분해: k·컨텍스트 = `nograph_k3` − `armB`,
   그래프·검사기 정보 = `egv_nochecks` − `nograph_k3`(같은 슬라이스·k), 검사기 판정 규칙 = `egv` − `egv_nochecks`. 한계: witness와 검사기
   관찰은 같은 프롬프트에 들어가므로 둘을 따로 분리하지 않는다. 등급별 precision도 보고한다.

## 6. 데이터 흐름

```
target checkout ──▶ CPG (JoernExecutor.parse, unshare --net, 메모리 상한)
      │
      └▶ 공유 발굴(luna, 파일 묶음) ─▶ claims ─┬─▶ armB 검증(k=1, 파일 소스) ─▶ armB results
                                              ├─▶ nograph_k3 검증(k=3, 슬라이스) ─▶ nograph_k3 results
                                              └─▶ witness(JoernExecutor.query, 1 세션) ─┬▶ checks ─┐
                                                                                       └▶ egv 검증 k=3 ─┴▶ egv / egv_nochecks
results ─▶ 정식 채점기(VulnPy) | BenchmarkPython 채점기(dev) | RealVuln 채점기(held-out, 실행 후)
```

raw는 `results/<target>/<run-id>/`(스테이징 안 함): claims, witness, checks, 투표 원문(프롬프트+응답), 결과, export, 토큰 수.

## 7. 보안 불변식

1. 대상 코드는 실행·import하지 않는다. `joern-parse`/쿼리는 `JoernExecutor`(네트워크 격리 필수, 없으면 거부)로만.
2. ReDoS 검사기는 추출한 **패턴 문자열만** 하니스 자체 probe(`python3 -I -S`)에서 표준 `re`로 실행한다: CPU·메모리 rlimit,
   벽시계 타임아웃 시 프로세스 그룹 종료, 빈 환경 변수, 빈 임시 cwd, **네트워크 격리 필수**(`unshare --user --net` 불가 → `UNRESOLVED`).
   `re`는 I/O 경로가 없으므로 파일시스템 샌드박스는 두지 않는다(실행 코드는 probe 자신뿐, 패턴은 데이터).
3. LLM은 `--sandbox read-only`(네트워크 없음), 빈 작업 디렉터리, API 키 제거, stdin 닫음. 대상 소스는 프롬프트로만 전달한다.
   read-only 샌드박스도 같은 사용자의 파일은 읽을 수 있으므로 모든 LLM 호출은 **bubblewrap 클린룸**에서 실행한다: `/`는 읽기 전용,
   `/tmp`·`/var/tmp`·이 레포의 `results/`는 빈 tmpfs로 가린다(홈만 쓰기 가능 — codex 상태용). held-out 라벨·제3자 스캔 결과·대상 체크아웃은
   가려지는 `/var/tmp` 아래에만 둔다. 실행 전 감사(대상 이름은 사전등록 문서에 나오므로 이름 검색은 하지 않는다): 가려지지 않는 위치(홈·레포 작업 트리)에서 (a) 등록된
   라벨 파일 SHA-256과 같은 파일, (b) 그 대상의 제3자 `scan-results` 디렉터리, (c) 대상 체크아웃(tree id 일치)을 찾아 0건임을 기록하고,
   클린룸 안에서 가린 경로가 비어 보이는지 확인한다. 허용: 사전등록 메타데이터(분할 파일·HM 매니페스트·명세·checkpoint-log의 해시·이름). held-out에서 bwrap이 없거나 감사가 실패하면 실행하지 않는다(fail-closed).
4. held-out 코퍼스는 커밋된 HM 매니페스트가 있을 때 `launch_heldout_access`로만 받는다. held-out 라벨은 실행 종료 후 채점기만 읽는다.
   RealVuln `scan-results/`의 held-out 타깃 파일은 실행 전 열지 않는다.
5. 하니스 코드·프롬프트·표에 대상 이름·경로 토큰(`vulnpy`, `pygoat`, `dvna`, `djangoat`, `dvpwa`, `dvga`, `benchmark`, `do_`)을 넣지
   않는다(정적 테스트).

## 8. 오류 동작

- Joern 불가/격리 불가 → 실행 중단(fail-closed). 무그래프로 조용히 대체하지 않는다.
- 쿼리 타임아웃 → 해당 주장 `QUERY_FAILED`, 판정은 규칙 2로(`LLM_ONLY`).
- LLM 호출 실패·JSON 없음 → 그 표는 무효. 다수결 규칙대로 `MISSING`/`UNCERTAIN`. 재시도는 호출당 1회.
- 발굴 파일 묶음 실패 → 그 묶음 재시도 1회 후 실패 기록(`discovery_failed_batches`), 결과에 보고. 버린 주장은 사유별 개수를,
  잘린 파일(120 KB 초과)은 목록을 보고한다. 이들은 recall 분모에서 빼지 않는다(답지 기준 recall은 발굴 포함).

## 9. 테스트 시나리오

단위(네트워크·LLM 없음): claim 검증·버림 사유(경로 탈출·심볼릭 링크·라인 범위); witness 스크립트 생성(이스케이프·결정론 정렬)과 출력
파싱(누락 줄 → QUERY_FAILED); 판정 규칙 표 전 경우; 다수결(2/3·1/1/1·무효 2·k=1); ReDoS — `(a+)+$`·fullmatch `((a)+)+` CONFIRMED,
`search`/`match`/`split` + `((a)+)+` UNRESOLVED(수락 관찰만), witness가 `ROLE_FLOW`가 아니면 초선형이어도 UNRESOLVED, 해석 불가 식별자
UNRESOLVED, 격리 불가 UNRESOLVED, 측정 classify 규칙(타임아웃·잡음); weak_primitive 관찰(별칭 import·`usedforsecurity=False`·
`hashlib.new` 인자·비표준 수신자); effect_followup 관찰; 판정 규칙(검사기는 CONFIRMED만 결정); ablation 파생(`egv_nochecks`);
Semgrep export 형식; BenchmarkPython 채점기(파일 단위 TP/FP/TN/FN); 대상 토큰 정적 검사.
통합(opt-in, 실제 Joern): 작은 픽스처 레포 — SSRF 목적지 인자 흐름 `ROLE_FLOW` vs 경로 인자만 `OTHER_ARG_FLOW` vs 상수 host `NO_FLOW`,
compile 결과 미실행/실행 관찰(`UNRESOLVED`), ReDoS fullmatch `CONFIRMED`·compiled search `UNRESOLVED`, request EXPR source. 클린룸(opt-in):
bwrap 안에서 가린 경로가 비어 보임.

## 10. 완료 기준 (개발 게이트)

개발 데이터에서만 튜닝: VulnPy trigger 범위(정식 채점기, 발굴 포함 recall = `recall_all_pos`)와 BenchmarkPython 층화 표본(범주당
10, 시드 `egv-dev-20261115`, 140 케이스, 파일 단위 TP/FP/TN/FN). 튜닝 반복은 최대 3회(각 회 변경·결과를 해당 실험 유닛에 기록),
이후 동결. 일반 규칙만(PITFALLS#일반화-2). 데이터셋마다 따로 판정한다(합산하지 않음):
- **통과**: 두 dev 세트 각각에서 `egv` precision − `armB` precision ≥ +0.10, recall 차 ≥ −0.05, 결정론 검사기 재실행 일치 100%.
- **중단(kill)**: 어느 한 세트라도 precision 이득 < +0.10 또는 recall 손실 > 0.05 → held-out에 egv를 올리지 않고 결과를 보고한다
  (그래프는 증거 렌더러로). 보고에는 기여 분해(§5-3), 등급별 precision, 클러스터별 개수, paired bootstrap 95% CI(주장 단위,
  2000회, 시드 고정, **재표본 단위 = 채점기의 독립 단위**: VulnPy는 seed, BenchmarkPython은 테스트 파일, RealVuln은 파일 —
  같은 단위의 주장은 함께 뽑는다)를 넣는다. 잔여: 3회 튜닝 상한도 dev 과적합을 없애지는 않는다(그래서 판정은 held-out에서만).
단위·통합 테스트, ruff, `git diff --check` 통과.

## 11. held-out 프로토콜 (사전등록)

- 대상: `djangoat-082c88b`, `dvpwa-a1d8f89`(`heldout_frozen`). 라벨: RealVuln v3.0.0 `ground-truth.json`(SHA-256은 checkpoint-log
  2026-11-15). 채점기: RealVuln `score.py`(커밋 `3193b016`)와 파일 digest. 대상마다 HM 매니페스트 1개(`HM-0001`, `HM-0002`).
- arm: `armB`, `nograph_k3`, `egv`(+ 파생 `egv_nochecks`) — 같은 `impl_revision`(개발 게이트 통과 커밋), `model_roles` 고정.
  실행 규칙: 대상마다 회차 3회, 회차마다 공유 발굴 1회 + 모든 arm 검증. 실패 회차는 1회 재실행, 그래도 실패면 그 회차는 결측으로
  기록(선별 금지). 결측 회차가 있으면 그 대상 판정은 `UNDECIDED`.
- 지표(RealVuln 채점기, `CONFIRMED`만 보고): precision = TP/(TP+FP)(미매칭 finding도 FP), recall = TP/(TP+FN)(발굴 포함),
  F1. 회차 평균. 매칭·중복 처리는 고정 커밋 RealVuln 채점기 규칙 그대로(파일 동일 + CWE ∈ `acceptable_cwes` + ±10라인, GT 항목당 1회,
  미매칭 finding = FP). finding이 0이면 precision 미정의 → 그 대상 `UNDECIDED`.
- 판정표(대상별 Δ = egv − armB, 회차 평균):
  | 조건 | 대상 판정 |
  | --- | --- |
  | Δprecision ≥ +0.05 그리고 Δrecall ≥ −0.05 | `BETTER` |
  | Δprecision ≤ 0 그리고 Δrecall ≤ 0, 또는 Δrecall < −0.10 | `WORSE` |
  | 그 외 / 지표 결측 | `UNDECIDED` |
  최종: 두 대상 `BETTER` → `IMPROVED`; 두 대상 `WORSE` → `NOT_IMPROVED`(그래프를 확정 경로에서 제거하는 결정을 owner에게 올림);
  그 외 `INCONCLUSIVE`. 기여 분해·등급별 precision·paired bootstrap CI는 보조 보고(판정에 쓰지 않음).
- 순서와 결속(`heldout-eval-manifest-v1` §5.10): 개발 게이트 통과 → arm 커밋(`impl_revision`) → 실험 유닛 PLANNED + HM 매니페스트
  커밋 → **사용자 확인** → 클린룸 감사 기록 → 대상·회차마다 `launch_heldout_access`를 이벤트별로 호출(코퍼스 수령 전 `CORPUS_ACCESSED`,
  실행 시작 전 `RUN_STARTED` — 각각 접근 직전에 커밋됨) → 실행(run의 sealed manifest에 `heldout_manifest_ref`·`launch_commit`·`impl_revision`·대상 identity·실험 유닛)
  → 모든 회차의 RUN_STARTED가 커밋된 뒤 LABELS_ACCESSED(채점) → `assess_measurement`로 회차마다 사전등록 판정(exploratory면 주
  verdict에서 제외하고 `INCONCLUSIVE`) → RESULTS_DISCLOSED.

## Amendment — 2026-11-15: discovery supplement (D0 / D0p / D1 / D2)

**목적.** 공유 발굴의 재현율 상한을 분리 측정한다. 검증은 `armB`(k=1, 프롬프트 불변)로 고정하고 발굴 방식만 바꾼다.
D0p는 "발굴이 파일 묶음 크기 때문에 놓치는가"를 가르는 통제군이고, D1/D2는 그래프 기반 범위 축소가 그 위에 이득을 더하는지 본다.
범위: 개발 데이터(BenchmarkPython)만. held-out 대상은 접근하지 않는다.

**발굴 모드** (검증 `armB`, k=1, 검증 프롬프트 불변).

| 모드 | 이름 | 계약 |
| --- | --- | --- |
| D0 | `batch` | 현행 발굴 그대로(`MAX_BATCH_BYTES=40_000`, 현행 묶음 규칙). |
| D0p | `small` | D0와 **같은 프롬프트**, 호출당 파일 **최대 3개 그리고 최대 12_000 바이트**. 단, 한 파일이 12_000 바이트를 넘으면 그 파일은 **단독으로 자기 호출 하나**로 보낸다(버리지 않음 → 재현율 분모 불변). 그런 호출 수를 발굴 통계 `oversized_single_file_batches`로 기록한다. |
| D1 | `graph_scope` | 아래 "범위 함수"만 LLM에 제시. 발굴 프롬프트 문구·claim 스키마는 D0와 동일, 호출당 함수 최대 3개. |
| D2 | `union` | D0 ∪ D1 claim. 중복 제거 키 = `(file, line, cwe, source.function, sink.callee)`(`discover.py`와 동일). |

**D2 구성(실험).** 실험의 D2는 **측정된** D0와 D1의 `claims.json` 두 파일로 `run.py --union-from <D0 claims.json>,<D1 claims.json>`
을 실행해 만든다: 발굴 호출 0회, claim id는 저장된 그대로(`union_claims(D0, D1)`, 첫 파일 우선), 두 입력 파일의 SHA-256을
`summary.json`의 `discovery.union_from`에 기록한 뒤 평소처럼 검증한다. `--discovery-mode union`은 두 발굴을 새로 다시 실행하므로
측정된 claim 집합의 합집합이 아니다 — 남겨 두지만 실험의 D2에는 쓰지 않는다.

**범위 함수(D1).** 기존 `JoernExecutor`(네트워크 격리, 세션 1개)로 포함 파일의 메서드 중 다음을 모두 만족하는 것을 열거한다:
`<module>`과 테스트 파일 제외; 외부 호출(`callee.isExternal` 의미, `witness_template.sc`와 같이 해소된 비외부 callee가 없음)을
하나 이상 포함; 그런 호출의 인자 하나 이상(**수신자 `argumentIndex 0` 포함**)이 **같은 메서드 안에서** 그 메서드의 소스로부터
`reachableBy`/`reachableByFlows`로 도달 가능. 소스 = (a) 그 메서드의 파라미터, (b) 그 메서드 안에서 이름이 `request`인 식별자,
(c) 아래 한정 규칙의 요청 접근자 호출. 그 밖의 둘러싼 식(호출 인자로 `request`를 받는 임의의 호출 등)은 소스로 승격하지 않는다.
메서드 내(intraprocedural)만 본다: 다른 메서드의 노드를 지나는 경로는 버린다. 손으로 쓴 sink 목록은 두지 않는다.

한정 규칙(요청 접근자), 원문: "a call whose receiver chain is rooted at the identifier `request` (e.g. request.args.get(...),
request.form[...]) is a source". 수신자 체인: field/index 접근(`<operator>.fieldAccess`/`<operator>.indexAccess`)의 기저는 인자 1,
메서드 호출의 기저는 수신자(인자 0); 그 밖의 연산자와 인자 0이 없는 일반 함수 호출(`helper(request)` 등)에서 체인이 끝난다.
근거: 실제 Joern(pysrc2cpg)은 모듈 수준 `request` 식별자에서 어떤 흐름도 전파하지 않아, (a)(b)만으로는
`os.system(request.args.get("c"))`이 범위 함수가 되지 않는다. 결과적으로 `request`를 내부 헬퍼에 넘겨 상수를 돌려받는
`os.system(helper(request))`는 범위 함수가 아니며, 헬퍼가 요청 데이터를 돌려주더라도 그 흐름은 메서드 간이므로 역시 아니다.

메서드별 타임아웃은 `witness_template.sc`와 같이 Future로 건다; 완료되지 않은 메서드는 **포함**(재현율 기준 fail-open)하되
타임아웃(`timed_out`)과 질의 오류(`errored`)를 구분해 각각 집계한다(`n_timed_out_methods`, `n_errored_methods`). 타임아웃된 Future는
취소되지 않으므로 이는 엄격한 계산 상한이 아니다.
범위 함수별 출력: 파일, 메서드명, 시작/끝 라인, 매칭된 외부 호출 코드 목록, `timed_out`, `errored`. LLM 입력은 함수 소스 + 그 파일의
import 줄과 모듈 수준 상수뿐이며, claim은 여전히 `contracts.validate_claim`을 통과해야 한다. 끝 라인을 모르는 메서드(끝 < 시작)는
파일 끝까지 발췌한다(fail-open; 뒤따르는 함수가 함께 보일 수 있음) — `n_unknown_end`로 집계. 시작 라인을 모르는 메서드는 위치를 정할 수
없어 발췌하지 않고 `n_unlocatable`로 집계한다. 같은 파일에서 다른 범위 안에 포함되는 범위는 한 번만 보인다.

**데이터.** BenchmarkPython 층화 개발 표본 2차: 시드 `"egv-disc-20261115"`, 범주당 10개, 1차 표본
(`results/benchmarkpython/benchmarkpython-egv-dev-20261115-r1/bench_sample_files.txt`)과 **서로소**. `helpers/` 파일은 이전처럼 실행
파일 목록에 포함한다. BenchmarkPython은 dev(`target-partition.json`)이므로 채점기가 라벨을 읽을 수 있다.

**지표.** 발굴 재현율(실제 취약 케이스 파일에 `bench_dev.ACCEPT`상 허용 CWE의 claim이 있음); 검증 후 precision/recall/F1
(`bench_dev.score`)을 taint 클래스와 비흐름 클래스 `{securecookie, trustbound, hash, weakrand}`로 나눠 보고; 모드별 LLM 호출 수와 토큰;
paired bootstrap(`bootstrap.paired`, 단위 = 테스트 파일)으로 D1−D0p, D2−D0p, D0p−D0. 보고와 판정은
`bench_dev gate --bench DIR --files <채점 파일 목록(helpers 제외)> --arm D0=… --arm D0p=… --arm D1=… --arm D2=… [--claims NAME=claims.json …]`
가 계산한다(네 arm 모두 필수).

**사전등록 게이트.** `SUPPLEMENT_PASS` ⇔ (D1 또는 D2)의 검증 후 recall − D0p ≥ +0.05 **그리고** 그 모드의 F1 ≥ D0p의 F1.
두 조건을 **한 모드가 동시에** 만족해야 한다(한 모드의 recall과 다른 모드의 F1을 섞지 않음). 비교는 혼동행렬에서 정확한 분수로 하며,
정의되지 않는 recall/F1(분모 0)은 통과하지 않는다.
그 외 `SUPPLEMENT_FAIL`. D0p − D0(묶음 효과)도 함께 보고한다. 튜닝 반복 없음.

**보안 불변식(변경 없음).** `JoernExecutor`만 사용; 모든 LLM 호출은 bwrap 클린룸(`llm.codex_llm`); 대상 코드를 실행하지 않음;
하니스 코드에 대상 토큰 없음(기존 정적 테스트); held-out 대상 비접근.

**오류 동작.** Joern 사용 불가 ⇒ D1과 `--discovery-mode union`은 실행을 거부한다(D0/D0p와 Joern 없이 저장 파일만 쓰는
`--union-from`은 영향 없음). 메서드별 타임아웃/질의 오류 ⇒ 포함하고 따로 집계. 발굴 배치 호출
실패 ⇒ 1회 재시도, 그래도 실패하면 실패 배치로 기록하고 진행(선별 제외 금지).

## Amendment — 2026-11-16: default discovery mode

하니스의 기본 발굴 모드는 `small`(D0p: 호출당 파일 ≤3, ≤12_000 바이트, 초과 단일 파일은 단독 호출)이다. 근거는 EXP-0015의 사전등록 비교(D0p−D0
recall +0.246)다. `batch`(D0)는 EXP-0013/0014 재현용으로 명시 옵션(`--discovery-mode batch`)으로만 남는다. 다른 계약(프롬프트, claim 스키마,
검증 arm)은 바뀌지 않는다.

## Amendment — 2026-11-16: graph-bridged discovery (D3)

**목적.** D1 `graph_scope`는 정적으로 해소되는 흐름만 범위에 넣는다. 반사/계산된-이름 동적 디스패치(`getattr(obj, <런타임 문자열>)`,
dict/registry 라우팅)는 CPG가 콜 엣지를 못 만들어 cross-file source→sink가 끊긴다. D3은 그 **미해소 동적 콜만** LLM에 넘겨 가능한 타깃
집합을 복원하고, 복원된 엣지를 **candidate(신뢰 엣지 아님)**로 주입해 reachability를 재계산한다. 범위: dev만.

**발굴 모드 D3 `graph_bridged`(§2 추가).** D1 위에 (a) 미해소 동적 디스패치 사이트 감지, (b) 그래프가 후보 집합 bound, (c) LLM 디스패치
해소, (d) inferred-edge candidate 주입 + 재-reachability.

**(a) 감지.** `dispatchType=DYNAMIC_DISPATCH`이며 `methodFullName` 미해소(`<unknownFullName>`/외부 미해소)인 콜, 또는 `getattr(<recv>,
<비상수>)` 반환값에 대한 콜. reflective/computed-name만 — 타입복구로 해소된 가상 디스패치는 D1이 이미 포함한다.

**(b) 후보 bound(그래프).** 사이트마다 가능한 타깃을 싸게 열거: 같은 모듈/`TYPE_DECL`의 callable 속성, dict/registry 리터럴의 값, 데코레이터
등록 대상. 이 집합만 LLM에 제시(레포 전체 아님).

**(c) LLM 해소(계약).** 입력 = 디스패치 메커니즘 소스 + 호출 맥락 + 그래프 열거 후보 이름. **힌트 없음**(취약점·싱크·CWE 문구·정답 유도 금지;
하니스에 대상 토큰 없음, 일반화-2). 출력 = `{possible_targets, determinable, selector, arg_externally_controlled}`. `determinable=false`면
엣지를 주입하지 않는다(과잉확신 억제, 측정-2와 결).

**(d) inferred-edge candidate 계약.** 주입 엣지를 지나는 claim은 `egv-claim-v1`에 `edge_origin="llm_inferred"`를 달고, witness·검사기에서
정적 사실과 **동일 신뢰로 취급하지 않는다**. 이 claim은 **Stage-II 동적 확증 전까지 CANDIDATE**이며 정적만으로 CONFIRMED 될 수 없다.
Stage-II(IAST)가 런타임 바인딩을 관측해 엣지의 실재까지 확증한다(역할분할-5: 그래프=컨텍스트, 동적=FP·실재 권한).

**암(EXP-0016).** G=graph-alone(D1, 브리지 없음) · L=LLM-alone(D0p 무그래프) · H=hybrid(D3). 사전등록 게이트·지표는 EXP-0016 유닛에 고정.

**보안 불변식·오류 동작(변경 없음 + D3).** `JoernExecutor`만; 모든 LLM 호출 bwrap 클린룸; 대상 미실행; held-out 비접근. Joern 없으면
D3 거부(D1과 동일). 해소 LLM 무응답=`MISSING`(엣지 주입 안 함). 감지 0건이면 D3 = D1(추가 엣지 0).

**상태.** 계약 명시, 구현·검증은 EXP-0016. 현재 **specified-but-unimplemented**.

## Amendment — 2026-11-16: Q2 graph-coverage kill test on real CVE code (EXP-0017)

**목적.** Q2("완성된 그래프가 좁힌 cross-file source→sink 컨텍스트가 LLM 탐색을 돕는가")에 대한 투자 전에, 그 **필요조건**을 LLM 없이 잰다:
실제 CVE 코드에서 Joern이 공격자 입력 지점부터 취약 함수(수정된 줄)까지 **파일을 넘는 흐름**을 실제로 이어 주는가. 이어 주지 못하면(그래프 단절이든
취약점이 함수 안에 자족적이든) 그래프가 Q2 컨텍스트를 공급할 여지가 없다. 범위: RepoPairBench **dev** 분할만. 자가저작 합성 파일럿(이전 설계)은
인공 예산·그래프 최선 조건·제품과 다른 암 때문에 결정 질문을 검증하지 못해 폐기했다(사전 실행 0회).

**대상.** dev 19쌍 중 CWE가 고정 흐름형 목록 {22, 74, 77, 78, 79, 89, 94, 116, 502, 601, 611, 918}에 속하는 쌍의 취약(`-v`, 수정 커밋의 부모)
스냅샷. 라벨 = DREA `vuln_data`(파일, 수정 전/후 함수). **수정 줄** = 수정 전 함수에서 수정 후와 달라진 줄(difflib). held-out 레코드는 저장소 필드만
읽어 거른다.

**source 규칙(일반, 대상 토큰 없음).** (W1) 식별자 `request`에 뿌리를 둔 접근자 호출, (W2) 속성명이 {route, get, post, put, patch, delete,
api_route, websocket}인 호출 데코레이터 또는 이름이 `whitelist`인 데코레이터가 붙은 함수의 파라미터, (C1) `parse_args`/`parse_known_args` 호출,
`sys.argv`, `os.environ` 접근·`os.getenv`, `input()`. source 계열별로 따로 보고한다.

**측정(쌍마다, Joern `JoernExecutor`, pysrc2cpg; CPG 입력 = 스냅샷의 테스트가 아닌 `.py` 파일만, `scope.is_test_file` 규칙).** 표적 T = 라벨 함수의 파라미터 + 수정 줄 위 호출의 인자. `T.reachableByFlows(sources)`의 각 경로에 대해
source 메서드 파일 ≠ 라벨 함수 파일이면 cross-file. 분류: **XFLOW**(cross-file 흐름이 T에 도달) · **LOCAL**(도달 흐름이 같은 파일 안뿐, source가 라벨
함수 안이면 `self`로 표기) · **CG_ONLY**(데이터흐름은 없으나 라벨 함수가 source 보유 메서드나 W2 함수로부터 호출 그래프상 ≤15단계로 도달) · **NONE**.
CPG 빌드 실패·질의 타임아웃은 `ERROR`(분모 유지, NONE과 별도 보고).

**게이트(실행 전 고정).** n = 대상 쌍 수. **KILL(→FAIL)** ⇔ XFLOW ≤ ⌊0.25n⌋: 그래프는 실제 CVE 코드에서 Q2 컨텍스트를 거의 공급하지 못한다 → Q2
투자 중단, LLM-first. **GO(→PASS)** ⇔ XFLOW ≥ ⌈0.65n⌉: 필요조건 충족 → 실데이터 탐색 실험(이 명세의 장부·세션·strict 룸·H/R 패킷 재사용)에 투자.
그 외 INCONCLUSIVE. PASS도 그래프의 가치를 보이지 않는다(필요조건일 뿐). ERROR가 n/3 초과면 INCONCLUSIVE. 튜닝 반복 0회(source 규칙·CWE 목록·
분류 규칙은 실행 후 변경 금지).

**위협.** DREA는 수정이 한 함수에 있는 CVE를 고른 데이터셋이라 자족적 취약점 쪽으로 치우칠 수 있다(그 경우 결론은 "이 분포에서"로 한정). source 규칙이
GUI·설정 파일 입력을 덮지 못하면 NONE이 늘어난다(계열별 보고로 분리). n이 작아(≈9) 비율 추정은 거칠다 — 이 측정은 투자 스크리닝이다.

**보안 불변식.** LLM 호출 없음. 저장소는 공개 원격에서 해당 커밋만 받아 `/var/tmp/oc-rpb-dev/`(LLM 클린룸에서 가려지는 위치)에 둔다. 대상 코드는 실행하지
않는다. `JoernExecutor`만(네트워크 격리). held-out 비접근.

**유지 인프라.** 이후 실데이터 탐색 실험용으로 구현·검증된 것: `evaluation/harnesses/egv/strict_room.py`(PITFALLS#측정-7),
`evaluation/harnesses/crossfile/{budget,session,packets,graph_index,retriever,gate,blind_audit}.py`. 이들의 계약(고유 증거 장부, 공통 도구,
H/R 동일 렌더, 게이트 결정률)은 그 실험의 사전등록에서 다시 고정한다.
