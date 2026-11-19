# PITFALLS — OpenCheck 재발방지 교훈

작업 시작 전에 읽는다. 각 항목은 선언형 1~3줄이며 끝의 괄호가 출처다. 헤딩과 번호(`확정-2` 등)는
외부(실험 레지스트리 `lessons:`)가 `PITFALLS#<id>`로 참조하므로(각 항목 앞의 `<a id="…"></a>`가 조각링크 앵커) **바꾸거나 재번호하지 않는다.** 새 교훈은 섹션 끝에 추가한다.

## 확정 (confirmation)

- <a id="확정-1"></a>**확정-1** agent ≠ evidence. 에이전트는 가설·요청·보고를 제안만 한다. `CONFIRMED`는 `confirmation_oracle`만 발급한다. (설계백로그 §1) **(2026-11-15 정정: 2026-11-14 owner 결정으로 활성 확정 권한은 agent-judgment(judge verdict `CONFIRMED`, `admit_judgment` B-C 규칙)로 옮겨졌고 오라클은 DORMANT다. 오라클만 발급하는 것은 사실 등급 `Provenance.CONFIRMED`(`graph_schema/provenance.py`)이며 judge verdict와 이름만 같다 — 둘을 구분해 쓴다.)**
- <a id="확정-2"></a>**확정-2** 헤드라인 `CONFIRMED`의 기본 의미는 `tainted_reaches_sink`(B)다. `working_exploit`(C)은 격리 내 안전 시연이 가능한 클래스만 선택 승급한다. C를 기본으로 잡으면 "느린 블랙박스"가 된다. (설계백로그 §1)
- <a id="확정-3"></a>**확정-3** 계측·오라클이 없는 클래스는 `UNOBSERVABLE`로 반환한다. 가짜 `CONFIRMED` 금지. 현재 cmdi/deser/code(RCE류) 미구현은 이 경우다. **(제안 계약 — 현재 구현은 `evaluation/four_agent_loop/execution_oracle.py`에서 RCE·unknown 클래스를 `UNSUPPORTED_HERE`로 반환한다(L300, L319). `UNOBSERVABLE`을 포함한 4-verdict 분류는 목표다.)** (설계백로그 §3)
- <a id="확정-4"></a>**확정-4** agent 소유 halt는 blind(HTTP 응답에 안 보이는) 클래스를 구조적으로 확정하지 못한다. XXE는 오라클 CONFIRMED인데 Planner/Evaluation은 SUCCESS를 선언하지 않았다. 확정 소유권은 오라클이다. (checkpoint-log, e2e-orchestrated v2)
- <a id="확정-5"></a>**확정-5** Evaluation은 advisory다. verdict 필드가 없고, stdout/exit만으로 판정을 만들 수 없다(`oracle_trace` 필수). **(제안 계약 — `EvaluationInputV2`는 목표 설계이며, 현재 오라클은 `oracle()`이 `response_body`/`iast_events`로 verdict를 직접 계산한다(L300-319).)** (설계백로그 §3 I2·I3)
- <a id="확정-6"></a>**확정-6** 라벨 정답지(`oracle.json`)와 런타임 `confirmation_oracle`은 별개다. 정답지는 `ground_truth`로 부른다. (설계백로그 §1, §7)

## 정적발견 (static findings)

- <a id="정적발견-1"></a>**정적발견-1** 사용자 입력으로 결정되는 동적 디스패치(`getattr(ctrl, request.params[...])`)는 정적으로 못 잇는다. `WITNESS_NOT_STATIC`은 경계이지 버그가 아니다. (설계백로그 P1, checkpoint-log r11)
- <a id="정적발견-2"></a>**정적발견-2** 갭은 빈 공간이 아니라 후보 집합이다. 정적 층이 fan-out을 과대근사로 열거하고(VulnPy 실측 1→46) 에이전트가 좁히며 오라클이 route별로 확정한다. (설계백로그 P1, checkpoint-log v4)
- <a id="정적발견-3"></a>**정적발견-3** 역할 분담은 발견=결정론(Joern `reachableByFlows`), 중간=agent(bridge는 `AGENT_PROPOSED`, 점선), 확정=oracle이다. 양끝이 결정론이다. (설계백로그 §1·P1, three-layer-graph-agent-oracle.md)
- <a id="정적발견-4"></a>**정적발견-4** 엄격한 정적 witness 게이트 단독은 recall이 0으로 붕괴한다(r11 survivor 0). 엔진 후보(`reachableByFlows`)+슬라이스 판정(r12)으로 복구했다. (checkpoint-log r11·r12)
- <a id="정적발견-5"></a>**정적발견-5** taint-to-sink 계열만 발견한다. IDOR·로직 결함·뷰 레이어 XSS는 별도 정책/증거가 필요하다. 구조 탐지는 일반화돼도 구조 ≠ 취약점이다. (checkpoint-log, DVNA E2E·dispatch detector)
- <a id="정적발견-6"></a>**정적발견-6** 데이터 흐름 witness를 LLM 검증자 입력에 더해도 precision은 오르지 않았다(BenchmarkPython Δ+0.010 [−0.073, 0.091], witness만 −0.022). VulnPy의 +0.282는 ReDoS 한 클러스터에서 클래스 전용 결정론 관찰(정규식 probe)이 만든 것이다. 그래프의 정밀도 기여를 주장하려면 클래스 전용 결정론 분석을 따로 측정한다. (EXP-0013/0014)

