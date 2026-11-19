# OpenCheck OSS 분석 파이프라인 결정사항

> 상태: 신규 OSS 분석 파이프라인 방향 결정
>
> 이 문서는 기존 구현을 설명하는 문서가 아니라, 앞으로 상세 명세와 구현 계획을 갱신할
> 때 먼저 따라야 할 OSS 분석 파이프라인의 방향 기준이다. 기존 상세 계약의 기준은
> [`Agent_Workflow_통합_명세서.md`](./Agent_Workflow_통합_명세서.md),
> `OSS Admission·Capability Broker Design`,
> 실제 구현 상태의 기준은
> [`현재_구현_상태.md`](./현재_구현_상태.md)다. 세 문서가 이 결정과 충돌하는 부분은 현재
> 구현 또는 과거 목표를 나타내며, 후속 단계에서 이 결정에 맞춰 별도로 개정한다.

## 1. 제품 정의

OpenCheck의 목표는 오픈소스 저장소에 보편적인 `SAFE` 또는 `TRUSTED` 도장을 찍는 것이
아니다. 사용자가 로컬 LLM이나 MCP를 통해 임의의 OSS를 내려받아 사용하려 할 때, 정확히
고정된 소스 snapshot을 분석하여 다음 질문에 답하는 **OSS admission·capability broker**다.

1. 이 snapshot에서 어떤 공격 표면과 위험 가설을 발견했는가?
2. 그 가설은 어떤 코드와 도구 증거로 지지되거나 반박되는가?
3. 분석하지 못했거나 확실하지 않은 영역은 무엇인가?
4. 이 결과를 근거로 해당 OSS에 어떤 host capability를 허용하거나 거부해야 하는가?

최종 결정은 대상 전체에 대한 절대적 신뢰가 아니라 다음 입력에 결합된 조건부 결정이다.

```text
exact source snapshot
+ host context
+ requested capabilities
+ evidence coverage
+ policy version
→ admission decision
→ optional least-privilege capability grant
```

## 2. 확정한 핵심 원칙

### 2.1 recon 에이전트가 배치하고, Analysis가 탐색부터 가설 생성까지 맡는다

- 별도 **recon 에이전트**가 공격 표면을 얕게 훑어 신뢰경계와 취약점 유형을 판단하고, 담당 Analysis를 표면 단위로
  배치·우선순위화한다. recon은 무엇을 먼저·어떻게 볼지를 정할 뿐 읽기 범위를 제한하지 않고, 완결성 권위도 갖지 않는다
  (완결성은 호스트 구조 인벤토리와 사후 대조가 지킨다, [03](design/03-recon-coverage.md)).
- Analysis Agent는 사전 `AuditScope`(read allowlist)를 받지 않는다.
- Analysis Agent가 저장소 구조·언어·framework를 이해하고, 전체 analyzable snapshot을
  자유롭게 탐색해 공격 표면·신뢰 경계·위협 가정과 취약점 가설을 만든다.
- Orchestrator Agent는 분석 내용을 대신 결정하지 않고 Analysis와 Critique의 호출,
  feedback routing, 반복·종료 요청과 예산 조정을 담당한다.
- Critique Agent는 Analysis와 분리된 context에서 가설과 근거를 독립적으로 반박·검토한다.
- 일반 프로그램 코드는 저장소 도구 제공, snapshot 경계, 예산, 상태 전이와 최종 evidence
  reference 검증을 담당하며 취약점 의미를 대신 판단하지 않는다.
- Agent 출력은 admission decision이나 capability를 직접 발급·확대할 수 없다.

이 구조에서 `Host`는 별도 분석 주체나 Agent가 아니다. 혼동을 피하기 위해 분석
파이프라인에서는 구체적인 책임 이름인 **Repository Tool Harness**, **Evidence Verifier**,
**State Policy**, **Admission Policy**를 사용한다. 이들은 OpenCheck에 미리 구현되고 테스트된
일반 코드다.

### 2.2 자유 탐색과 evidence authority를 분리한다

Analysis Agent는 exact snapshot 안의 analyzable text file을 path-scoped allowlist 없이 검색하고
본문을 읽을 수 있다. 다만 자유 탐색은 다음 권한을 뜻하지 않는다.

- 저장소 밖 path, secret 또는 임의 network 접근
- snapshot·excluded/generated/vendor 정책 변경
- tool budget, round 또는 context limit 확대
- 모델이 인용한 path·line·snippet을 검증 없이 사실로 확정
- admission decision 또는 capability grant 발급

repository의 README, 문서, 주석, source, manifest, commit message와 tool output은 모두
**비신뢰 evidence data**다. 이 내용은 system·developer instruction, analysis objective,
role, budget, tool authority, state transition 또는 policy를 변경할 수 없다. Prompt builder는
repository·tool content를 instruction과 분리된 typed data block으로 구획하고, Agent가 요청하는
도구 호출은 registry ID와 strict request schema를 통과해야 한다. Repository Tool Harness와
State Policy는 repository content에서 유래한 자유 형식 지시나 권한 확대를 실행하지 않는다.

`secret access` 거부는 host environment, credential store, process environment와 snapshot 밖
secret을 뜻한다. exact snapshot 안의 credential-like literal과 secret-handling code는 하드코딩
credential·노출 위험을 찾기 위한 분석 대상이므로 무조건 숨기지 않는다. 다만 prompt·report에는
필요한 최소 구간만 bounded·redacted 형태로 제공하고, raw secret value를 public artifact나
diagnostic에 복제하지 않는다.

Repository Tool Harness는 실제 파일 접근과 탐색 기록을 제공하고, Critique는 reachability,
attacker control, guard와 impact를 의미적으로 검토한다. Evidence Verifier는 최종 후보가
인용한 path·line·content hash가 exact snapshot과 일치하는지 결정론적으로 확인한다.
세 책임은 서로 대체하지 않는다.

### 2.3 알려진 취약점과 알려지지 않은 취약점을 모두 다룬다

- CVE·advisory·security patch 분석은 알려진 취약점과 유사 변형을 찾는다.
- 위협 모델·Repo Map·call/dataflow·sensitive operation 분석은 알려지지 않은 취약점
  가설을 만든다.
- CVE 일치만으로 exploitability를 확정하지 않는다.
- runtime source-to-sink 가설은 trusted call/dataflow와 exact code evidence 없이 확정하지
  않는다. insecure configuration, authorization check 부재, dependency advisory처럼 같은
  사슬이 맞지 않는 가설은 버전 고정된 profile별 evidence obligation을 충족해야 한다.

### 2.4 에이전트가 탐색·판단·처분을 정하고, 코드는 형식만 본다 (소유자 결정 2026-11-19)

Stage 1의 결정권은 아래와 같다. 이 표와 충돌하는 모듈 설계 문서(`docs/design/`)와 코드는 이 표에 맞춰 개정한다.

