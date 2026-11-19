# Provenance Type System — 증거 등급 enum과 발급 권한 계약

## 1. 문서 지위

| 항목 | 값 |
| --- | --- |
| 개발 단위 | `Provenance Type System` (설계 백로그 v1 §2 설계 ①, 기반·최우선) |
| 위험도 | HIGH (신규 public 계약, 권한 경계) |
| 상태 | `owner-RESOLVED` (결정잠금 2026-11-13 §1: **B4=옵션 A**, **B1·B2=DEFERRED 유지**, **B3=`Provenance\|None`**) — Codex 재리뷰·구현 대기 |
| 작업 기록 | [provenance-type-system](../../development/work-items/provenance-type-system.md) |
| 선행/후행 | 선행 없음. 후행: ② confirmation_oracle, ③ Stage II schema, ④ 위협모델 (모두 이 enum을 소비) |
| 분류 근거 | amend 대상 없음: 기존 Security Evidence Graph Core는 노드/엣지 *kind*와 `derivation`(§4.2)을 소유하고, 등급×발급권한 계약은 그 범위 밖의 독립 계약이다. 그래서 신규 unit이다. |

## 2. 목적

그래프 사실의 **증거 등급(epistemic grade)** 을 단일 `Provenance` enum으로 정식화하고, 등급마다 **누가 발급할 수 있는지**를
코드로 못박아 "agent ≠ evidence"와 "`CONFIRMED`는 오라클만"을 타입 수준에서 강제한다.
이 unit은 **새 축을 도입하는 기반 계약**이며, 기존 persisted 어휘를 다시 쓰지 않는다(§6).

## 3. 범위

### 3.1 포함
- `Provenance` enum 4등급, `ProvenanceIssuer` enum, `PROVENANCE_AUTHORITY` 불변 매핑, 발급 검증 함수와 `ProvenanceStamp` 모델.
- 비권한 주체 발급 거부 계약과 fail-closed 오류 코드.
- 현재 코드의 provenance류 어휘 전수 분류(§5)와 마이그레이션 정책(§9).
- enum의 WI-06 이전/이후 위치와 재-export 쉼 전략(§6.2).

### 3.2 제외
- `confirmation_oracle` 구현/계약(설계 ②), Stage II 스키마(③), per-class recipe(④), Joern 투영(⑤), md 경계(⑥).
- 기존 persisted 필드(SQLite CHECK, 해시된 계약)의 값 변경. 노드 **kind** 축(`CODE_EVIDENCE` 등) 변경.
- 등급 간 신뢰 순서/병합 규칙("least trusted" 등)의 신규 정의 — enum 선언 순서는 신뢰 순서가 아니다.
- 기존 생산자(Graft, evidence_verifier, broker)에 등급 부여 연결(wiring). 후속 unit이 한다.
- import-linter 도입(저장소에 없는 신규 의존성). 경계 테스트는 AST 기반 pytest로 한다.

## 4. 현재 → 목표 gap

| 항목 | 현재(코드 확인) | 목표 |
| --- | --- | --- |
| 단일 등급 enum | 없음. 백로그가 전제한 `"agent_proposed"`/`"confirmed"`/`AGENT_PROPOSED` 소문자·대문자 리터럴은 `src/opencheck`에서 **0건**(grep). `"observed"`/`"inferred"`는 7건이며 모두 서로 다른 어휘의 일부 | 단일 `Provenance` enum (신규 축) |
| 발급 권한 | 없음(필드 검사만으로는 위조 방지 불가 — §8.1). 에이전트가 쓰는 `MODEL_PROPOSED`는 모델 출력 모델이 `Literal` 기본값으로 고정(예: `semantic_claim/contracts.py:324`)하는 관례뿐 | 등급별 허용 발급 주체 테이블 + 위반 거부 |
| 유사 어휘 | 최소 8종이 병존(§5.2): `EvidenceDerivation`, `ProductAssurance`, `WitnessAssurance`, `V4Provenance`, graft `confidence`, broker `EvidenceStatus` 등 | 병존 유지, 신규 enum은 별 축. 수렴은 §6.3 미해결 결정(B1) 해소 후 |
| `CODE_EVIDENCE` | evidence_graph의 **노드 kind**(28행 중 K축 13행; `CODE_EVIDENCE` 문자열 21행 중 노드 kind는 13행, 나머지 8행은 gap/obligation 파생)이며 등급이 아님 | 변경 없음(§6.1) |
| 위치 | 해당 없음 | WI-06 이전에도 동작하는 leaf 모듈(§6.2) |

## 5. 축 분류