## 일반화 (generalization)

- <a id="일반화-1"></a>**일반화-1** 튜닝 집합(VulnPy = dev)은 탐색적(exploratory) 결과만 낸다. 일반화 주장은 동결된 held-out에서만 한다. (메모리 no-vulnpy-overfitting, 현재_구현_상태)
- <a id="일반화-2"></a>**일반화-2** VulnPy 오버피팅 금지. 규칙은 일반 규칙만 쓰고 레포 특정 토큰·경로(`/vulnpy/`, `do_*`)를 하드코딩하지 않는다. (메모리 no-vulnpy-overfitting, checkpoint-log generic-pipeline)
- <a id="일반화-3"></a>**일반화-3** blind 실험은 힌트(주석·독스트링, 프롬프트의 클래스·sink 이름, 안전 대조군 부재)를 먼저 제거한다. 힌트가 남은 run은 "blind"로 부르지 않는다. (checkpoint-log, DVNA·PyGoat 교정)
- <a id="일반화-4"></a>**일반화-4** 손으로 고른 슬라이스·직접 쓴 프롬프트는 파이프라인 우회다. 변별력 주장은 실제 파이프라인 단일 경로로 재측정한 값만 쓴다. (checkpoint-log, 방법론 교정)
- <a id="일반화-5"></a>**일반화-5** 측정하지 않은 지표는 `NOT_MEASURED`/`INCONCLUSIVE`로 기록하고 0으로 쓰지 않는다. 종료된 실험 행은 다시 쓰지 않는다. (AGENTS.md E2E experiment record, 실험레지스트리 §5)

## 증거등급 (provenance)

- <a id="증거등급-1"></a>**증거등급-1** 등급은 `OBSERVED`(Joern/CPG 결정론 사실), `INFERRED`(결정론 분석의 파생), `AGENT_PROPOSED`(에이전트 가설), `CONFIRMED`(오라클 런타임 확정)다. **(제안 계약 — 단일 enum은 아직 없다. 증거등급-4 참고.)** (설계백로그 §2)
- <a id="증거등급-2"></a>**증거등급-2** 발급 권한은 등급마다 고정한다. `OBSERVED`=joern_adapter/deterministic_analyzer, `INFERRED`=deterministic_analyzer, `AGENT_PROPOSED`=analysis_agent, `CONFIRMED`=confirmation_oracle. 비권한 주체의 발급은 거부한다. **(제안 계약 — 현재 강제되지 않는다. 현재 오라클 verdict는 XSS 반사=`CONFIRMED`/`REFUTED`(L306-307), IAST(sqli/pt/xxe)=`CONFIRMED_BY_INSTRUMENTATION`/`NOT_REACHED`(L316-317)다.)** (설계백로그 §2)
- <a id="증거등급-3"></a>**증거등급-3** Critique는 등급을 부여하지 않고 게이트만 한다. 에이전트 bridge는 `AGENT_PROPOSED`로 태깅하며, 오라클이 런타임 확정할 때만 증거로 승격된다. **(제안 계약 — 등급 태깅·승격은 설계 목표이며 현재 `execution_oracle.py`는 등급 필드를 다루지 않는다.)** (설계백로그 §2, checkpoint-log v3)
- <a id="증거등급-4"></a>**증거등급-4** 위 등급 enum·권한 규칙은 설계 확정 단계이며 코드 단일 enum은 아직 없다. 구현 여부는 `docs/현재_구현_상태.md`로 확인한다. (설계백로그 §2) **(2026-11-15 정정: 단일 enum은 이미 있다 — `src/agent_workflow/graph_schema/provenance.py`의 `Provenance`·`ProvenanceIssuer`와 발급 권한표; `(CONFIRMATION_ORACLE, CONFIRMED)` sentinel이 없어 `CONFIRMED` 스탬프는 아직 만들 수 없다. 2026-11-15 실험 드라이버(EXP-0008~0014)는 이 경로·`admit_judgment`를 호출하지 않았다.)**