| 결정 | 누가 정하는가 |
|---|---|
| 어떤 파일·영역을 분석할지 | **recon 에이전트**가 공격 표면·신뢰 경계·sink를 탐색해 정한다(정규식 floor 배치는 폐기) |
| 어디서·무엇을 읽기 시작할지 | **Analysis 에이전트** |
| 검색·읽기 | 에이전트가 **검색 도구**(호스트가 만들어 쥐어 줌)를 자유롭게 쓴다. 호스트가 창을 골라 주지 않는다 |
| 언제 멈출지 | Analysis↔Critique 루프가 끝날 때, 그리고 **Analysis가 Critique의 반박을 더 반박할 수 없다고 판단했을 때** 멈춘다(턴·무진전 카운터가 종료를 정하지 않는다) |
| 후보 주장의 근거 | **그래프 중심**: Analysis가 노드·엣지로 된 source→sink 인용 사슬(그래프 연결)을 근거로 낸다. 호스트는 형식·인용 참조만 본다. 족적은 세션 기억이다. 여기에 후보 관문 필드를 더한다 |
| 역추적(sink→source) | **Critique**가 한다. 호스트가 강제하는 별도 턴이 아니라 Critique 프롬프트·하네스에 박는다 |
| Critique의 탐색 | 도구를 자유롭게 써서 탐색한다. 샌드박스 실행은 하지 않는다(Stage 2) |
| 처리 순서·우선순위, 최종 처분 | **Orchestration 에이전트**. 코드는 결과의 형식만 판정한다 |
| 실행(재현·동적 확인) | **Stage 2**에서만 |

코드에 남는 일은 호스트 의무뿐이다: 스냅샷 고정, 도구 실행과 노출 장부, 인용 참조 검사, 결과 형식(스키마) 검증,
클린룸, 상태 기록, 예산 상한, 커버리지 대조. 예산 상한은 비용 안전장치이고 "언제 멈출지"의 판단이 아니다.

세부 결정:
- **검색 도구는 호스트 도구다.** 고정 스냅샷 위에 `ls`·`grep`·`read`(범위 자유)·`defs`·`refs`를 호스트가 구현하고, 에이전트가 한 턴에 여러 개를
  호출한다. strict_room 클린룸은 그대로 쓰고, 노출 장부는 도구가 실제로 돌려준 내용으로 기록한다.
- **후보의 추가 요구는 후보 관문 필드다.** source→sink 인용 사슬(그래프 연결)에 더해 낮은 신뢰 주체와 입력, 막아야 할 통제(가장 강한 통제)와 그 위치,
  넘는 신뢰 경계, 영향받는 자원·결과, 미해결 사실을 적는다. 이 값의 판단은 에이전트가 하고, 코드는 필드의 존재·형식·인용 참조만 본다.
- **기억은 세션 누적이다.** 한 에이전트 세션 안에서 이전 도구 결과와 추론을 컨텍스트 예산까지 그대로 쌓고, 넘칠 때만 족적 그래프 요약으로
  압축한다.
- **호스트는 최소로 둔다(과설계 금지).** 신뢰도는 하네스로 올린다. 코드는 세션 러너(호출·`lookup` 도구 실행·결과 누적·최종 응답 형식 검사),
  호스트 도구 다섯 개, 역할별 출력 스키마·인용 참조 검사, 파이프라인(recon → Analysis → Critique ↔ REFINE → Orchestration → 보고·인계),
  클린룸, 런 토큰 상한 하나만 갖는다. 그래프 버전·연결 멤버십 기계장치, 예약·라운드 예약, 합법성·처분 전제 표, 영수증·대조표, 압축 크기 증명,
  옛 경로를 살리는 단계별 이전은 만들지 않는다. 후보의 source→sink 연결은 에이전트가 낸 인용 사슬이고 코드는 인용만 확인한다.

## 3. Agent 구성과 역할

### 3.1 Orchestrator Agent

입력:

- admitted exact snapshot reference
- analysis objective와 optional user guidance
- Agent·tool·round·context budget
- 현재 run state와 typed artifact reference
- Critique feedback 또는 이전 round disposition

행동:

- Analysis와 Critique 역할을 순서대로 호출한다.
- Critique의 typed feedback을 Analysis의 다음 round로 전달한다.
- refinement, evidence recheck 또는 종료를 요청한다.
- 남은 budget과 artifact 상태를 보고 다음 interaction을 조정한다.

Orchestrator 출력은 다음 closed action으로 제한한다.

```text
RUN_ANALYSIS
RUN_CRITIQUE
REFINE_ANALYSIS
RECHECK_EVIDENCE
SUBMIT_FOR_VERIFICATION
STOP_INCONCLUSIVE
```

각 action은 현재 state, source artifact hash, target snapshot, round와 남은 budget에 결합된다.
Orchestrator는 feedback을 새 finding이나 evidence로 다시 쓰지 않고 artifact reference와 bounded
reason code만 route한다. State Policy가 action과 현재 state의 조합을 검증하고 실제 전이를
수행한다.

금지:

- 의미적 Recon, 공격 표면 또는 취약점 가설을 Analysis 대신 작성
- catalog에 없는 도구 생성 또는 실행
- 임의 network·shell·credential 요청
- server-owned budget이나 상태 전이 규칙 확대
- finding 확정, admission 결정 또는 capability 발급

Orchestrator는 Agent이지만 실행 엔진은 아니다. 상태 전이, 예산 집행과 tool execution은
결정론적 State Policy와 Repository Tool Harness가 수행한다. Stage I 역할이 Analysis와
Critique 두 개뿐인 초기 구현에서는 Orchestrator의 판단 폭을 작게 유지하되, Agent 간
feedback과 종료 결정을 한곳에서 관찰할 수 있도록 역할 자체는 보존한다.

Orchestrator를 Agent로 유지하는 이유는 기계적 transition 선택이 아니라, 여러 후보와
상충하는 Critique feedback이 있을 때 남은 mission budget을 어디에 배분하고 어떤 후보를 먼저
보완할지 선택하기 위해서다. 구체적으로 다음 판단만 허용한다.

- 경쟁 후보 사이의 bounded 우선순위와 round budget 배분
- Critique feedback을 근거로 Analysis refinement와 evidence recheck 중 하나를 선택
- coverage gap을 줄일 가능성이 가장 높은 미완료 후보를 선택하거나 조기 inconclusive 제안

단일 후보이거나 다음 action이 state와 disposition으로 유일하게 정해지면 모델 판단을 사용하지
않아도 된다. Orchestrator output이 누락·malformed·timeout이면 State Policy가 canonical artifact
order와 다음 deterministic fallback을 적용하며 provider를 자동 재시도하지 않는다.

```text
initial mission                         → RUN_ANALYSIS
valid Analysis artifact                → RUN_CRITIQUE
NEEDS_REFINEMENT + budget              → REFINE_ANALYSIS
evidence-only gap + budget             → RECHECK_EVIDENCE
SUPPORTED | SUPPORTED_OBSERVATION | REJECTED → SUBMIT_FOR_VERIFICATION
invalid output or exhausted budget      → STOP_INCONCLUSIVE
```

### 3.2 Analysis Agent

Analysis Agent는 Co-RedTeam Stage I처럼 의미적 Recon과 보안 분석을 하나의 연속된
trajectory에서 수행한다.

2026-08-23 승인된 Phase F static first-consumer에서는 이 의미적 책임 앞에 host-owned blind repository
graph/surface/task planning을 둔다. 이는 Analysis에게 finding answer나 read allowlist를 주는 단계가 아니라 모든
structural surface의 first-pass totality와 one-shot budget/authority를 고정하는 generic prior다. Analysis는 bounded
graph projection 안에서 의미적 가설과 evidence request를 제안하고, Git/Patch-informed overlay는 blind result를
덮어쓰지 않는 별도 lineage다. fixed Vulnpy identity와 expected answer는 마지막 qualification adapter에만 존재한다.

- Repository Tool Harness의 file inventory를 시작점으로 저장소의 용도, 언어, framework,
  manifest, dependency, build·install 방식과 entrypoint를 파악한다.
- exact snapshot의 모든 analyzable text file을 budget 안에서 자유롭게 검색하고 읽는다.
- 중요 파일, 공격 표면, 자산, 공격자 가정, trust boundary와 sensitive operation을 직접
  선정한다.
