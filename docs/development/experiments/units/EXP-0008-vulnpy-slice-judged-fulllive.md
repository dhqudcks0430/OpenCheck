---
id: EXP-0008
title: VulnPy slice-judged E2E on full live source (95py) — engine discovers (Joern reachableByFlows) → luna judges → Stage II dynamic IAST
status: TERMINAL
date: 2026-11-15
target: vulnpy
run_ids: [vulnpy-slice-judged-e2e-20261115-r1]
impl_revision: 1026edb36e8de37f272cb605bc89736f9d121c8c
baseline: null               # sealed r12 raw (results/vulnpy/vulnpy-slice-judged-e2e-20261109-r12/) — not a registered unit
changed_vars: [slice_judged_engine_discover_judge, full_live_source_95py]
unchanged: [docker image ocvulnpy:b81885e --network=none, IAST sitecustomize shim, r12 source/sink idiom policy (do_* param as source), Joern pysrc2cpg + JDK21, luna gpt-5.6-luna@medium via codex exec]
model_roles: {judge: gpt-5.6-luna@medium}
raw_path: results/vulnpy/vulnpy-slice-judged-e2e-20261115-r1/
spec: null
generalization: exploratory
verdict: PASS
supersedes: null
lessons: []
---

## 가설

r12 slice-judged 아키텍처(엔진이 `reachableByFlows`로 후보 발굴 → luna가 slice를 RETAIN/DISCARD 판정 →
survivor를 Stage II 동적 IAST로 확정)를 **staged src(41py)가 아니라 전체 라이브 저장소(apps+src+tests = 95py)**
위에 CPG를 다시 빌드해 돌려도, 발굴/판정/동적 확정이 정상 작동하고 봉인 r12(14 발굴 → 12 RETAIN → 12/12
CONFIRMED_BY_INSTRUMENTATION)와 정합한 결과에 도달한다. 전체-저장소 입력이 추가 noise(tests/apps 함수)를
들여도 luna 판정이 false positive를 흡수한다.

## 결과

- CPG(전체 라이브 95py): 95 files / 1230 methods / 64 `do_*` 핸들러 / sink calls 17.
- Stage I: **14 발굴 → 12 RETAIN / 2 DISCARD** (luna@medium). DISCARD = `do_xml_dom_pulldom_parsestring`
  (SAX/Expat 기본 외부엔티티 비활성 → XXE 아님), `do_tarfile_open` (아카이브 경로 읽기만 → traversal 아님).
- Stage II: **12/12 CONFIRMED_BY_INSTRUMENTATION** (4-label 전부 CONFIRMED; REFUTED/INCONCLUSIVE/UNOBSERVABLE 0).
- vs 봉인 r12(staged 41py): headline 14→12→12/12 동일. retained 구성만 상이 — `do_xml_sax_parsestring`
  r12 DISCARD→이번 RETAIN(CONFIRMED), `do_tarfile_open` r12 RETAIN→이번 DISCARD. 경계 사례에 대한 luna 판정
  variance(파이프라인 변경 아님).
- luna per-call 토큰 사용량: NOT_MEASURED (ad-hoc r12-류 하네스는 wave 토큰을 방출하지 않음).

## 결론

PASS — 가설 성립. 전체 라이브 저장소(tests/apps noise 포함)로 CPG를 재빌드해도 발굴/판정/동적 확정이 r12
headline을 재현했고, luna 판정이 추가 noise에서 false positive를 흡수했다(발굴 14 중 2 DISCARD). 단 경계
사례(sax/tarfile)에서 판정이 결정론적이지 않음이 드러났다. VulnPy는 dev set이므로 일반화 아님(exploratory).
확정의 일부는 아키텍처가 아니라 `do_*`-param-source 명시 정책에서 온다(getattr 디스패치 gap 우회; 제품
`cpg_substrate` 어댑터는 이 소스를 아직 표현 불가 — EXP-0006에서 VulnPy 후보 0). 다음 후보: ④ 파라미터
소스 확장 후 동일 E2E 재측정, 또는 held-out 타깃에서 slice-judged 동적 확정.

리빙 문서 영향: 두 리빙 명세(`docs/Agent_Workflow_통합_명세서.md`, `docs/현재_구현_상태.md`)의 현재 결론
(VulnPy slice-judged 동적 확정 성립, getattr gap은 do_*-source 정책으로 우회)은 본 run으로 재확인되며 내용
변경 없음. 시계열 상세는 `docs/development/checkpoint-log.md`.