## 역할분할

- <a id="역할분할-1"></a>**역할분할-1** IAST = 센서(안쪽 sink를 관측해 이진 증거 생산), `confirmation_oracle` 규칙 = 판사(verdict 발급). 센서가 판사를 겸하면 안 된다. (설계백로그 §3)
- <a id="역할분할-2"></a>**역할분할-2** 사람 = `UNOBSERVABLE` 잔여 + 심각도·업무 맥락 + 최종 서명. IAST+오라클이 대체하는 것은 존재 판정이지 심각도 판정이 아니다. (설계백로그 §3)
- <a id="역할분할-3"></a>**역할분할-3** Execution = 결정론 도구(LLM 아님). Evaluation = 조타 advisory. 하네스는 역할로만 쪼개고 취약점 클래스별 지식은 recipe로 얹는다. (설계백로그 §1·P2)
- <a id="역할분할-4"></a>**역할분할-4** md는 절차·가설·PoC 시도만 담는다. 확정·오라클·provenance는 typed 계약이다. (설계백로그 §1)
- <a id="역할분할-5"></a>**역할분할-5** FP는 동적 실험이 관리하고 그래프는 컨텍스트를 관리한다. 그래프(CPG `reachableByFlows`)를 FP 필터로 평가하지 않는다 — 도달성은 "도달하지만 악용 불가" FP를 구분하지 못한다(EXP-0013/0014). 그래프는 발굴 범위·슬라이스·교차 파일 경로·결정론 검사의 재료(상수·호출 해석)로, 동적 실험은 런타임 근거로 FP를 거르는 역할로 각각 측정한다. (owner 명확화 2026-11-15)

## 측정 (measurement)