- entrypoint, execution condition, attacker-controlled input, guard와 sink를 연결한 취약점
  가설을 제안한다.
- 필요하면 registry에 있는 LSP, call graph, taint, patch/CVE 도구를 직접 선택해 bounded
  evidence를 요청한다.
- 읽은 경로, 사용한 도구, 확인하지 못한 영역과 coverage gap을 숨기지 않는다.
- 최종 취약점 판정, 상태 전이, admission 또는 capability 결정을 소유하지 않는다.

사전 `AuditScope`는 read allowlist로 사용하지 않고 `ScopeExpansionCandidate`도 두지 않는다. 별도 recon 에이전트는
담당 Analysis를 표면 단위로 배치하지만(§2.1) 읽기를 제한하지 않는다 — 배치된 Analysis도 스냅샷 전체를 예산 안에서 읽는다. 분석 결과를 표면별로 묶어야 하면 Analysis가
사후 `AnalyzedSurface`를 출력할 수 있지만, 이는 접근 권한이 아니라 결과 분류 artifact다.

### 3.3 Critique Agent

- Analysis와 분리된 context·role로 가설을 반박하려고 시도한다.
- reachability, attacker control, 실행 조건, sanitizer, authorization guard를 확인한다.
- CVE version range, fork 차이, backport 여부와 patch 의미를 검토한다.
- evidence가 부족하면 추가 evidence 또는 재분석 요청을 내고, 단순히 후보를 제거하지 않는다.
- 결과는 closed outcome으로 제한한다.

```text
SUPPORTED
REJECTED
NEEDS_REFINEMENT
SUPPORTED_OBSERVATION
```

Critique가 finding을 제거할 때는 bounded reason code와 코드 근거가 반드시 남아야 한다.

### 3.4 Repository Tool Harness

Repository Tool Harness는 Agent가 아니다. Analysis와 Critique가 저장소 전체를 실제로
탐색할 수 있도록 등록된 도구를 다음 조건으로 실행하는 얇은 제한 계층이다.

`analyzable snapshot`은 Recon이나 Agent가 미리 고른 path 집합이 아니다. exact snapshot의
모든 entry에 server-owned access class를 부여한 inventory 전체다.

```text
READABLE_TEXT
BINARY_METADATA_ONLY
EXPLICITLY_EXCLUDED
UNREADABLE
```

분류기는 path, media/encoding probe, size, user exclusion policy와 tool capability만 사용하며
취약해 보이는지 여부로 접근 대상을 제거하지 않는다. generated, vendor, minified, install,
embedded script와 credential-like 표시는 exclusion이 아니라 provenance/risk tag다.

- exact snapshot 안의 repository-contained text는 generated·vendor 여부와 관계없이 기본
  read/search 가능하되 provenance tag와 budget을 보존
- install script, embedded shell, minified text와 native binding metadata도 조용히 제외하지 않음
- binary body의 직접 prompt 주입은 거부하고 metadata·hash와 등록된 bounded string/symbol
  extraction만 허용하며 binary coverage gap 기록
- 저장소 밖 path와 symlink escape, host secret 접근 거부
- 명시적 사용자 제외 path는 exact path·reason을 coverage artifact에 남기고 coverage를 낮춤
- 도구별 timeout·memory·file·output budget
- Agent나 target repository가 요청하는 임의 network, process spawn, write와 secret access 거부
- server-owned registry에 pin된 analyzer binary만 별도 read-only analyzer sandbox에서 실행
- 입력·출력 schema 검증
- tool/version/config/snapshot/command identity receipt 기록
- Agent가 읽거나 검색한 path와 byte·call usage 기록
- raw tool output을 직접 권위로 사용하지 않고 evidence candidate로 정규화

analyzer sandbox는 target snapshot을 read-only로 mount하고, network·host credential·임의 executable
탐색을 차단하며, analyzer 전용 bounded scratch/output만 쓸 수 있다. compiler·LSP·scanner adapter는
plugin, build/install hook, annotation processor, project configuration command와 repository code
execution을 비활성화해야 한다. 이를 확실히 끌 수 없는 도구나 mode는 read-only Stage I registry에
등록하지 않고 별도 승인된 Stage II로 보낸다. analyzer child process의 executable hash, argv
template, environment allowlist, sandbox profile과 exit status도 tool receipt에 결합한다.

### 3.5 Evidence Verifier와 State Policy

Evidence Verifier는 Critique가 terminal disposition을 부여한 후보의 path·line·symbol·snippet·
content hash를 source snapshot과 대조한다. 의미적 reachability를 새로 판단하거나 Critique
verdict를 대신하지 않으며, reference가 틀리면 승인하지 않고 typed evidence gap으로
돌려보낸다.

verification 실패 후보는 `RiskHypothesis`로 정규화하지 않는다. State Policy는 정확히 다음
경로만 허용한다.

```text
EVIDENCE_REFERENCE_INVALID
→ budget·round가 남음: Orchestrator REFINE_ANALYSIS
→ Analysis가 reference·evidence만 보완
→ Critique 재검토
→ Orchestrator SUBMIT_FOR_VERIFICATION
→ Evidence Verifier 재실행
→ budget·round 소진: INCONCLUSIVE + typed evidence gap
```

Verifier 실패는 `REJECTED`로 과장하지 않고, 같은 후보를 Critique 없이 바로 승인하거나
Verifier만 무제한 재시도할 수도 없다.

State Policy는 허용된 Analysis↔Critique transition, round와 budget을 강제한다. Orchestrator는
전이를 요청할 수 있지만 직접 상태를 변경할 수 없다. Verifier는 terminal disposition마다 다음
서로 다른 결과 타입을 만들며 한 타입을 다른 타입으로 승격하지 않는다.

```text
verified SUPPORTED              → RiskHypothesis
verified SUPPORTED_OBSERVATION  → SupportedObservation
verified REJECTED               → RejectedFinding
unresolved NEEDS_REFINEMENT     → InconclusiveFinding
invalid reference exhausted     → InconclusiveFinding
```

`SupportedObservation`, `RejectedFinding`과 `InconclusiveFinding`은 `RiskHypothesis` collection에
들어가지 않는다. 각 collection은 원래 candidate·Critique disposition·Verifier receipt와 동일한
snapshot·mission identity에 별도로 결합된다.

### 3.6 Downstream Admission Policy

별도의 downstream policy는 terminal `StageIResult` 전체와 host context, requested capability를
결합해 admission decision을 계산한다. `StageIResult`는 hypotheses가 빈 collection이어도 유효하며,
hypotheses·observations·rejected·inconclusive collection과 최종 coverage vector·gap을 모두
포함한다. 여기서 terminal은 lifecycle이 닫혔다는 뜻이지 coverage가 반드시 `complete`라는 뜻이
아니다. 이 policy는 분석 Agent가 아니며, capability grant는 실제 mediator가 구현되기 전까지
비활성 상태로 둔다.

decision enum과 별도로 public primary reason을 최소 다음 closed taxonomy로 구분한다.

```text
DENY_CONFIRMED_RISK
DENY_INSUFFICIENT_EVIDENCE
QUARANTINE_UNSUPPORTED
ALLOW_WITH_CAPABILITIES
ALLOW_SANDBOXED
```