### 5.1 축 정의
- **G (증거등급 축)**: 사실이 *어떤 인식 근거로* 얻어졌나. 신규 `Provenance`가 소유할 축.
- **K (노드 kind 축)**: 그래프 노드의 *종류*(`ENTRYPOINT`…`CODE_EVIDENCE`). 증거등급과 직교 — `derivation`은 모든 노드가 상속하는
  `EvidenceNodeModel` 필드(`evidence_graph/contracts.py:242`, `EvidenceDerivation` 3값)라 스키마상 `CodeEvidence`는 어떤 derivation도
  가질 수 있다. 코드에서 관측되는 실제 사례는 `CODE_EVIDENCE` 노드의 `derivation=HOST_VALIDATED`
  (`stage_i/evidence_verifier/runtime.py:297-302`)이고, 같은 함수의 `MODEL_PROPOSED`(`:334`)는 노드가 아니라 `DATAFLOW` **엣지**다.
- **V (verdict 축)**: 판정 결과(`CONFIRMED/REFUTED/INCONCLUSIVE`…). 등급 `CONFIRMED`와 이름이 같아도 의미·발급자가 다르다(§5.3).
- **X (무관/파생)**: 게이트 코드, obligation 이름, 라이프사이클 상태 등.

### 5.2 28개 문자열 사이트 전수 매핑
스캔(2026-11-13 재확인): `grep -rn '"observed"\|"inferred"\|"confirmed"\|"agent_proposed"\|AGENT_PROPOSED\|CODE_EVIDENCE' src/opencheck --include=*.py` = 28행.
범위: **신규 `graph/schema/` 모듈 도입 전의 기존 소스**. 신규 enum 모듈은 `"observed"`/`"inferred"`/`"agent_proposed"`/`"confirmed"` 리터럴을 필연적으로 포함하므로 census 대상이 아니다(§11-9).

| # | 사이트 | 내용 | 축 | 처리 |
| --- | --- | --- | --- | --- |
| 1 | `evidence_graph/obligations.py:42` | `"CODE_EVIDENCE_REQUIRED"` obligation 코드 | X | 유지 |
| 2-6 | `obligations.py:69,80,87,97,109` | kind별 요구 테이블의 `"CODE_EVIDENCE"` 항 | K | 유지 |
| 7 | `obligations.py:125` | kind→obligation 매핑 키 | K | 유지 |
| 8-9 | `evidence_graph/contracts.py:32,43` | `NodeKind`/`NODE_KINDS` | K | 유지 |
| 10-11 | `contracts.py:82,96` | `"GRAPH:CODE_EVIDENCE_UNBOUND"` gap 코드 | X | 유지 |
| 12 | `contracts.py:319` | `CodeEvidence.kind: Literal["CODE_EVIDENCE"]` | K | 유지 |
| 13 | `evidence_graph/projection.py:123` | gap 코드 비교 | X | 유지 |
| 14-15 | `evidence_graph/mission.py:40,129` | `MissionNodeKind`, `MissionCodeEvidence.kind` | K | 유지 |
| 16 | `mission.py:297` | gap 코드 비교 | X | 유지 |
| 17 | `evidence_graph/validation.py:129` | gap 코드 비교 | X | 유지 |
| 18 | `analysis_lifecycle/coverage.py:187` | `node.kind == "CODE_EVIDENCE"` | K | 유지 |
| 19 | `stage_i/evidence_verifier/runtime.py:297` | payload `"kind": "CODE_EVIDENCE"` (+ 같은 payload에 `derivation`) | K (G는 인접 필드) | 유지 |
| 20-21 | `working_security_graph/product_contracts.py:34,38` | `EXACT_CODE_EVIDENCE` obligation 이름 | X (부분문자열 일치) | 유지 |
| 22 | `static_analysis/source_review_contracts.py:1128` | `graft_confidence: "extracted"\|"inferred"` | G-인접(결정론 생산자의 confidence) | **투영**(§9) |
| 23 | `repository_graph/graft_first_bridge.py:68` | `GraftEdgeViewV1.confidence` 동일 | G-인접 | **투영** |
| 24 | `static_analysis/source_review_v7_paths.py:54` | `_STATIC_BINDING` 키 `extracted/inferred`→binding | G-인접(binding 어휘 파생) | 유지(binding 표가 소유) |
| 25 | `broker/contracts.py:74` | `EvidenceStatus: observed\|supported\|unverified` | G-인접(3치, 의미 다름) | 유지, 매핑 미정(§6.3) |
| 26 | `broker/scope.py:197` | `evidence_status in {"observed","supported"}` 필터 | G-인접 | 유지 |
| 27 | `broker/inventory.py:272` | 결정론 inventory가 `"observed"` 부여 | G-인접 | 유지 |
| 28 | `observability/replay.py:1152` | `scope_status or "observed"` 라이프사이클 상태 | X | 유지 |