- <a id="측정-1"></a>**측정-1** 답지 라벨은 seed `disposition`으로만 정한다. counterexample id를 문자열로 쪼개 함수명과 맞추지 않는다(`counter.ssrf.fixed-destination.url`→`url` 버그가 SSRF 반례 8개를 참 seed로 세어 "LLM 조작" 서사를 만들었다). 채점은 `evaluation/Answer_Key_Scoring/scorer.py` 하나로 한다. (checkpoint-log 2026-11-15 witness 파이프라인)
- <a id="측정-2"></a>**측정-2** TIMEOUT·NO_JSON·파싱 실패는 기각이 아니라 `MISSING`이다. 응답 실패를 REFUTED/UNCERTAIN에 섞으면 precision이 부풀려진다(EXP-0011 NEG 24 중 8이 무응답). (EXP-0011)
- <a id="측정-3"></a>**측정-3** precision은 기저율과 함께 보고, 같은 패턴을 공유하는 라벨은 클러스터로 센다(VulnPy NEG 24 ≈ 패턴 2개). has_path-only witness의 precision 0.579는 POS 기저율 0.593과 같다 — 경로 존재는 취약 판별력이 아니다. (witness 파이프라인 r1)
- <a id="측정-4"></a>**측정-4** 확정 단계(오라클·judge)의 precision은 **NEG가 그 단계에 도달했을 때만** 측정된다. 2026-11-15 "3타깃 precision 100%"(확정 24 = VulnPy IAST 12 + DVNA 5(UNCERTAIN 2 포함) + PyGoat 7)는 오라클·judge의 FP 제거가 아니라 sink 목록이 발굴을 좁힌 결과였다 — EXP-0008이 오라클에 보낸 12건은 POS 10 + NOT_ESTABLISHED 2 + NEG 0, REFUTED 0이고, DVNA·PyGoat는 RETAIN 5→5·7→7로 안전 미끼가 판정 단계에 오지 않았다. 그 대가는 recall(VulnPy 10/35·DVNA 5/6·PyGoat 7/11). 확정 단계를 평가할 때는 "오염 입력이 sink에 도달하지만 안전한" NEG를 반드시 그 단계까지 보낸다. 실행 없는 judge CONFIRMED(EXP-0009/0010)는 제품 `admit_judgment` B-C 규칙(OBSERVED flow + 런타임 관측 필요)에서 성립하지 않는다. (EXP-0008~0010, 독립 심사 2026-11-15)
- <a id="측정-5"></a>**측정-5** 발굴 recall 손실은 먼저 묶음 크기로 의심한다. 파일 ~25개(40 KB)를 한 호출에 넣으면 LLM이 파일을 통째로 건너뛴다 — 묶음만 ≤3 파일·≤12 KB로 줄여도 BenchmarkPython 검증 후 recall이 0.474 → 0.719(+0.246 [0.111, 0.385])였고, 그래프 범위 발굴의 추가 이득은 +0.018~+0.035(CI 0 포함)였다. 그래프 효과를 주장하기 전에 같은 크기 묶음의 무그래프 대조군을 둔다. (EXP-0015)
- <a id="측정-6"></a>**측정-6** self-contained(소스+싱크 한 함수) 취약점 코퍼스로는 cross-file 그래프-브리지 하이브리드의 고유 가치를 분리 측정할 수 없다. route 구동 Stage-II IAST는 "싱크를 찾았나"를 확증할 뿐(암이 어떻게 찾았는지 무관), self-contained면 LLM-소스읽기(L)가 그래프-하이브리드(H)만큼 찾는다 — EXP-0016 VulnPy dispatch-gated 39쌍에서 recall_confirmed H 1.0(17/17) ≈ L 0.941(16/17) ≫ graph-scope-단독 G 0.824(14/17), H−L=+0.059는 유의하지 않음. 또 정적 end-to-end metric(source.file≠sink.file)은 발굴 claim이 source를 로컬 함수로 귀속하므로 세 암 모두 0 — cross-file 체인은 claim 스키마로 표현되지 않는다. (c)를 재려면 source와 sink가 실제로 파일을 넘는 whole-app 코퍼스가 필요하다. (EXP-0016)
- <a id="측정-7"></a>**측정-7** 마스킹만으로는 클린룸이 아니다 — 도구를 없애야 한다. 레거시 bwrap 룸(`/tmp`·`/var/tmp`·이 레포 `results/`만 tmpfs)에서도 luna는 read-only 샌드박스의 셸/JS 도구로 가려지지 않은 홈(다른 워크트리의 `results/`, `~/.codex/plugins/data` 리뷰 로그)을 읽을 수 있었고, 모든 분석 호출에 사용자 전역 OMX `AGENTS.md`·hooks·플러그인 지시가 주입됐다(2017/2017). 2026-11-16 감사(`CODEX_HOME` 세션 로그, 11/09–11/16, cwd=/tmp luna 2017세션 중 셸 22): bwrap 이전(11/09–11/10) Stage-II planner 3세션이 하니스 scratchpad의 route/payload 표를, agent-judgment 슬라이스 프로토타입 1세션이 `results/ground-truth/vulnpy-source-path-v3/manifest.json`(답지)을 읽었고, PyGoat 슬라이스 1세션은 `find /`를 시도(타임아웃, 미독)했다. EXP-0011(도구 사용 설계, bwrap 없음)은 65/65 세션이 다른 런의 `results/vulnpy` 산출물까지 탐색했다. bwrap 시대(EXP-0013–0016)는 EGV verifier 10세션(ReDoS 6 = 패턴을 직접 시간측정, BenchmarkPython 4 = 가려진 `/tmp` 조회→빈 결과)과 EXP-0016 런 1/73세션(H암 ssrf 묶음, 플러그인 리뷰 로그 grep; 프롬프트 밖 주장 0, H−L·H−G 차이 항목의 출처 아님)이 셸을 썼고, 답지 열람은 없어 EXP-0013–0016 판정은 유지된다. 규칙: 새 실험의 분석 호출은 `strict_room.strict_llm`을 쓴다 — 홈 전체·`/tmp`·`/mnt` 등 은닉, 호출마다 새 `CODEX_HOME`(auth만 bind), user config·rules 무시, 셸·JS·hooks·plugins off, `--json` 이벤트 감사(도구 item 첫 등장·턴 내 error = `TOOL_USE_DETECTED`), 호출 rollout의 도구 목록·주입 지시 감사, 코퍼스·라벨 마스크 필수, preflight canary. 위험 신호는 "마스크했다"가 아니라 "모델이 무엇을 할 수 있나"로 점검한다. 원자료 `results/diagnostics/cleanroom-audit-20261116-r1/`. (EXP-0017 사전 감사)
- <a id="측정-8"></a>**측정-8** 실제 CVE 코드에서는 그래프가 강한 영역(파일을 넘는 긴 오염 체인)이 드물다. RepoPairBench dev 흐름형 9쌍에서 Joern이 일반 진입 source→라벨 함수로 cross-file 흐름을 이은 것은 2쌍, source가 라벨 함수 안인 자족형 4쌍, 호출 경로는 있으나 데이터흐름 단절 2쌍, 미도달 1쌍(EXP-0017 KILL). 그래프 컨텍스트의 가치를 재기 전에 "그 컨텍스트가 존재하고 그래프가 실제로 잇는가"를 LLM 없이 먼저 잰다 — 합성 코퍼스로는 이 분포를 만들 수 없다(설계가 그래프 최선 조건을 강제한다). (EXP-0017)
- <a id="측정-9"></a>**측정-9** "진입점부터 읽기"는 진입점이 코드 대부분을 덮으면 순서 정보가 거의 없다. RepoPairBench dev 19쌍에서 일반 진입점 규칙으로 도달한 영역이 비테스트 토큰의 중앙값 66%였고, 라벨 파일 11쌍은 그 자체가 거리 0이라 순서가 경로 정렬에 맡겨졌다(coverage@0.10 0.000 < 무작위 0.081). 라이브러리·ORM·설정 코드는 진입점 규칙에 안 잡혀 5/19가 미도달이었다. 읽기 순서 신호를 주장하려면 도달 여부가 아니라 진입점 안에서의 세분된 우선순위(거리 0 그룹 내부)를 먼저 확보한다. (EXP-0018)
- <a id="측정-10"></a>**측정-10** 사전등록 전에 **실제 입력 준비 경로**를 대상이 아닌 저장소로 한 번 통과시킨다. EXP-0019는 합성 smoke만 통과시킨 뒤 실행했고, EXP-0017용 얕은 checkout(`--depth 2`)이 product intake의 `SHALLOW_REPOSITORY` 검사에 19/19 걸려 가설을 전혀 재지 못했다. 이런 준비 결함은 게이트 산식이 FAIL이어도 FAIL로 판정하지 않고 NOT_MEASURED로 기록하고, 고친 준비로 새 유닛을 연다. (EXP-0019)
- <a id="측정-11"></a>**측정-11** 현재 제품 Stage I(source-review v8, Graft)은 소형 데모 대상 밖에서 검증된 적이 없고, 실제 1–20 MB 저장소에서는 preflight도 통과하지 못했다 — RepoPairBench dev 내용 동일 재구성 11쌍 중 0/11(intake 트리 항목 3, 크기 상한 1, Graft 비정상 종료·그래프 무효 5, callable 매핑 2). 파이프라인 비교의 기준 암을 정하기 전에 그 기준이 대상 분포에서 **실행 가능한지**부터 LLM 없이 확인한다. (EXP-0020)
- <a id="측정-12"></a>**측정-12** 실제 CVE에서 Stage I LLM 발굴의 병목은 읽기 순서가 아니라 **무엇을 짚느냐**다. RepoPairBench dev 19쌍에서 라벨 파일을 단독으로 읽혀도(낙관적 상한) 비흐름형(인증·인가·로직) 10쌍은 1쌍만 짚었고, 흐름형 9쌍은 6쌍을 짚었지만 그중 3쌍은 수정본도 똑같이 짚었다(구분 3/9). 정적 발굴은 "위험해 보이는 함수"를 짚을 뿐 수정 전후를 가리지 못하므로, 판별 개선은 정적 Critique가 아니라 실행 증거(Stage II)로 잰다. (EXP-0021)
- <a id="측정-13"></a>**측정-13** 위협모델 idiom은 **신뢰된 저작 데이터**(레포 커밋·리뷰)이지 공격자 입력이 아니다 — 그래서 L1a seed 스캔의 ReDoS 방어는 저작 실수를 막는 수준으로 범위를 둔다: 로드 시 그룹-수량자(`)*`·`)+`·`){`)와 비한정 수량자 수(>4)를 정적 거부하고, 스캔 시 라인 길이(2000자)를 상한한다. 정적 휴리스틱만으로는 적대적 ReDoS를 완전히 막지 못한다(인접 저차 다항식 `a*a*b`는 상한 라인 안에서 느릴 수 있음). 완전한 내성(RE2·샌드박스 매칭)은 유보이며, 대상 **코드**(공격자 제어)에는 이 신뢰 가정을 적용하지 않는다. (static-domain-analysis M1 L1a)