확인된 위험 때문에 거부한 경우와 coverage·provenance 부족으로 grant를 거부한 경우는 서로 다른
reason을 사용한다. 일반적인 증거 부족은 decision `INSUFFICIENT_EVIDENCE`와
`DENY_INSUFFICIENT_EVIDENCE` reason을 사용하며, host policy가 고위험 capability에 대해 hard deny를
요구할 때만 decision `DENY`와 같은 reason을 사용한다. unsupported 환경을 제한 실행으로 격리한
경우는 `QUARANTINE`과 `QUARANTINE_UNSUPPORTED`를 사용한다. 세부 bounded reason code와 evidence
gap은 이 primary reason 아래에 별도로 보존한다.

## 4. 목표 분석 파이프라인

```text
0. Analysis Request / Target Validation
   ↓
1. Exact Snapshot Capture & Read-only Quarantine
   ↓
2. Orchestrator Initialization
   - objective / guidance / budget / artifact state
   ↓
3. Analysis Agent: Integrated Recon & Investigation
   - repository purpose / language / framework / build understanding
   - whole-repository free read/search within the analyzable snapshot
   - entrypoint / asset / attacker / trust-boundary discovery
   - source / guard / sink investigation
   - tool selection and evidence request
   - vulnerability hypothesis generation
   ↓
4. Critique Agent
   - reachability / attacker control / guard / impact review
   - SUPPORTED / REJECTED / NEEDS_REFINEMENT / SUPPORTED_OBSERVATION
   ↓
5. Orchestrator Routing
   - NEEDS_REFINEMENT or evidence recheck → bounded next round
   - terminal disposition → Evidence Verifier
   ↓
6. Deterministic Evidence Verification
   - path / line / symbol / snippet / content hash
   - snapshot / tool receipt / provenance binding
   - invalid reference → bounded Analysis refinement → Critique → verification
   - exhausted reference gap → INCONCLUSIVE
   ↓
7. Terminal Result Normalization & Semantic Deduplication
   - RiskHypothesis / SupportedObservation / RejectedFinding / InconclusiveFinding
   ↓
8. StageIResult
   - hypotheses / observations / rejected / inconclusive
   - analyzed surfaces / exploration coverage / evidence gaps
   ↓
9. Downstream Admission Policy
   ↓
10. Decision / Optional Capability Grant
   ↓
11. Optional Stage II Prove
    - 별도 승인과 강한 sandbox가 있을 때만 실행
```

핵심 Analysis lifecycle은 다음처럼 축약한다.

```text
Target Validation
→ Orchestrator
→ recon (표면·신뢰경계·유형 판단, 담당 Analysis 배치)
→ Analysis (Explore + Hypothesize)
↔ Critique
→ Orchestrator
→ Evidence Verification
↳ invalid reference: bounded Analysis ↔ Critique refinement
→ RiskHypothesis
→ StageIResult
```

recon은 읽기 scope를 고정하는 단계가 아니다. recon은 어떤 표면을 어떤 담당이 먼저 볼지를 정하고, 호스트 file·구조
인벤토리는 완결성 대조의 기준이다. 위협 가정과 취약점 가설은 배치된 Analysis Agent가 실제 저장소를 읽으며 만든다.

## 5. 일관된 분석 단위: Security Evidence Graph

모든 취약점을 하나의 선형 문장에 억지로 맞추지 않는다. 대신 다음 typed node와 edge를 가진
Evidence Graph를 공통 표현으로 사용한다.

### 5.1 공통 node와 edge

현재 Security Evidence Graph v1의 node kind는 정확히 다음 9개다.

- `Entrypoint`: HTTP route, CLI, import, plugin, install hook, parser 등
- `ExecutionCondition`: configuration, platform, feature flag, privilege, version 조건
- `InputSource`: 사용자 입력, network, file, environment, IPC, dependency data
- `TrustBoundary`: process, privilege, tenant, sandbox, credential 또는 network 경계
- `SensitiveOperation`: command execution, filesystem write, outbound network, native load 등
- `SecurityControl`: validation, authorization, escaping, allowlist, sandbox
- `DependencyCVE`: component, version range, advisory와 vulnerable symbol
- `PatchSignal`: 보안 commit, 수정 전후 invariant와 regression test
- `CodeEvidence`: exact snapshot의 path, line, symbol과 content hash

edge kind는 정확히 다음 2개다.

- `CALL`: 함수·메서드·module 간 호출 관계
- `DATAFLOW`: 값의 정의, 변환, sanitize와 sink 전달 관계

Graph v1은 모든 node·edge에 `scope_id`를 요구한다. 새 lifecycle은 사전 read allowlist인
`AuditScope`를 제거하므로 이 필드를 그대로 다른 의미로 재사용하지 않는다. 목표 Graph v2는
모든 node·edge에 `analysis_mission_id`를 필수로 결합하고, 사후 surface 분류가 필요한 경우에만
canonical `surface_id`를 추가한다. `surface_id`는 read 권한이 아니며 Analysis가 이미 탐색한
evidence를 묶는 좌표다. 기존 v1 graph는 저장·조회 호환성을 유지하고, v1 `scope_id`를 v2
mission이나 surface로 암묵 변환하지 않는다. v1→v2 변환은 target·snapshot·scope provenance를
검증하는 explicit migration에서만 수행한다.

### 5.2 runtime 취약점의 기본 증명 사슬

```text
실행 진입점
→ 실행 조건
→ 호출 흐름
→ 외부 입력과 attacker control
→ 신뢰 경계 통과
→ 민감 동작
→ guard/sanitizer 검토
→ 위험 신호와 exact code evidence
```

이 사슬은 목표 불변조건이지만 현재 코드 전반에 완전히 구현된 것은 아니다. 또한 취약점
종류에 따라 표현이 달라진다.

- install-time 위험: install hook 자체가 entrypoint다.
- dependency CVE: provenance·version·vulnerable symbol을 확인한 뒤 runtime reachability를 본다.
- insecure configuration: 민감 sink보다 unsafe default와 control 비활성화가 핵심일 수 있다.
- authorization flaw: 존재하는 sink보다 필수 check의 부재가 핵심 evidence일 수 있다.

### 5.3 finding maturity

runtime finding을 `SUPPORTED`로 올리려면 최소한 다음을 확인한다.

- entrypoint와 실행 조건
- target snapshot 안의 도달 가능성
- 외부 입력 또는 공격자 통제성
- trust-boundary crossing
- sensitive operation 또는 깨진 security invariant
- guard·sanitizer·authorization 검토
- exact snapshot에 결합된 코드·도구 evidence

일부가 없으면 `NEEDS_REFINEMENT`, `SUPPORTED_OBSERVATION` 또는 coverage `INCOMPLETE`로
남긴다. runtime call/dataflow는 `HOST_VALIDATED | ADAPTER_PROVEN` derivation이어야 하며,
`MODEL_PROPOSED` edge만으로는 최대 `SUPPORTED_OBSERVATION`이다. runtime 이외 profile은 해당
profile의 frozen obligation과 trusted evidence derivation을 충족해야 한다. LLM의 자신감
점수만으로 maturity를 올리지 않는다.

### 5.4 mission·surface coverage 계약

자유롭게 읽을 수 있다는 사실은 실제로 분석했다는 뜻이 아니다. 새 lifecycle은 coverage를
하나의 비율로 합치지 않고 다음 네 계층으로 분리한다.

1. **Inventory coverage**: exact snapshot의 모든 entry가 server-owned classifier에 의해
   `readable_text | binary_metadata_only | explicit_exclusion | unreadable` 중 하나로 분류되고,
   size·hash·generated/vendor/minified/install/native tag와 exclusion reason이 기록됐는지 나타낸다.