집계(위 표의 행 번호 기준 재계산): K 13(#2-6, 7, 8-9, 12, 14-15, 18, 19) + X 9(#1, 10-11, 13, 16, 17, 20-21, 28) + G-인접/파생 6(#22-27) = 28.
`CODE_EVIDENCE` 문자열 21행 중 노드 kind는 13행(K)이고 나머지 8행(#1, 10-11, 13, 16, 17, 20-21)은 gap/obligation 파생이다. **등급 enum으로 literal 치환 가능한 사이트는 0건**이다.
`"observed"/"inferred"` 문자열이 있어도 어휘가 달라(`extracted`, `supported`) 값 치환이 불가능하다. 따라서 백로그 Acceptance의
"기존 문자열 사용처를 enum으로 치환"은 이 코드베이스에서는 사실상 공집합이며, 정책은 §9의 "투영 + 보존"이다.

### 5.3 grep 밖의 인접 어휘 (같은 문제의 다른 표현 — 분류만, 이 unit에서 변경 없음)
| 어휘 | 위치 | 축 | `Provenance` 대응 |
| --- | --- | --- | --- |
| `EvidenceDerivation` HOST_VALIDATED/ADAPTER_PROVEN/MODEL_PROPOSED | `evidence_graph/contracts.py:49` 외 다수 | G | MODEL_PROPOSED→AGENT_PROPOSED 확실. 나머지는 §6.3 B1 |
| `ProductAssurance` STRUCTURAL/MODEL_PROPOSED/HOST_VALIDATED/ADAPTER_PROVEN | `working_security_graph/product_contracts.py:29` | G | 동일 |
| `WitnessAssurance` OBSERVED/MODEL_PROPOSED/HOST_EVIDENCED/UNKNOWN | `source_sink_witness.py:19` | G | OBSERVED·MODEL_PROPOSED 대응 후보, 나머지 B1 |
| `SubmissionEvidenceRefV1.origin` OBSERVED/INFERRED/UNKNOWN | `mission_analysis/investigation_contracts.py:614` | G (에이전트 제출 참조의 *주장된* 출처) | **에이전트가 자기 증거를 OBSERVED로 적는 필드** — 발급 계약 도입 전에는 등급으로 취급 금지(§8 I5) |
| `V4Provenance` STATIC_GRAPH/RULE_VERIFIED/AGENT_VERIFIED/AGENT_HYPOTHESIS | `source_review_contracts.py:769` | G | B1 |
| attack_surface `status` MODEL_PROPOSED/REFERENCE_VALIDATED/ADAPTER_PROVEN | `stage_i/attack_surface/contracts.py:29` | G | B1 |
| `impact` OBSERVED/NOT_OBSERVED/NOT_EVALUATED | `runtime_contracts.py:99`, sqlite CHECK | V(영향 관측 결과) | 무관 — 등급 아님 |
| `CONFIRMED` verdict | `critique_contracts.py:32`, `runtime_contracts.py:1028`, `sqlite_store.py:1136`, `stage_ii/product_contracts.py:297` | V | 등급 `CONFIRMED`와 별개. `CritiqueImpactVerdict.CONFIRMED`는 critique(에이전트 계열)가 내므로 설계 ②에서 오라클 불변식 I1과의 충돌을 다뤄야 함(이 unit 범위 밖, 사전 플래그) |

## 6. 결정

### 6.1 DECISION-①(a) `CODE_EVIDENCE`를 `OBSERVED`로 흡수? — **결론: 흡수하지 않는다. 해소됨.**
근거:
1. `CODE_EVIDENCE`는 K축 값이다. `CODE_EVIDENCE` 문자열 21행 중 13행이 노드 kind, 8행이 gap/obligation 파생 코드이며, 등급 의미로 쓰이는 곳은 0이다.
2. 흡수하려면 `NodeKind` Literal, `CodeEvidence`/`MissionCodeEvidence` 모델, obligation 테이블, gap 코드, 해시된 persisted 그래프가 모두
   바뀐다 — 계약·해시·스키마 변경(HIGH 이상)이며 얻는 것은 "중복 등급 제거"인데 애초에 중복이 아니다.
3. `derivation`은 kind와 독립한 노드 속성이다: 모든 노드가 `EvidenceNodeModel.derivation`(`contracts.py:242`)을 상속하므로 스키마상
   `CodeEvidence`는 어떤 `EvidenceDerivation`도 가질 수 있다(코드의 실제 사례는 `HOST_VALIDATED`, `runtime.py:297`; `MODEL_PROPOSED`는 `DATAFLOW` 엣지 `:334`에서만 관측).
   등급은 속성이고 kind는 정체이므로, 흡수는 "에이전트가 제안한 코드 증거 노드"를 스키마상 표현 가능한 상태로 두지 못하게 한다.
권고 채택: 등급 enum은 신규 축, `CODE_EVIDENCE`는 K축에 그대로 둔다. 회귀 가드로 `{p.value} ∩ {k.lower() for k in NODE_KINDS} = ∅`를 테스트한다.
**이 결정은 백로그 권고(흡수)를 근거와 함께 기각한다**; 사용자 결정은 불필요(되돌리기 쉬운 비-변경 결정, 기본값이 명확).

### 6.2 DECISION-①(b) enum 위치 — **권고: `src/opencheck/graph/schema/provenance.py` (신규 leaf 패키지)**
- `graph/`(WI-06)는 최후 실행이고 `src/opencheck/graph/`는 지금 없다. 선행 생성하면 WI-06의 "단일 `graph/` + 레이어 순서" Acceptance를 선점한다.
- 대안 `contracts/provenance.py`는 `contracts/__init__.py`가 5개를 eager import해 leaf 성질(stdlib 외 무의존)을 잃는다.
- `graph/schema/`는 stdlib(+pydantic)만 import하는 최하위 레이어. WI-06은 패키지를 `graph/schema/`로 `git mv`(파일명 동일)하고
  **`graph/schema/__init__.py`·`provenance.py`를 재-export 쉼으로 한 릴리스 유지**한다(WI-topology-migration 공통 불변식).
- 경계 테스트: AST로 `graph/schema/*.py`가 `opencheck.*`를 import하지 않음을 검사(import-linter 미도입).
- 트레이드오프: top-level 디렉터리가 1개 늘어 WI-08과 상충하나, WI-06이 흡수하므로 일시적이다.

### 6.3 설계결정 — **owner-RESOLVED (결정잠금 2026-11-13 §1)**

> **owner 결정(2026-11-13):** **B4 = 옵션 A** — 모듈 비공개 capability 토큰 + 공개 생성자 없음 + AST 소비자 allowlist(필드 검사는 위조불가 아님을 인지; import-그래프 규율로 좁힘, 이 위협모델엔 충분). **B1·B2 = DEFERRED 유지** — ① Phase 1은 enum+권한+stamp + 안전투영 2개(`MODEL_PROPOSED→AGENT_PROPOSED`, graft `extracted→OBSERVED`/`inferred→INFERRED`)만 제공하고, 기존 어휘 대응·수렴·생산자 연결은 신뢰정책·해시/CHECK 변경이라 후속(① 단독 동작변화 0). **B3 = `Provenance | None`**(5번째 멤버 추가 안 함; 등급 부재는 "미발급"). 아래 표는 옵션 근거 기록으로 보존한다.
| ID | 질문 | 왜 막혔나 | 이 unit에서의 안전 처리 |
| --- | --- | --- | --- |
| **B1** | 기존 persisted 어휘(`HOST_VALIDATED`, `ADAPTER_PROVEN`, `HOST_EVIDENCED`, `RULE_VERIFIED`, `AGENT_VERIFIED`, broker `supported`)를 4등급 중 어디에 대응시키나, 그리고 실제로 수렴(재작성)할 것인가 | 대응은 *신뢰 정책*이다(호스트가 검증한 코드 증거를 `OBSERVED`라 부르면 발급 주체 `joern_adapter`/`deterministic_analyzer`와 의미가 달라짐). 수렴은 해시·SQLite CHECK·frozen bundle을 바꾼다 | Phase 1은 **대응 미정 행을 `None`으로 반환하는 읽기전용 투영만** 제공. 확정 대응: `MODEL_PROPOSED→AGENT_PROPOSED`, graft `extracted→OBSERVED`/`inferred→INFERRED`. 그 외 대응·수렴은 결정 전까지 금지 |
| **B2** | 발급 주체 레지스트리 확장: Graft producer, host evidence verifier, broker inventory를 어느 `ProvenanceIssuer`로 볼 것인가 | 백로그 테이블은 4개 주체뿐이며 현재 코드의 생산자와 1:1이 아니다. `OBSERVED` 발급 권한은 보안 경계 결정이다 | Phase 1은 4개 주체만 허용, **생산자 연결 없음**이라 동작 변화 0. Graft→`deterministic_analyzer`는 권고안으로만 기술 |
| **B4** | `CONFIRMED`(및 모든 등급) stamp의 **인증된 발급 경로**: 어떤 메커니즘으로 "오라클 코드만 `CONFIRMED`를 만든다"를 강제할 것인가(§8.1) | 순수 Python 필드 검사(`assert_may_issue`)는 caller가 `issued_by`를 자기 선언하므로 위조 방지가 아니다. 강제 수단은 구현 복잡도·테스트 방식·향후 오라클 unit 계약에 영향을 준다 | Phase 1 안전 처리: `CONFIRMED` stamp는 **어떤 경로로도 생성 불가**(오라클 unit ② 전까지 생성자 부재). 아래 옵션 중 선택은 ② 착수 전 필요. **옵션 A(권고)** 모듈 비공개 capability 토큰 + 공개 생성자 없음 + AST 소비자 allowlist 테스트. 옵션 B 호스트 서명(HMAC) stamp — 프로세스 경계를 넘는 위조까지 방어하나 키 관리·직렬화 계약 변경. 옵션 C 현행 필드 검사만 유지하고 advisory로 문서화 — 가장 약함, 비권고 |
| **B3 (결정됨, 재검토 가능)** | 등급 없음(`UNKNOWN`)의 표현: 5번째 멤버 vs `None` | 백로그는 4등급 고정. `WitnessAssurance`/`origin`은 `UNKNOWN`을 가짐 | **결정: `Provenance | None`(멤버 추가 안 함)**. 등급 부재는 "미발급"이지 "낮은 등급"이 아님. Phase 1에서 허용·구현 가능하며 이견이 있을 때만 재검토 |

B1·B2·B4는 Phase 1 구현을 막지 않는다(위 처리로 non-blocking; B4는 Phase 1에서 `CONFIRMED` 생성 경로 자체가 없어 안전). **owner 결정으로 B4=A 확정**; B1·B2는 명시적 **DEFERRED(미구현 유지)**이고, 생산자 연결·수렴은 Phase 2에서, 오라클 unit ②는 B4=A 위에서 `CONFIRMATION_ORACLE` capability를 도입하며 재개한다.

## 7. 입출력 계약

```python
class Provenance(str, Enum):
    OBSERVED = "observed"            # Joern/CPG 결정론 사실
    INFERRED = "inferred"            # 결정론 분석의 규칙 기반 파생
    AGENT_PROPOSED = "agent_proposed"  # 에이전트 가설 — 증거 아님
    CONFIRMED = "confirmed"          # 오라클 런타임 확정

class ProvenanceIssuer(str, Enum):
    JOERN_ADAPTER = "joern_adapter"
    DETERMINISTIC_ANALYZER = "deterministic_analyzer"
    ANALYSIS_AGENT = "analysis_agent"
    CONFIRMATION_ORACLE = "confirmation_oracle"
    # critique, execution, evaluation, host 오케스트레이터는 의도적으로 없음: 등급 발급 불가

PROVENANCE_AUTHORITY: Mapping[Provenance, frozenset[ProvenanceIssuer]]  # MappingProxyType, 불변
#   OBSERVED       -> {JOERN_ADAPTER, DETERMINISTIC_ANALYZER}
#   INFERRED       -> {DETERMINISTIC_ANALYZER}
#   AGENT_PROPOSED -> {ANALYSIS_AGENT}
#   CONFIRMED      -> {CONFIRMATION_ORACLE}

def assert_may_issue(grade: Provenance, issuer: ProvenanceIssuer) -> None   # 위반 시 ProvenanceViolation
def coerce_provenance(value: str | Provenance) -> Provenance                # 정확 일치(소문자 값)만, 그 외 거부

class ProvenanceStampV1(frozen, extra=forbid):
    grade: Provenance
    issued_by: ProvenanceIssuer       # model_validator가 assert_may_issue 호출 (advisory 일관성 검사, §8.1)
```
- `assert_may_issue`/`model_validator`는 **일관성 검사**일 뿐 인증이 아니다: caller가 `grade`와 `issued_by`를 함께 주면 검사를 통과하므로 위조를 막지 못한다(§8.1).
  `extra=forbid`도 *추가* 필드만 막고 두 필수 필드의 동시 위조는 막지 못한다.
- 입력: (등급, 발급 주체). 출력: 검증된 불변 stamp 또는 `ProvenanceViolation`.
- `Provenance`는 `str` 서브클래스라 `Provenance.OBSERVED == "observed"`이고 JSON/pydantic 직렬화 값이 소문자 문자열과 같다 → 문자열→enum 치환은 직렬화·해시 무변경.
- 코드 `ProvenanceViolation`: `PROVENANCE:UNAUTHORIZED_ISSUER`, `PROVENANCE:UNKNOWN_GRADE`, `PROVENANCE:UNKNOWN_ISSUER`, `PROVENANCE:FORGED_STAMP`(§8.1 capability 없이 stamp 생성 시도). 메시지에 입력 값 에코 금지(bounded, 고정 문구).
- 스키마 등록: `ProvenanceStampV1`은 백로그 §9에 따라 `schemas/`에 등록·로드 시 검증한다(등록 방식은 `schema_export.py`를 읽은 구현 계획이 확정).

## 8. 데이터 흐름과 보안 불변식

```
생산자(호스트 코드, 주체별 capability 보유) ─ issue_stamp(capability, grade) ─▶ ProvenanceStampV1 ─▶ 그래프 노드/엣지 속성
에이전트 출력(JSON) ── grade/issued_by 필드 없음(extra=forbid) ──▶ 호스트가 ANALYSIS_AGENT·AGENT_PROPOSED로만 stamp
```
- **I1** issuer는 항상 호스트 코드 경로(capability)가 정하며 모델/에이전트/payload 입력으로 받지 않는다. 에이전트 대면 스키마에는 `grade`·`issued_by` 필드가 없다.
- **I2** `CONFIRMED`의 허용 주체는 `CONFIRMATION_ORACLE` 하나이며 그 capability는 오라클 모듈만 보유한다(§8.1). 오라클 unit(②) 전에는 capability가 존재하지 않아 현재 모든 경로에서 `CONFIRMED` 발급은 fail-closed. 필드 검사만으로는 I2를 주장하지 않는다.
- **I3** `AGENT_PROPOSED` 발급 주체는 `ANALYSIS_AGENT`뿐, 그리고 에이전트는 다른 등급을 발급할 수 없다. critique는 어떤 등급도 발급하지 못한다(게이트만).
- **I4** `PROVENANCE_AUTHORITY`는 읽기전용(`MappingProxyType` + `frozenset`); 런타임 변이 시도는 `TypeError`.
- **I5** 에이전트가 제출하는 자기 보고 필드(`SubmissionEvidenceRefV1.origin` 등)는 발급 stamp가 아니며 등급으로 읽지 않는다.
- **I6** 노드 kind(K축)는 등급을 암시하지 않는다: `CODE_EVIDENCE` 노드의 신뢰는 stamp로만 결정된다.
- 개인/비밀 데이터 취급 없음. 오류 메시지는 고정 문구.

### 8.1 신뢰 경계와 인증된 발급 경로
- **위협 모델**: 같은 프로세스 안의 *신뢰된 호스트 코드*와 *신뢰되지 않은 입력(에이전트 JSON·payload·모델 출력)* 을 구분한다. Python은 in-process 악성 코드를
  샌드박스하지 못하므로 이 계약은 "악성 호스트 코드" 방어가 아니라 **(a) 신뢰되지 않은 입력이 stamp가 되지 못하게 하고, (b) 신뢰된 코드 중 오라클 모듈만 `CONFIRMED`를
  만들도록 import 그래프로 좁히는** 것을 보장한다.
- **필드 검사는 advisory**: `assert_may_issue(grade, issuer)`는 (등급, 주체) 조합이 권한 행렬과 일치하는지만 본다. caller가 `issuer=CONFIRMATION_ORACLE, grade=CONFIRMED`를
  함께 제시하면 통과하므로, 이것만으로 I2("오라클만 발급")를 주장하지 않는다.
- **계약(옵션 A — owner-RESOLVED 2026-11-13, 결정잠금 §1)**: `ProvenanceStampV1`은 공개 필드 생성자로 만들 수 없다. 생성은 모듈 비공개 capability만 받는 **발급 함수** `issue_stamp(capability, grade)`만 허용한다.
  capability/증거는 **(주체 × 등급)별 1개**의 모듈 비공개 sentinel 객체(`_SENTINEL[(issuer, grade)]`, 모듈 import 시 생성, `__all__`·공개 이름에 없음)이며, 발급된 stamp는 그 sentinel을 **비-wire 필드**(직렬화·`model_dump` 제외)로 보유한다.
  **소비(검증) 시** `verify_stamp`는 값 비교가 아니라 **동일성**으로 `stamp._cap is _SENTINEL[(stamp.issued_by, stamp.grade)]`를 확인한다. 따라서:
  - `model_validate`/`model_construct`/dict 역직렬화로 만든 stamp는 sentinel이 없거나 비공개 객체를 참조할 수 없어 `PROVENANCE:FORGED_STAMP`로 거부.
  - **`model_copy(update={...})`로 `grade`/`issued_by`를 바꾼 stamp**는 복사된 sentinel이 새 `(issuer, grade)`의 등록 sentinel과 `is` 불일치하므로 거부(이 규칙이 H1 복사-위조를 막는다). 합법 `OBSERVED` stamp를 복사해 `CONFIRMED`로 승격할 수 없다. (frozen 모델이라 in-place 변경은 이미 불가.)
  - `CONFIRMED`용 `(CONFIRMATION_ORACLE, CONFIRMED)` sentinel·capability는 오라클 unit ② 모듈만 import·생성하며 ② 전에는 어디서도 노출되지 않는다. caller는 `issued_by`를 자기 선언하지 못한다.
  저장소 경계를 넘는 stamp(직렬화·재적재)의 진위는 이 unit이 보장하지 않는다 — 프로세스 경계 밖 위조 방어는 옵션 B(HMAC 서명)가 필요하며, B4=A 확정에 따라 이는 **로드맵**이다(이 unit 범위 밖).
- **동적 접근 잔여(명시)**: 비공개 이름(`_SENTINEL`/`_IssuerCapability`/`issue_stamp`)은 파이썬 관례상 비공개일 뿐 `getattr(mod, "_SENTINEL")`·`importlib`·`vars(mod)`로 접근 가능하다. §11-12 AST 검사는 **상수 문자열 인자**의 그런 접근까지 allowlist 밖 모듈에서 0건으로 강제한다(import 뿐 아니라 동적 lookup 포함). 그러나 **계산된 이름·`exec`/`eval`·난독화된 동적 접근**은 import 그래프로 막지 못한다. 이는 **어떤 in-process 메커니즘(필드검사·capability·심지어 동일 프로세스 HMAC 서명)으로도 닫히지 않는 잔여**다 — 동일 프로세스 안의 적대적 코드는 서명 키를 읽거나 서명기를 직접 호출할 수 있으므로, 동일 프로세스 HMAC은 이 잔여를 혼자 닫지 못한다. 닫으려면 **프로세스 밖/격리된 발급·증명 권위**(별도 서명 서비스, 또는 ②의 host-attested 센서 로드맵 ⑥)가 필요하며 이는 이 unit 범위 밖이다. 이 계약의 보장은 "신뢰되지 않은 입력이 stamp가 되지 못함 + 상수-참조 import 그래프 규율"이지 적대적 신뢰 코드의 동적 위조 방어가 아님을 재확인한다(§8.1 위협 모델).
- **Phase 1 안전 기본값**: 오라클 코드가 없으므로 `(CONFIRMATION_ORACLE, CONFIRMED)` sentinel·capability는 생성·노출하지 않는다. 따라서 `CONFIRMED` stamp는 현재 **모든 경로(생성·`model_copy`·역직렬화)**에서 생성 불가이며,
  이는 필드 검사가 아니라 *sentinel 부재*에 의존한다.
- **경계 강제 테스트(§11-12)**: AST 정적 검사가 단순 "oracle capability import 0건"에 그치지 않고, (i) `issue_stamp`·`_IssuerCapability`·`_SENTINEL`에 대한 모든 import·속성 접근 사이트가 **allowlist 모듈**(발급 모듈 자신 + ② 오라클 모듈)에만 존재하고, (ii) allowlist 밖 모듈에서 발급 함수·sentinel 접근이 0건임을 확인한다(모듈 한정 접근). 런타임 위조 테스트(§11-12 a–e)는 `model_copy` 승격을 포함한다.

## 9. 마이그레이션 계획 (behavior-preserving)

| 대상 | 정책 | 근거 |
| --- | --- | --- |
| 사이트 1-21 (K·X) | **노드-kind/코드로 유지**, 변경 0 | §6.1 |
| 사이트 22,23 (graft `confidence`) | **읽기전용 투영 함수** `provenance_of_graft_confidence(v)`: `extracted→OBSERVED`, `inferred→INFERRED`. wire 값·SQLite CHECK(`sqlite_store.py:336`)·pinned producer 계약 불변. 호출처 연결은 B2 해소 후 | 값 어휘가 달라 치환 불가 |
| 사이트 24 (v7 binding 키) | 유지 | binding 표가 소유 |
| 사이트 25-27 (broker `EvidenceStatus`) | 유지, 투영 없음(`supported`가 대응 불명) | B1 |
| 사이트 28 (replay 상태) | 유지 | X축 |
| §5.3 인접 어휘 | 유지. `MODEL_PROPOSED→AGENT_PROPOSED` 투영만 허용 | B1 |
| **신규 코드** | 새 등급 필드는 `Provenance`를 직접 사용 | 이 unit이 주는 이점 |

재-export 쉼: 이 unit은 기존 모듈을 이동/삭제하지 않으므로 이 unit 자체의 쉼은 없다. WI-06 시 §6.2의 `graph_schema` 쉼이 적용된다.
치환 0건인 이유는 §5.2에 있다. 이 unit의 "무중단"은 "기존 경로를 건드리지 않음"으로 보장된다.

## 10. 에러 동작
| 상황 | 동작 |
| --- | --- |
| 비권한 주체가 등급 발급 | `ProvenanceViolation(PROVENANCE:UNAUTHORIZED_ISSUER)`, stamp 미생성 |
| capability 없이 stamp 직접 생성/역직렬화 (예: caller가 `CONFIRMATION_ORACLE`+`CONFIRMED`를 함께 제시) | `ProvenanceViolation(PROVENANCE:FORGED_STAMP)`, stamp 미생성 |
| 알 수 없는 등급/주체 문자열 | `PROVENANCE:UNKNOWN_GRADE` / `UNKNOWN_ISSUER`, 대소문자 변형·공백 포함 거부 |
| 에이전트 JSON에 `grade`/`issued_by` 포함 | pydantic `extra=forbid` 거부 |
| `PROVENANCE_AUTHORITY` 변이 시도 | `TypeError` |
| 등급 부재 | `None`; 호출자는 등급 필요 시 fail-closed로 처리 |

## 11. 테스트 시나리오 (`tests/graph/schema/`)
1. 권한 행렬 전수: 4등급 × 4주체 16조합에서 허용 셋만 통과, 나머지는 `UNAUTHORIZED_ISSUER`.
2. `CONFIRMED`는 `ANALYSIS_AGENT`·`DETERMINISTIC_ANALYZER`·`JOERN_ADAPTER`로 발급 불가(I2); critique 주체는 enum에 없음(I3).
3. `AGENT_PROPOSED`를 `JOERN_ADAPTER`가 발급 불가.
4. 문자열→enum 무중단: `coerce_provenance("observed") is Provenance.OBSERVED`; `Provenance.OBSERVED == "observed"`; 같은 모델의 `canonical_json_bytes`가 str 필드 버전과 enum 필드 버전에서 바이트 동일.
5. 변형 입력 거부: `"OBSERVED"`, `" observed"`, `"extracted"`, `""`, `None`(coerce에서).
6. 에이전트 대면 스키마에 `grade`/`issued_by` 주입 시 거부(I1) — 최소한 `ProvenanceStampV1` 자체의 `extra=forbid` 확인.
7. `PROVENANCE_AUTHORITY`/값 불변(I4).
8. K/G 직교 가드: `{p.value for p in Provenance}`와 `NODE_KINDS` 소문자 집합 교집합 ∅; `NODE_KINDS`에 `CODE_EVIDENCE`가 그대로 존재(§6.1).
9. 기존 소스 census 회귀: §5.2의 grep을 **`graph/schema/` 신규 모듈을 제외한** `src/opencheck`에 적용해 28행·K 13/X 9/G 6 분류 목록(파일:행 명시)과 일치함을 고정(새 등급류 리터럴이 기존 소스에 늘면 분류 갱신을 강제). 신규 enum 모듈의 리터럴은 세지 않는다.
10. 경계: AST로 `graph/schema/*.py`의 `opencheck` import 0건.
11. graft 투영: `extracted→OBSERVED`, `inferred→INFERRED`, 그 외 입력은 거부.
12. 위조(spoof) 거부 — 모두 enum 멤버(`Provenance.CONFIRMED`, `ProvenanceIssuer.CONFIRMATION_ORACLE`)를 사용하고, **격리 픽스처**로 테스트 전용 `(CONFIRMATION_ORACLE, CONFIRMED)` sentinel을 실제로 등록한 뒤(= 발급자가 존재하는 상태) 위조를 시도해 Phase 1의 "sentinel 부재"에만 의존하지 않고 동일성 검증 자체를 증명한다:
    (a) `ProvenanceStampV1(grade=Provenance.CONFIRMED, issued_by=ProvenanceIssuer.CONFIRMATION_ORACLE)` 직접 생성, (b) `model_validate`/`model_construct`/dict 역직렬화,
    (c) `issue_stamp`에 비-oracle capability로 `Provenance.CONFIRMED` 요청, (d) 에이전트 JSON 주입, (e) **픽스처로 발급한 합법 `OBSERVED` stamp를 `model_copy(update={"grade": Provenance.CONFIRMED, "issued_by": ProvenanceIssuer.CONFIRMATION_ORACLE})`로 승격** — 이 모두가 `FORGED_STAMP`/`UNAUTHORIZED_ISSUER`로 **결정론적** 거부(검증은 `_cap is _SENTINEL[(issuer,grade)]` 동일성; (e)의 복사된 `_cap`은 OBSERVED용이라 CONFIRMED용 sentinel과 `is` 불일치). AST 경계 검사는 `issue_stamp`/`_IssuerCapability`/`_SENTINEL`의 import **및 상수-문자열 동적 접근**(`getattr`/`importlib`/`vars`)이 allowlist 모듈(발급 모듈 자신 + ② 오라클 모듈; Phase 1엔 전자뿐)에만 존재하고 그 밖에서 0건이며, `CONFIRMATION_ORACLE×CONFIRMED` sentinel 노출이 0건(Phase 1)임을 확인. 음성 자기검증: allowlist 밖 모듈에 심은 `getattr(mod,"_SENTINEL")` 샘플을 테스트가 실제로 검출.
13. 회귀: 기존 evidence_graph/stage_i/broker/working_security_graph 테스트 무변화 green(`--basetemp /var/tmp/...`, 알려진 49개 사전 실패 제외).

## 12. 완료 기준
- 위 enum·권한·stamp·투영·테스트 구현, 신규 테스트와 영향 영역 회귀 green, `git diff --check` clean.
- 독립 Codex 리뷰(High 이상 미해결 0), B1·B2·B3·B4의 처리 상태가 work item에 기록(결정 또는 명시적 보류).
- `docs/Agent_Workflow_통합_명세서.md`·`docs/현재_구현_상태.md`를 work item의 delta대로 갱신, structure 문서 영향 검토(`python3 scripts/build_structure_docs.py --check`).
- 이 문서의 상태를 `IMPLEMENTED_VERIFIED`로 갱신하고 구현 계획(`docs/design/infra/`)을 같은 이름으로 작성한다.
- 후속 unit(②③④)이 소비할 수 있도록 `graph_schema.provenance`의 공개 이름(`Provenance`, `ProvenanceIssuer`, `PROVENANCE_AUTHORITY`, `assert_may_issue`, `coerce_provenance`, `ProvenanceStampV1`, `issue_stamp`, `verify_stamp`, `ProvenanceViolation`)을 고정한다. `_IssuerCapability`·`_SENTINEL`은 비공개(모듈 밖 노출 금지).