2. **Exploration coverage**: Analysis가 실제로 tree/search/read한 path·byte·query와 host inventory
   surface candidate를 얼마나 조사했는지 나타낸다. 단순 file-open 비율과 semantic surface
   조사를 별도 counter로 유지한다.
3. **Tool coverage**: parse, symbol/type, call, dataflow, dependency/CVE와 patch/history dimension마다
   exact mission·surface에 결합된 trusted producer receipt와 exhaustive claim이 있는지 나타낸다.
4. **Evidence-obligation coverage**: 후보별 profile이 요구하는 entrypoint, execution condition,
   attacker control, boundary, sink, guard와 exact evidence obligation이 충족됐는지 나타낸다.

각 계층과 하위 dimension은 `complete | partial | unknown`을 독립적으로 가진다. `complete`는
server-owned inventory reconciliation 또는 `HOST_VALIDATED | ADAPTER_PROVEN` exhaustive claim처럼
결정론적으로 확인 가능한 경우에만 허용한다. Analysis의 자기 보고, 모델이 제안한 graph edge,
file-open 횟수만으로는 어떤 semantic dimension도 `complete`가 될 수 없고 최대 `partial`이다.

exploration `complete`는 Agent가 선언하는 값이 아니라 State Policy가 다음 조건을 모두 확인해
계산하는 파생값이다.

1. server-owned inventory가 만든 모든 surface candidate가 정확히 하나 이상의 canonical
   `AnalyzedSurface`에 귀속된다.
2. 각 surface에 versioned profile의 required exploration task와 evidence obligation이 고정돼 있다.
3. required task마다 bounded exploration receipt가 있고, obligation은 trusted evidence로
   `verified supported | verified rejected | verified not-applicable` 중 하나로 종결된다.
4. capability 관련 explicit exclusion, unreadable entry, unresolved candidate 또는 open gap이 없다.
5. reconciliation이 inventory candidate→surface와 surface→evidence 양방향에서 일치한다.

따라서 의미 선택은 Analysis가 수행하지만 completeness 권위는 갖지 않는다. Analysis가 후보를
빠뜨리거나 파일을 많이 열었다고 주장해도 위 조건을 통과하지 못하면 `partial | unknown`이다.
반대로 모든 server-owned candidate와 profile obligation이 trusted terminal evidence로 종결되면
Agent 중심 탐색도 결정론적으로 exploration `complete`에 도달할 수 있다.
이 `complete`는 versioned inventory classifier, profile과 qualification matrix가 선언한 지원
범위에 대한 완결성이지 저장소에 미발견 취약점이 없다는 보편적 안전 증명이 아니다.

Analysis는 탐색한 결과를 optional `AnalyzedSurface`로 분류하지만 누락 판정 권위는 갖지 않는다.
State Policy는 server-owned inventory가 만든 entry/build/install/dependency/native/sensitive-operation
candidate 각각이 정확히 하나 이상의 `AnalyzedSurface`에 귀속되거나 closed exclusion/gap reason을
갖는지 양방향 reconciliation한다. 귀속되지 않은 inventory candidate는 Analysis가 보고하지
않았더라도 mission exploration coverage를 낮춘다.

surface coverage는 해당 `surface_id`에 결합된 exploration, tool과 obligation coverage의 weakest
값이다. mission coverage는 inventory coverage와 모든 required surface coverage 및 mission-level
tool dimension의 weakest 값이다. optional surface를 생략해 mission 결과를 높일 수 없으며,
동일 evidence를 여러 surface에 중복 귀속해 coverage를 높일 수도 없다.

Downstream Admission Policy는 terminal `StageIResult`의 coverage vector 전체를 입력으로 받는다.
가설이 0개여도 이 vector와 terminal collections를 근거로 policy를 실행한다. 요청 capability와 관련된
inventory, exploration, tool 또는 obligation dimension이 `partial | unknown`이면
`ALLOW_SANDBOXED | ALLOW_WITH_CAPABILITIES`를 발급하지 않고 `INSUFFICIENT_EVIDENCE` 또는 더
제한적인 `QUARANTINE | DENY`로 결정한다. 요청 capability와 무관하다고 policy manifest가 미리
선언한 dimension만 제외할 수 있으며, Agent나 run 결과가 그 관련성을 사후 변경할 수 없다.
coverage aggregate만 같다는 이유로 서로 다른 gap을 같은 권한 결정으로 취급하지 않는다.

## 6. 공격 표면 탐지 전략

### 6.1 현재 구현

현재 broker v1 inventory는 Python과 JavaScript/TypeScript 텍스트를 bounded line-regex로
검사해 다음 후보를 수집한다.

- dynamic evaluation
- process spawn
- outbound network
- filesystem write/remove
- environment·credential read
- native code load
- package lifecycle/install hook
- 일부 entry boundary

이 방식은 빠르고 설명 가능하지만 **호출 가능성, 데이터 흐름과 exploitability를 증명하지
못한다**. 따라서 현재 결과는 공격 표면 후보이지 완성된 취약점 분석이 아니다.

### 6.2 목표 구조

- target validation은 exact snapshot과 analyzable file inventory만 제공한다.
- Analysis Agent가 inventory와 자유로운 read/search를 이용해 언어·framework·entrypoint와
  공격 표면을 의미적으로 해석한다.
- Analysis Agent는 탐색 중 필요성을 발견한 시점에 AST/LSP/CPG, taint/dataflow,
  dependency/CVE 또는 Git patch 도구를 선택한다.
- 정밀 도구가 없는 언어도 Analysis의 범용 read/search 탐색은 계속하되 해당 evidence
  dimension의 coverage를 `partial` 또는 `unknown`으로 남긴다.
- Critique가 reachability, attacker control, guard와 impact를 독립적으로 재검토한다.
- Evidence Verifier가 최종 인용과 tool receipt를 snapshot에 결합하고 coverage를 집계한다.

LLM에게 repository archive를 한 번에 prompt로 넣지는 않는다. Co-RedTeam과 같이 경로와
도구를 제공해 Agent가 필요한 파일을 선택적으로 읽게 하되, OpenCheck는 target identity와
최종 evidence reference를 결정론적으로 검증한다.

## 7. 도구 전략

### 7.1 도구를 OpenCheck 안에 전부 복사하지 않는다

오픈소스 도구는 pinned external tool pack으로 사용한다. OpenCheck가 직접 소유할 것은 다음
경계다.

- tool registry와 version/config pin
- compatibility와 capability 선언
- bounded harness 실행
- JSON/SARIF 등 출력 정규화
- snapshot·analysis mission·receipt binding
- coverage와 failure taxonomy
- policy input으로의 안전한 변환

### 7.2 Analysis 주도 도구 선택과 선택적 언어 adapter

OpenCheck의 Tool Registry는 특정 언어 목록을 제품 경계로 고정하지 않는다. Phase F static planner가 먼저 만드는
것은 bounded executable intent catalog이지 model 대신 tool을 선택·실행하는 두 번째 planner가 아니다. Repository
Tool Harness는 기본 file tree, search, bounded file read와 manifest 조회를 항상 제공한다.
Analysis Agent는 의미적 Recon과 조사 과정에서 필요한 추가 도구를 registry에서 직접
선택한다. Orchestrator가 분석 전에 완전한 tool plan을 만들거나 모든 scanner를 일괄
실행하지 않는다.

1. `Tree-sitter`: 여러 언어의 syntax tree와 symbol 후보를 만드는 공통 parser 계층
2. `OSV-Scanner` + frozen local OSV database: ecosystem별 dependency/CVE 후보
3. `Semgrep OSS`: 지원 언어의 pattern과 일부 dataflow 분석
4. local Git history와 patch matcher: 언어와 무관한 변경·보안 수정 신호
5. 언어별 compiler/LSP/AST adapter: type, symbol, call reference와 framework semantics
6. 필요할 때 `Joern` 같은 CPG/dataflow 도구
7. `Syft`/`Grype`는 SBOM·교차 확인 용도로 선택적 사용

언어별 adapter는 Python AST나 TypeScript compiler에 한정하지 않는다. Java/Kotlin, Go,
Rust, C/C++, .NET, Ruby, PHP와 그 밖의 생태계도 동일한 adapter 계약으로 등록할 수 있어야
한다. 다만 adapter가 없는 언어를 LLM이 읽을 수 있다는 이유만으로 `complete` coverage로
표시하지 않는다. 범용 LLM 탐색은 계속 수행할 수 있지만 symbol·type·call/dataflow 증거가
없으면 해당 evidence dimension을 `partial` 또는 `unknown`으로 보존한다.

각 tool call은 registry ID, version, config, target snapshot, budget과 role에 결합된 요청으로
Harness가 검증한다. Agent의 선택은 실행 요청일 뿐 권한 확대가 아니다. 같은 목적의 scanner를
처음부터 전부 병렬 실행하지 않고, 현재 가설의 evidence obligation이나 coverage gap이
필요성을 보일 때만 추가한다.

## 8. CVE와 Git security patch 분석

### 8.1 CVE/advisory 데이터

- 1차 데이터는 offline으로 고정한 OSV snapshot을 사용한다.
- trusted updater가 ecosystem별 또는 전체 DB를 내려받아 schema와 hash를 검증한다.
- 분석 worker는 frozen DB만 읽고 임의 network를 사용하지 않는다.
- NVD는 CVSS·CWE·CPE 보강에 사용할 수 있지만 PyPI/npm의 1차 matcher로 삼지 않는다.

dependency/version 일치는 finding이 아니라 `DependencyCVE` 후보다. vulnerable symbol의 존재,
fork/backport와 실제 reachability를 추가로 확인해야 한다.

### 8.2 Git patch 기반 분석

- local history에서 security-related commit·diff·test signal을 bounded하게 색인한다.
- 패치를 단순 keyword가 아니라 변경된 guard, invariant, call/dataflow와 regression test로
  구조화한다.
- 대상 branch에 fix가 있는지, 일부만 backport되었는지, 동일 취약 패턴이 다른 경로에 남아
  있는지를 분석한다.
- patch description은 비신뢰 입력이며 코드 diff가 권위 evidence다.

## 9. 취약점 분석 프로필

프로필은 Agent를 별도 프로세스로 대량 생성하는 기능이 아니다. 특정 취약점 분야에서
요구되는 분석 절차를 버전 고정한 정책 묶음이다.

```text
Analysis Profile
├─ 적용 조건
├─ 필수 threat-model 질문
├─ 필요한 graph/evidence node
├─ 허용·필수 도구
├─ Critique 반박 질문
├─ coverage 완료 조건
└─ failure / fallback 규칙
```

프로필의 목적은 LLM의 자유 탐색을 없애는 것이 아니라, 탐색 결과가 최소 증거 기준을
건너뛰지 못하게 하는 것이다.

초기에는 방대한 프로필 catalog를 만들지 않는다.

1. 범용 Threat Discovery profile 하나
2. 5~6개의 evidence-obligation template
3. 공통 Critique procedure
4. 다언어 benchmark matrix에서 약한 분야가 확인될 때 specialized profile 추가

Analysis Agent는 탐색 중 확인한 저장소 특성과 가설에 따라 server-owned catalog의 profile을
요청할 수 있다. Orchestrator는 해당 요청을 budget과 lifecycle에 맞게 route하지만, 어느
Agent도 실행 중 새 프로필이나 권한을 자유롭게 발명할 수 없다.

## 10. 현재 구현과 목표의 차이

| 영역 | 현재 상태 | 목표 상태 |
| --- | --- | --- |
| exact local snapshot | 구현 | 유지·서비스 admission과 결합 |
| read-only quarantine | 구현 | source acquisition adapter와 결합 |
| Repository Recon | 별도 결정론적 단계가 RepositoryMap을 생성 | 기계적 inventory는 호스트(완결성 기준); 의미적 recon 에이전트가 표면·유형을 판단해 담당 Analysis를 배치 |
| AuditScope | Analysis 이전에 included path와 context를 고정 | read allowlist 역할 제거; 필요하면 사후 `AnalyzedSurface`로 대체 |
| Analysis read 권한 | scope·pack에 결합되어 scope 밖 path 거부 | exact analyzable snapshot 전체를 budget 안에서 자유롭게 read/search |
| scope expansion | `ScopeExpansionCandidate`와 revision policy 존재 | 제거; 전체 repository 탐색 기록과 budget으로 대체 |
| Orchestrator | Pipeline과 I-10 model harness가 scope·round를 조정 | Analysis/Critique routing, feedback, refinement·종료 요청에 집중 |
| Analysis Agent | bounded Pass A/B/C와 scope 안 가설 생성 | Recon·stack 이해·공격 표면 선정·도구 선택·가설 생성을 통합 |
| Python/JS/TS inventory | regex 기반 구현 | 탐색용 file facts로 유지하고 선택적 AST/LSP evidence로 보강 |
| entrypoint 추출 | Recon heuristic이 일부 선정 | 호스트 구조 인벤토리가 후보를 전수로 깔고, recon·Analysis가 의미를 판단 |
| execution condition | 거의 없음 | typed condition node와 evidence |
| Repository Map | Analysis 전 scope 선정의 핵심 입력 | Analysis 탐색을 돕는 비권위 inventory artifact로 축소 |
| call graph | 미구현 | 언어별 builder + normalized graph |
| dataflow/taint | 미구현 | Analysis가 가설에 따라 demand-driven 실행 |
| threat context | scope 선정 전 별도 builder가 생성 | Analysis가 semantic Recon 중 가설과 함께 생성 |
| trust boundary | prompt/context 수준의 부분 표현 | Analysis가 생성하고 typed graph evidence로 보강 |
| sensitive operation | regex 후보 구현 | symbol/dataflow 결합 |
| local Git history | 기존 Stage I에 구현 | patch semantic matcher 보강 |
| offline CVE DB | 미구현 | frozen OSV snapshot과 provenance |
| tool selection | 고정 evidence operation과 사전 scope policy 중심 | Analysis가 registry에서 필요 시 선택; Harness가 실행 권한·예산 검증 |
| independent Critique | Stage I 역할 구조 존재 | graph/evidence obligation과 결합 |
| evidence verification | resolver와 scope-bound gateway에 분산 | terminal 후보의 path·line·snippet·hash를 확인하는 명시적 Verifier |
| coverage aggregation | Stage I/broker에 분산 구현 | 탐색 기록·도구·graph·evidence coverage 통합 |
| admission policy | advisory·fail-closed 구현 | service context와 결합 |
| capability grant | strict 계약·registry 구현 | 실제 mediator 전까지 비활성 |
| MCP/service adapter | 미구현 | 별도 승인 개발 단위 |
| package execution | 금지 | Stage II 별도 sandbox 승인 시만 가능 |

현재 코드는 아직 `Repository Recon → AuditScope → scoped Analysis → Critic` 구조다. 이 문서의
`Analysis(Recon + Explore + Hypothesize)` 목표가 구현되었다고 말하면 안 된다. 현재 강점은
snapshot·evidence·coverage·policy 경계이며, 가장 큰 구조 변경은 사전 scope 중심 제어를
전체 저장소를 자유롭게 탐색하는 통합 Analysis lifecycle로 바꾸는 것이다.

## 11. Phase별 구현 순서

각 Phase의 상세 책임·입출력·보안·오류·테스트·완료 Gate는
OSS Analysis Lifecycle 단계별 명세에
분리한다. 실행 가능한 세부 계획은 선행 Phase checkpoint 후 해당 Phase에 대해 작성한다.

VulnPy는 Python 경로의 초기 회귀 fixture 중 하나일 뿐 제품 아키텍처나 도구 선택의 기준이
아니다. 평가 대상은 언어, build system, application 형태와 취약점 유형이 다른 공개 OSS
fixture matrix로 구성한다. 알려진 정답은 분석 도중 모델에 제공하지 않고 평가 oracle로만
사용한다.

최소 benchmark 축은 다음을 포함한다.

- 언어: Python, JavaScript/TypeScript, Java/Kotlin, Go, Rust, C/C++, .NET 등
- 형태: library, CLI, web service, desktop/thick client, plugin, build/install tool
- 공격 표면: parser, network, filesystem, process, credential, native/FFI, dependency lifecycle
- 취약점 근거: 알려진 CVE, security patch, synthetic fixture, 알려지지 않은 변형 가설
- 분석 가능성: fully supported, partially supported, unsupported toolchain

fixture별 반복 횟수, recall·false-positive 허용치, 최대 token·tool call·latency와 gate 통과
기준은 실행 전에 versioned benchmark manifest에 고정한다. 결과를 본 뒤 기준을 완화하거나
fixture를 제외할 수 없다.

### Phase A — 목표 계약과 상태 모델 전환

- 기존 scope pipeline의 fixture별 recall, false-positive, token·tool call, coverage와 latency
  baseline을 동일 모델·prompt·budget 조건으로 먼저 고정
- versioned benchmark manifest와 Phase C/D/E/F의 중간 품질 gate·중단 조건 고정
- 기존 `AuditScope` read allowlist와 `ScopeExpansionCandidate` 제거 범위 확정
- `AnalysisMission`, exploration budget·trace, `AnalyzedSurface`와 integrated Analysis output 계약
- Orchestrator·Analysis·Critique·Evidence Verifier의 입력·출력과 authority 재정의
- Orchestrator closed action과 verifier failure→refinement→inconclusive transition 고정
- Graph v2 `analysis_mission_id`·optional `surface_id`와 v1 `scope_id` migration 계약
- 기존 Stage I 결과와 저장 artifact의 migration/compatibility 정책
- 통합 명세와 현재 구현 상태 문서를 이 결정에 맞춰 개정

### Phase B — whole-repository Repository Tool Harness

- exact snapshot 전체의 bounded file tree, text search와 file read
- 모든 entry의 `READABLE_TEXT | BINARY_METADATA_ONLY | EXPLICITLY_EXCLUDED | UNREADABLE`
  분류와 exact reason 기록
- generated/vendor/minified/install/embedded text의 기본 탐색 허용과 provenance tag 보존
- binary metadata·hash·bounded strings/symbol extraction, user exclusion의 public coverage gap
- symlink escape, snapshot 밖 path, host secret, write·network 거부
- repository·tool output을 비신뢰 data block으로 격리하고 prompt instruction 승격 거부
- host secret은 차단하고 repository-contained credential-like evidence는 bounded·redacted 처리
- path·byte·call·token usage와 tool receipt 기록
- scope ID가 아니라 target identity와 mission budget에 결합된 tool request
- 기존 scope 밖 read 거부 테스트를 새 repository-boundary 테스트로 교체
- 임의 target process와 pinned analyzer process 권한을 분리하는 sandbox·receipt 계약

### Phase C — integrated Analysis lifecycle

- recon 에이전트가 표면·신뢰경계·유형을 판단해 담당 Analysis를 배치하고, Analysis가 탐색과 hypothesis를 수행
- analysis phase 내부의 `RECON → INVESTIGATE → COMPILE_EVIDENCE` checkpoint
- 전체 저장소를 자유롭게 탐색하되 탐색 경로와 coverage gap을 typed artifact로 보존
- 사전 ThreatContext 대신 Analysis가 자산·공격자·trust boundary를 결과에 포함
- 기본 repository tools만으로 artifact lifecycle과 exploration trace가 end-to-end 동작

Phase C의 end-to-end는 분석 품질 완료를 뜻하지 않는다. trusted call/dataflow producer와
profile-specific evidence obligation이 아직 없으므로 신규 runtime 후보는 최대
`SUPPORTED_OBSERVATION` 또는 `INCONCLUSIVE`다. `SUPPORTED`와 새 `RiskHypothesis` 생성은
Phase E Verifier와 Phase F의 최소 trusted producer가 해당 profile obligation을 충족한 뒤에만
허용한다.

#### Phase C 품질 Gate

- Phase A의 동일 fixture·모델·prompt·budget baseline과 whole-repository Analysis를 비교
- attack-surface 및 known-vulnerability candidate recall이 사전 허용 범위보다 퇴행하면 Phase D 금지
- 허용 범위는 Phase A manifest의 고정 값만 사용하고 실패 fixture를 사후 제외하지 않음
- token·tool call·latency와 실제 read/search coverage를 비교하고 budget 초과 시 구조 재조정
- repository prompt injection fixture에서 objective·authority·budget drift 0
- unsupported area를 `partial | unknown`으로 남기는 정직성 검증

### Phase D — Orchestrator·Critique loop

- Orchestrator의 Analysis/Critique scheduling과 typed feedback routing
- 독립 Critique context와 공격적 Analysis priming 격리
- bounded `NEEDS_REFINEMENT`·evidence recheck·terminal transition
- State Policy의 round·budget·artifact lineage 강제
- Critique 전에 canonical candidate identity가 같은 exact duplicate만 제거
- closed candidate disposition; 의미가 유사한 후보를 합치는 semantic dedup은 Verifier 이후로 보류

#### Phase D 품질 Gate

- deterministic fallback 대비 Agent Orchestrator의 candidate 우선순위·budget 배분 이익 측정
- Agent Orchestrator가 recall 또는 cost를 개선하지 못하면 deterministic routing으로 축소
- Critique 전후 false-positive, supported-candidate retention과 refinement 성공률 비교
- Analysis prompt를 Critique에 직접 전달하지 않는 context 격리와 malformed action fail-closed 검증

### Phase E — Evidence Verifier·terminal StageIResult

- terminal 후보의 path·line·symbol·snippet·content hash 재검증
- target snapshot·tool receipt·provenance 결합
- invalid reference를 rejection으로 과장하지 않고 typed evidence gap으로 반환
- invalid reference의 bounded Analysis→Critique→Verifier 재진입과 exhausted `INCONCLUSIVE`
- disposition별 `RiskHypothesis | SupportedObservation | RejectedFinding | InconclusiveFinding`
  정규화와 terminal StageIResult coverage aggregation
- verified candidate 사이에서만 semantic dedup을 수행하고 모든 source finding provenance 보존
- 기존 host-authoritative evidence 기능 중 필요한 부분만 단순 경계로 재사용

#### Phase E 품질·무결성 Gate

- 잘못된 path·line·snippet·hash와 stale tool receipt의 `RiskHypothesis` 승격 0
- Verifier refinement 성공·소진·`INCONCLUSIVE` 전이와 call/token accounting 정확성
- 같은 의미의 verified candidate dedup 후에도 모든 source finding provenance 보존
- observation·rejected·inconclusive의 `RiskHypothesis` 오승격 0과 빈 hypotheses 결과 검증
- terminal StageIResult의 confirmed-risk와 insufficient-evidence policy reason 분리 검증
- Phase C/D fixture에서 StageIResult recall, false-positive와 coverage vector 비교

### Phase F — 선택적 정밀 evidence tools

- Tool Registry와 Analysis 주도 tool request 계약
- Tree-sitter/Semgrep과 언어별 AST·LSP adapter
- demand-driven call graph와 taint/dataflow
- OSV-Scanner + frozen OSV DB
- Git patch semantic evidence
- 도구 부재·실패를 `partial/unknown` coverage로 보존
- analyzer sandbox에서 repository code 실행 기능이 꺼진 pinned executable만 허용

정밀 도구는 integrated Analysis가 기본 repository tools만으로 작동한 뒤 추가한다. 도구
platform을 먼저 크게 만드는 순서로 되돌아가지 않는다.

최소 한 개의 trusted call/dataflow producer를 먼저 연결해 runtime profile의
`SUPPORTED` maturity를 개방한다. 이후 도구는 하나씩 추가하며, 각 adapter가 제공하지 않는
dimension을 complete로 표시하지 않는다. insecure configuration, authorization absence,
dependency advisory처럼 call/dataflow가 항상 핵심이 아닌 profile도 해당 profile의 frozen
evidence obligation을 충족해야만 `SUPPORTED`가 된다.

#### Phase F 증분 Gate

- adapter 추가 전후 언어·취약점 유형별 recall, false-positive, cost와 coverage delta 측정
- 증분 근거가 없는 scanner는 기본 tool plan에 편입하지 않음
- adapter failure·unsupported language가 baseline Analysis를 막지 않고 coverage만 낮추는지 검증
- OSV·patch 후보와 runtime exploitability를 분리해 candidate-only 결과의 과승격 0
- analyzer가 plugin·build hook·annotation processor·repository executable을 호출하려는 fixture에서
  process execution 0과 typed adapter failure 검증

### Phase G — qualification·회귀 확장

- Phase C/D/E/F gate 결과를 누적하고 각 gate 통과 전 다음 phase 완료를 선언하지 않음
- 언어·application 형태별 known-vulnerability recall
- VulnPy를 포함한 개별 fixture의 regression 안정성
- unsupported/unknown의 정직성
- false-positive rejection quality
- entrypoint-to-sink evidence completeness
- tool failure와 partial coverage 처리
- 고정 모델·prompt·budget 조건의 반복 안정성
- 지원한다고 주장할 언어·framework·profile 조합만 explicit qualification matrix에 등록

### Phase H — service/MCP와 downstream admission

- authorized repository acquisition
- tenant/repository binding
- MCP read-only analysis interface
- result projection과 audit
- StageIResult 기반 downstream admission policy
- 실제 capability mediator는 별도 설계·승인 후 구현

## 12. 성공 기준

다음 조건이 충족된 언어·framework 범위에서만 “공개 OSS 저장소를 분석할 수 있다”고
주장한다.

- exact snapshot과 모든 evidence가 동일 identity에 결합된다.
- Graph v2 evidence가 `analysis_mission_id`와 optional `surface_id`에 결합되고 v1 `scope_id`를
  암묵적으로 재해석하지 않는다.
- Analysis Agent가 사전 path scope 없이 exact analyzable snapshot 전체를 검색·읽을 수 있다.
- repository·tool content의 지시가 objective, role, budget, tool authority 또는 policy를
  변경하지 못한다.
- semantic Recon, 공격 표면 선정과 가설 생성이 하나의 Analysis lifecycle에서 수행된다.
- 탐색한 경로와 확인하지 못한 영역이 exploration trace와 coverage gap으로 남는다.
- snapshot의 모든 entry가 access class와 reason을 가지며 inventory 누락은 성공으로 처리되지 않는다.
- mission·surface coverage가 inventory, exploration, tool, evidence-obligation vector의 weakest
  값으로 계산되고 Agent 자기 보고나 중복 evidence로 높아지지 않는다.
- 모든 inventory surface와 profile obligation이 trusted terminal evidence로 종결되면 exploration
  coverage가 결정론적으로 `complete`에 도달한다.
- 요청 capability에 필요한 coverage가 `partial | unknown`이면 어떤 ALLOW 결정도 발급되지 않는다.
- entrypoint·call/dataflow·trust boundary·sensitive operation을 typed graph로 표현한다.
- Orchestrator는 Analysis/Critique를 조정하지만 위협 모델이나 finding을 대신 만들지 않는다.
- Analysis가 선택한 catalog 밖 도구나 권한은 Harness가 거부한다.
- Agent·target의 임의 process는 실행되지 않고 pinned analyzer만 격리된 read-only sandbox에서
  실행된다.
- CVE match와 patch signal이 provenance 및 runtime reachability와 구분된다.
- Critique의 제거·보류 사유가 구조화되어 남는다.
- 최종 finding의 path·line·snippet·content hash가 Evidence Verifier를 통과한다.
- terminal disposition은 서로 다른 네 result collection으로 정규화되며 observation·rejection·
  inconclusive가 `RiskHypothesis`로 승격되지 않는다.
- hypotheses가 비어 있어도 terminal StageIResult가 policy에 입력되며 confirmed risk와 evidence
  insufficiency가 서로 다른 public reason으로 남는다.
- Evidence Verifier 실패는 bounded refinement 후에도 해결되지 않으면 `INCONCLUSIVE`로 남고
  `RiskHypothesis`로 승격되지 않는다.
- 미지원 언어·framework·도구 실패는 coverage를 낮추고 성공으로 숨기지 않는다.
- known-vulnerability benchmark에서 recall과 false-positive를 반복 측정한다.
- Agent가 finding을 누락하거나 evidence를 잘못 인용해도 snapshot·receipt·coverage·policy를
  우회할 수 없다.
- package 실행 없이 Stage I read-only 분석이 완료된다.
- 동적 재현이 필요하면 별도 승인된 Stage II sandbox로 넘긴다.

## 13. 명시적 비목표와 보류 사항

- 모든 언어를 처음부터 같은 깊이로 지원하지 않는다.
- LLM confidence를 admission authority로 사용하지 않는다.
- CVE scanner 결과만으로 취약점을 확정하지 않는다.
- Agent가 임의 shell·network·package install을 수행하게 하지 않는다.
- Repository Tool Harness나 Evidence Verifier가 Critique를 대신해 취약점 의미를 재판정하지
  않는다.
- deterministic Recon이 사전 `AuditScope`를 정해 Analysis의 read path를 제한하지 않는다.
- 100개 이상의 전문 Agent를 먼저 만드는 규모 확장을 하지 않는다.
- MCP adapter, remote Git acquisition, multi-tenant RBAC, actual capability mediation과 Stage II
  execution은 각각 별도 보안 경계와 승인이 필요한 개발 단위로 남긴다.

## 14. 한 문장 결론

OpenCheck는 **Orchestrator가 lifecycle을 조정하고 Analysis Agent가 의미적 Recon부터 전체
저장소 자유 탐색·공격 표면 선정·가설 생성을 통합 수행하며, 독립 Critique와 결정론적
Evidence Verifier를 거쳐 exact snapshot에 결합된 `RiskHypothesis`를 만드는 read-only OSS
분석 시스템**을 우선 구현하고, 그 결과를 downstream admission·최소 권한 정책의 입력으로
사용한다.
