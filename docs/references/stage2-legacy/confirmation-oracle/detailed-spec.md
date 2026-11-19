# Detailed spec — `confirmation_oracle` verdict authority and Stage II I/O correction

**Status:** `SPECIFIED__NOT_IMPLEMENTED__REVIEW_FINDINGS_APPLIED__DECISIONS_⑤⑥_owner-RESOLVED` (결정잠금 2026-11-13 §1·§2; Codex 재리뷰·구현 대기)

**Risk:** high (authority / security boundary — highest tier)

**Work item:** confirmation-oracle-stage-ii

**Source designs:** `OpenCheck_설계_백로그_v1.md` §3 (design ②), §4 (design ③), §1; `WI-topology-migration.md` WI-04.

**Domain rationale:** `platform/` (Stage II runtime trust boundary; sibling of `stage-ii-runtime-poc/` and
`heldout-source-review-dynamic-verification/`).

**Why a new unit, not an amendment:** the existing Stage II specs scope the Host Evidence Gate, `RuntimeFinalVerdictV2`
and the paper-level Evaluation/Execution roles. This unit introduces a new authority module
(`stage_ii/confirmation_oracle/`), new contract versions (`*V2`) and a changed verdict-issuing principal — a
contract outside those scopes. It *supersedes* parts of them only through the migration in §9; the existing specs
receive pointer amendments at implementation time, not here.

## 1. 목적 (Purpose)

Fix who may issue `CONFIRMED`. The runtime `confirmation_oracle` — a deterministic rule engine over host-collected
IAST evidence — is the only principal that issues a final confirmation verdict. Agents (Planner, Evaluation, Critique)
propose and steer; they never confirm (`agent ≠ evidence`). Execution becomes a deterministic tool with zero LLM calls.
Evaluation becomes advisory steering whose input must carry the oracle verdict.

Three-way role split (not to be conflated):

| Role | Principal | Produces |
| --- | --- | --- |
| Sensor | IAST probe (in-sandbox) | `IastEventV1` binary evidence |
| Judge | `confirmation_oracle` rules | `ConfirmationVerdictV1` |
| Residual | Human | `UNOBSERVABLE` handling, severity, final sign-off |

A sensor must never act as judge (would violate I1).

## 2. 범위 (Scope)

### Included
- Contracts: `IastEventV1`, `ConfirmationInputV1`, `ConfirmationVerdictV1`, `ExecutionOutputV2`, `EvaluationInputV2`,
  `EvaluationOutputV2`, `LoopSignalV1` derivation.
- 4-verdict decision function and closed `reason_code` set.
- Authority invariants I1–I4 and their structural enforcement.
- halt state machine (`oracle.verdict → loop_signal`) and INCONCLUSIVE budget.
- WI-04 boundary: `evaluation/four_agent_loop/execution_oracle.py` → `src/agent_workflow/stage_ii/confirmation_oracle/`.
- Mapping and migration from `ExecutionResultV1` / `EvaluationOutputV1` / `ValidationDecisionV2` / `RuntimeLoopOutcomeV1`.
- DECISION-② (a)(b), DECISION-③ (a)(b) resolutions; DECISION-⑤ (demotion → Option A + 2-field split, §9.3) and DECISION-⑥ (sensor trust → `IN_PROCESS_UNATTESTED` accepted) owner-RESOLVED (결정잠금 §1·§2) (§11).

### Excluded
- New vulnerability-class instrumentation (cmdi/deser/code marker-file or OOB probes) — follow-up amendment.
- Per-class recipes / `expected_sink` supply (design ④) — only the interface is fixed here.
- Provenance enum/authority table (design ①) — `Provenance.CONFIRMED` issuer = `confirmation_oracle` is consumed, not defined here.
- Severity scoring, human sign-off workflow.
- Any provider/model call; any change to `AGENTS.md`.
- `oracle.json` → `ground_truth.json` rename (design ⑥).

## 3. 현재→목표 갭 (Gap)

| Current (verified in code) | Target |
| --- | --- |
| `execution_oracle.oracle()` lives in `evaluation/four_agent_loop/` (research track), plain `dict` in/out, verdict strings `CONFIRMED_BY_INSTRUMENTATION` / `NOT_REACHED` / `UNSUPPORTED_HERE` / `CONFIRMED` / `REFUTED` | Typed module in `src/agent_workflow/stage_ii/confirmation_oracle/`; 4 verdicts + `mechanism` + `reason_code` + authority stamp |
| `_IAST_SINK_BY_CLASS = {sqli:"sqlite3.Cursor", pt:"open", xxe:"fromstring"}` substring match | `expected_sink` supplied by recipe (design ④); constant is temporary source |
| RCE classes return `UNSUPPORTED_HERE` | `UNOBSERVABLE` / `NO_INSTRUMENTATION_FOR_CLASS` |
| IAST shim event: `{sink, has_marker, preview, neutralized}`; `neutralized` means *sink call suppressed for host safety* (urlopen, os.system, Popen, pickle) | `IastEventV1` splits this into `sink_suppressed` and `marker_sanitized` (§4.1) |
| In-container log `/tmp/ev.jsonl`, `cat` into stdout and parsed by carving stdout delimiters (`execute()`) | Host collects the log after container exit through a host-created per-attempt channel (§8.A); unparseable/truncated ⇒ `INCONCLUSIVE`; sensor trust level is explicit (§8.A, DECISION-⑥) |
| `src` Stage II final label = `RuntimeFinalVerdictV2` from Host Evidence Gate + Critique + Evaluation `assessment` (`CONFIRMED_CLAIM`) | Oracle verdict is the sole confirmation authority; Evaluation has no `assessment`/verdict |
| `ExecutionResultV1` = BASELINE+PROOF case results with `runtime_events`; no IAST trace | `ExecutionOutputV2` carries `iast_trace` |
| Evaluation input may be built from execution output alone | `EvaluationInputV2` unconstructible without `oracle_verdict` |
| Historical c3 XXE: oracle `CONFIRMED_BY_INSTRUMENTATION`, Evaluation agent `FAILED` ⇒ halt bottleneck | Final = CONFIRMED (oracle-owned) |

## 4. 계약 (Contracts)

All models extend `Stage2WireModel` (strict, frozen, `extra="forbid"`). Wire types registered under `schemas/` and
validated on load. Bounds below are normative.

### 4.1 `IastEventV1`

| Field | Type / bound | Meaning |
| --- | --- | --- |
| `version` | literal `iast-event-v1` | |
| `sink` | str ≤128 (e.g. `sqlite3.Cursor.execute`) | fully-qualified sink |
| `reached` | bool | sink was invoked |
| `has_marker` | bool | the attack marker is present in the tainted argument |
| `marker_sanitized` | bool | a sanitizer/guard transformed the marker before the sink |
| `sink_suppressed` | bool | host safety layer recorded but did not perform the call (outbound/exec sinks) |
| `arg_excerpt` | str ≤160, redacted | bounded excerpt; never authority |
| `seq` | int 1..256 | monotonically increasing (replaces wall-clock `ts` as ordering authority) |
| `ts` | float | informational only |

**Contract conflict (resolved here):** the design backlog names the field `neutralized` with meaning "sanitizer changed
the marker" (⇒ `REFUTED`). The existing shim (`evaluation/three_layer_poc/iast/sitecustomize.py`) uses `neutralized`
for "call suppressed for safety", which is *not* evidence of refutation. Reusing the name would turn every suppressed
RCE/SSRF hit into a false `REFUTED`. The contract therefore uses two fields; the shim must emit both
(`neutralized` ↦ `sink_suppressed`, `preview` ↦ `arg_excerpt`; `marker_sanitized` defaults `false` for the current
shim, which has no sanitizer detector). Shim change is implementation work, not part of this spec change.

### 4.2 `ConfirmationInputV1`

| Field | Type | Notes |
| --- | --- | --- |
| `version` | literal `confirmation-input-v1` | |
| `candidate_id` | Identifier | |
| `vuln_class` | closed enum (`VulnClass`) | from recipe vocabulary |
| `expected_sink` | str ≤128 | from design ④ recipe; temporary `_IAST_SINK_BY_CLASS` (DECISION-②a) |
| `marker` | str 8..64, benign unique | injected by Planner PoC; verified present in the admitted action |
| `oracle_mode` | `iast_sink | reflection | marker_file | oob_callback | timing` | only `iast_sink`, `reflection` implemented |
| `execution_output` | `ExecutionOutputV2` | context; **not authority** except `iast_trace` / `response_body` for the mode |
| `baseline_iast_trace` | tuple[`IastEventV1`] ≤64 \| null | benign no-marker control; required for `iast_sink` (null ⇒ rule 2 `TRACE_INCOMPLETE`) |
| `admitted_action_hash` | CanonicalHash | hash of the host-admitted action (route + `user_input`); the marker presence in it is re-checked by the host (§8.3) |
| `attempt_no` / `attempt_budget` | int ≥1 / int 1..3 | `attempt_budget` = effective cap (DECISION-③b, clamped to approval `max_attempt_no`) |
| `attempt_history` | tuple[`AttemptRecordV1`] ≤3 | prior attempts of this candidate: `{attempt_no, route_validation: APPROVE\|REVISE\|REJECT_UNSAFE, trace_complete: bool, reason_code}`; host-recorded, never model-authored |

`iast_trace` lives inside `execution_output`; there is exactly one copy (no separate parallel field) so the oracle
cannot be handed a trace disjoint from the execution it judges. `input_hash` covers **every** field above, including
`attempt_history`, `attempt_budget` and `admitted_action_hash`; no field the verdict depends on is outside the hash.

### 4.3 `ConfirmationVerdictV1`

| Field | Type |
| --- | --- |
| `version` | literal `confirmation-verdict-v1` |
| `candidate_id` | Identifier |
| `verdict` | `CONFIRMED | REFUTED | INCONCLUSIVE | UNOBSERVABLE` |
| `mechanism` | `CONFIRMED_BY_INSTRUMENTATION | CONFIRMED_BY_REFLECTION | CONFIRMED_BY_MARKER_FILE | CONFIRMED_BY_OOB | null` |
| `matched_event` | `IastEventV1 | null` |
| `reason_code` | closed enum, §5.2 |
| `input_hash` | CanonicalHash of the full `ConfirmationInputV1` (incl. `attempt_history`, budget fields) |
| `issued_by` | literal `"confirmation_oracle"` |
| `sensor_trust` | `IN_PROCESS_UNATTESTED \| ATTESTED` — trust level of the evidence behind the verdict (§8.A); only `IN_PROCESS_UNATTESTED` exists until the ⑥ host-attested-sensor roadmap lands (⑥ owner-RESOLVED = unattested accepted + this label mandatory) |

Validator: `mechanism` and `matched_event`/reflection evidence non-null **iff** `verdict == CONFIRMED`;
`reason_code` must belong to the verdict's allowed set (§5.2). `issued_by` is a `Literal` with a single value and is
**never a constructor input in agent-reachable code**: instances are produced only by
`confirmation_oracle.decide()` via a module-private factory (see I1 enforcement). A capability token/`Literal`
only blocks accidental construction and model-output parsing; it is **not** proof of authority against code running
in the host process. Authority proof is the host registry reference of §4.5.

### 4.4 `ExecutionOutputV2` (deterministic tool; LLM calls = 0)

`actions_ran: int 0..64`, `final_status: ok|error`, `raw_output: str ≤16 KiB (final action, or first failure)`,
`response_body: str ≤16 KiB` (reflection mode), `error: str | None ≤512`, `iast_trace: tuple[IastEventV1] ≤64`,
`iast_trace_truncated: bool`, `exit_code: int`. Invariant: `final_status == "error" ⇒ error is not None`.

### 4.5 `EvaluationInputV2` and the host-issued verdict reference

The public `input_hash` plus a private factory does not prove that a verdict was issued by the oracle for *this*
execution, and `execution_result` alone cannot reconstruct the candidate/class/marker/baseline/budget the oracle
judged. The binding is therefore a host-held registry, not a hash a caller can recompute:

- The host loop controller (trusted code, never model-reachable) calls `decide(ConfirmationInputV1)`; the result is
  stored in a host-side `OracleVerdictRegistry` keyed by `(run_id, candidate_id, attempt_no)` together with the full
  `ConfirmationInputV1` and its `input_hash`. The registry is append-only per key; a second `decide()` for the same
  key with a different input is an error (`BOUNDARY_FAILURE`).
- `EvaluationInputV2 = {action_taken, execution_result: ExecutionOutputV2, confirmation_input: ConfirmationInputV1,
  oracle_verdict: ConfirmationVerdictV1, oracle_verdict_ref: OracleVerdictRefV1, prior_attempt_summaries}`.
  `oracle_verdict` and `confirmation_input` are required, no default. `OracleVerdictRefV1 = {run_id, candidate_id,
  attempt_no, input_hash}` is issued by the registry only.
- Validator (host side, `verify_for_evaluation()`): (1) `oracle_verdict.issued_by == "confirmation_oracle"`;
  (2) `hash(confirmation_input) == oracle_verdict.input_hash == oracle_verdict_ref.input_hash`;
  (3) `confirmation_input.execution_output == execution_result`; (4) the registry holds exactly this
  `(ref → verdict, input)` pair. Failing any ⇒ `ValidationError`/`BOUNDARY_FAILURE`; no fallback.
  Because the full input is carried and re-hashed, I3 binding is a real recomputation, not a trust in a public hash.
- Scope of the guarantee: it defeats model output, container output and stale/foreign verdicts. It does not defend
  against malicious code inside the host process (out of the threat model; covered by repository review and the static
  tests T-I1c).

### 4.6 `EvaluationOutputV2` (advisory)

`summary: str ≤256`, `deviation_analysis: str ≤256`, `next_hint: str ≤256` (one sentence),
`loop_signal: halt|replan|escalate`. **No** `verdict`, `assessment`, `label`, `confirmed*` or severity field
(`extra="forbid"` + structural test). `loop_signal` is not model-authored: the host sets it from the oracle verdict
(§6) and a validator rejects any value inconsistent with `oracle_verdict` and the budget state when both are present in
the enclosing `LoopStepV2` record (§4.7). The model's free text cannot change it.

### 4.7 Terminal composition

`LoopStepV2 = {attempt_no, validation, execution_output, confirmation_input, oracle_verdict, oracle_verdict_ref,
evaluation_output}`. Final candidate label is derived by the C4 composition function with the oracle verdict as the
sole confirmation input **per DECISION-⑤ = Option A + 2-field split** (§9.3, owner-RESOLVED 결정잠금 2026-11-13 §2).
`RuntimeFinalVerdictV3` is emitted (additive to the legacy `RuntimeFinalVerdictV2` 3-label path): confirmation label is
oracle-owned and never promoted/demoted; human routing lives in the orthogonal `review_disposition` field.

## 5. 4-verdict 규칙 (Decision rules)

### 5.1 Rules (`iast_sink` mode, evaluated in order, first match wins)

1. `oracle_mode` not implemented for `vuln_class` (RCE classes `cmdi`, `unsafe_code_exec`, `deserialization`;
   unknown class; no `expected_sink`) ⇒ `UNOBSERVABLE / NO_INSTRUMENTATION_FOR_CLASS` (unimplemented mode ⇒
   `MODE_NOT_IMPLEMENTED`).
2. `iast_trace_truncated`, trace unparseable, `baseline_iast_trace` null, or `final_status == "error"` before the sink
   could be observed ⇒ `INCONCLUSIVE / TRACE_INCOMPLETE` (never `REFUTED`: absence of evidence from a broken probe is
   not refutation).
3. Baseline control reaches `expected_sink` **with** the marker (marker leaks without attack) ⇒
   `INCONCLUSIVE / BASELINE_CONTAMINATED`.
4. Exists event matching `expected_sink` with `reached ∧ has_marker ∧ ¬marker_sanitized` ⇒
   **`CONFIRMED / SINK_REACHED_WITH_MARKER`**, mechanism `CONFIRMED_BY_INSTRUMENTATION`.
5. Exists matching event with `reached ∧ (marker_sanitized ∨ ¬has_marker)` and no event satisfying rule 4 ⇒
   `REFUTED / MARKER_NEUTRALIZED` (sanitized) or `REFUTED / MARKER_ABSENT_AT_SINK`.
6. No event matches `expected_sink` (rules 1–3 did not fire, so trace complete and probe healthy):
   - **6a (exhaustive refutation)** — if `attempt_no == attempt_budget` ∧ every record in `attempt_history` has
     `route_validation == APPROVE` ∧ `trace_complete == true` (and none ended `BASELINE_CONTAMINATED`) ⇒
     `REFUTED / SINK_NOT_REACHED_EXHAUSTIVE` (prevents declaring a false positive from payload/route failures).
   - **6b** — otherwise `INCONCLUSIVE / SINK_NOT_REACHED` (retry-eligible; **not** `REFUTED`).

Priority between 6a and budget exhaustion: the oracle evaluates 6a *inside* `decide()` on the final attempt, so an
exhaustive `REFUTED` is reachable and wins over the halt machine's budget `escalate` (§6), which applies only to
`INCONCLUSIVE` results. An `INCONCLUSIVE` at the limit (any reason other than a 6a-qualifying run, e.g. a prior
attempt was `REVISE`/`TRACE_INCOMPLETE`) ends in `escalate`, never `REFUTED`. 6a is the only path from "no event
observed" to `REFUTED`.

Sink match: exact fully-qualified-name equality or a recipe-declared suffix; the legacy substring match
(`"open" in sink`) is allowed only for the temporary `_IAST_SINK_BY_CLASS` source and is flagged
`SINK_MATCH_LEGACY_SUBSTRING` in the host log.

`reflection` mode: `CONFIRMED / REFLECTED_ACTIVE_MARKUP` (`<script>{marker}</script>` verbatim in `response_body`,
mechanism `CONFIRMED_BY_REFLECTION`) else `REFUTED / REFLECTION_ESCAPED` only if the response was received; no
response ⇒ `INCONCLUSIVE / TRACE_INCOMPLETE`. Carries the existing behavior of `oracle()`.

### 5.2 Closed `reason_code` by verdict

| Verdict | Allowed `reason_code` |
| --- | --- |
| `CONFIRMED` | `SINK_REACHED_WITH_MARKER`, `REFLECTED_ACTIVE_MARKUP` |
| `REFUTED` | `MARKER_NEUTRALIZED`, `MARKER_ABSENT_AT_SINK`, `REFLECTION_ESCAPED`, `SINK_NOT_REACHED_EXHAUSTIVE` |
| `INCONCLUSIVE` | `SINK_NOT_REACHED`, `TRACE_INCOMPLETE`, `BASELINE_CONTAMINATED` |
| `UNOBSERVABLE` | `NO_INSTRUMENTATION_FOR_CLASS`, `MODE_NOT_IMPLEMENTED` |

Mapping from legacy strings: `CONFIRMED_BY_INSTRUMENTATION` → `CONFIRMED`+mechanism; `NOT_REACHED` →
`INCONCLUSIVE/SINK_NOT_REACHED`; `UNSUPPORTED_HERE` → `UNOBSERVABLE`; reflection `REFUTED` → `REFUTED/REFLECTION_ESCAPED`.

`CONFIRMED` here means `tainted_reaches_sink` (design ④ tier B). `working_exploit` (tier C) is a future optional
promotion, not asserted by this unit.

## 6. 권위 불변식 (Authority invariants) and halt machine

```
I1. Final verdict = issued_by == "confirmation_oracle" only.
I2. EvaluationOutput has no verdict field (advisory only).
I3. EvaluationInput requires the full ConfirmationInput + oracle_verdict + host-issued registry ref; stdout/stderr/exit alone cannot construct it — schema-level, re-verified against the registry (§4.5).
I4. halt is oracle-owned: CONFIRMED|REFUTED→halt; INCONCLUSIVE→replan(budget); UNOBSERVABLE→escalate(human).
    `halt` stops the *loop*; a halted oracle terminal verdict is label-final (DECISION-⑤ = Option A, owner-RESOLVED, §9.3); `review_disposition` routes human review after loop end without changing the label.
```

### Enforcement (structural, not by convention)

- **I1:** (a) `ConfirmationVerdictV1` constructible only through `confirmation_oracle.decide()` — guarded by a
  module-private capability token (blocks accidental construction/model-output parsing; **not** a proof against host
  in-process code); model-output parsing paths (`EvaluationOutputV2`, Planner output, Critique output) contain no field
  of this type and are `extra="forbid"`. (b) The C4 composition accepts a confirmation only through
  `OracleVerdictRegistry` lookup (§4.5) with the full `ConfirmationInputV1` re-hashed; an `assessment ==
  CONFIRMED_CLAIM` from any agent is ignored for labeling. (c) Static test: no module outside `confirmation_oracle/`
  assigns `issued_by` or calls the private factory.
- **I2:** schema field-set test on `EvaluationOutputV2` (no name in `{verdict, label, assessment, confirmed, status}`).
- **I3:** `EvaluationInputV2.oracle_verdict` / `confirmation_input` / `oracle_verdict_ref` have no default and no
  `Optional`; `model_validate` of a payload lacking them fails. Registry-backed binding in §4.5.
- **I4:** `loop_signal` is a pure function `derive_loop_signal(verdict, budget_state)`; the only place it is computed.

### halt state machine

```
oracle.verdict      → loop_signal   state change
CONFIRMED           → halt          loop stops; label-final CONFIRMED (⑤=A, §9.3); review_disposition routed after halt
REFUTED             → halt          loop stops (incl. 6a exhaustive; decided inside decide(), before budget check)
INCONCLUSIVE        → replan        budget_used[class] += 1;
                      if budget_used[class] >= budget_limit[class] → escalate (demote)
UNOBSERVABLE        → escalate      human queue; no automatic retry
```
Loop terminal signals: `halt`, `escalate`; the final candidate label additionally depends on §9.3. `replan` is the only non-terminal signal. Budget exhaustion on `INCONCLUSIVE`
ends as `escalate` with `reason_code` preserved (never converted to `REFUTED`, except the §5.1-6 exhaustive rule).
A boundary failure (provider/host error) yields no oracle verdict and therefore no loop_signal from this machine;
it keeps the existing `BOUNDARY_FAILURE`/`HOST_BLOCKED` terminals.

## 7. 데이터 흐름 (Data flow)

```
Planner (LLM, proposes action+marker)
  → Validation (deterministic syntax/symbol; light route/precondition judgement)   [DECISION-③a]
  → Execution (deterministic tool, docker --network=none, LLM calls = 0)
        → host collects IAST log after container exit via host channel (§8.A)
        → ExecutionOutputV2 { raw_output, response_body, iast_trace }
  → host loop controller builds full ConfirmationInputV1 (candidate, class, marker, baseline, attempt_history, budget)
  → confirmation_oracle.decide() → ConfirmationVerdictV1; stored in OracleVerdictRegistry → OracleVerdictRefV1
  → Evaluation (LLM, advisory) input = EvaluationInputV2(confirmation_input + oracle_verdict + ref required)
        → EvaluationOutputV2 { summary, deviation_analysis, next_hint, loop_signal(host-derived) }
  → loop controller: halt | replan(budget) | escalate
```
The oracle runs *before* Evaluation; Evaluation can read but cannot alter the verdict. Provenance `CONFIRMED` for graph
write-back is issued with principal `confirmation_oracle` (design ① authority table).

## 8. 보안 불변식 (Security invariants)

1. Probe safety unchanged: outbound/exec sinks recorded then suppressed; `--network=none`; `--rm`; shim mounted `:ro`.
2. The oracle consumes only host-collected artifacts. Container-authored text (`raw_output`, `response_body`,
   `arg_excerpt`) is untrusted data; it is never interpreted as a verdict and never reaches an LLM prompt unredacted
   as instruction. Application stdout is never parsed for IAST events (replaces delimiter-carving for the product
   path); collection rules and residual risk are in §8.A.
3. Marker integrity: marker generated/bound by the host per attempt; verdict requires the same marker in the admitted
   action (existing `deterministic_validate` check) — prevents pre-existing-content false confirms.
4. Execution module has no import of any provider/model module and performs no model call (static check, §10).
5. `issued_by` forgery resistance per I1 enforcement; registry-bound `input_hash` (§4.5) prevents replay across candidates/attempts.
6. Redaction: `arg_excerpt` bounded and redacted before storage/logging.
7. No new external side effects; no credentials; no production calls.

### 8.A Sensor trust boundary and safe collection

**Threat model.** The IAST shim (`sitecustomize`) runs *inside the target process*. The target process, and any
payload that reaches code execution in it, has the same privileges as the sensor: it can write the log file, call
the recording function, or suppress events. A log the host merely reads from a dedicated path is therefore **not**
attested — the path alone gives neither provenance nor integrity against such a target. Without an out-of-process
sensor, `CONFIRMED` evidence is only as strong as the target's inability to forge it.

**Mandatory host-side collection rules (baseline, no new trust claimed):**
1. Per-attempt fresh host-created directory, mounted as the log sink only; never reused across attempts; no other
   host paths mounted writable.
2. The host reads the log only **after container exit/kill** (never live), opening with `O_NOFOLLOW`, regular file
   only, `fstat` size ≤ bound (e.g. 64 KiB) before read; larger ⇒ truncated + `iast_trace_truncated`.
3. Strict per-line parse into `IastEventV1`; unknown field, bad type, non-monotonic or duplicate `seq`, `seq` gap, or
   >256 lines ⇒ whole trace `TRACE_INCOMPLETE` (fail closed, never partially trusted).
4. Host-generated per-attempt nonce echoed in a header record is **integrity hygiene only** (detects stale/foreign
   logs); it is readable by the target and must not be described as authentication.
5. `baseline_iast_trace` is collected from a separate benign request in the same attempt; a log whose baseline trace
   already contains the attack marker is `BASELINE_CONTAMINATED`, which also catches log-pre-seeding by payload data.
6. `sensor_trust` on every verdict is `IN_PROCESS_UNATTESTED`; reports must surface it next to `CONFIRMED`.

**Not guaranteed:** a payload that achieves arbitrary code execution inside the target before the sink can forge a
sink event and obtain a false `CONFIRMED`. RCE classes are `UNOBSERVABLE` here (②b), which removes the most direct
route but not data-only forgery via a vulnerable-class chain. Closing this requires an out-of-process or
host-attested sensor (e.g. host-side tracer/sidecar writing to a channel the target cannot open) — a design choice
with cost and security implications, resolved as **DECISION-⑥ = `IN_PROCESS_UNATTESTED` accepted** (owner-RESOLVED
결정잠금 §1): the in-process sensor is accepted as the basis of `CONFIRMED` **provided every verdict exposes
`sensor_trust`**; the host-attested sensor is a roadmap item, not a blocker. No result produced under
`IN_PROCESS_UNATTESTED` may be presented as host-attested confirmation until that roadmap lands.

## 9. WI-04 경계 및 마이그레이션 (Boundary and migration)

### 9.1 Module boundary

`src/agent_workflow/stage_ii/confirmation_oracle/` contains: `contracts.py` (§4 models), `decide.py` (§5, pure,
no I/O), `iast_log.py` (bounded parser for the IAST artifact), `sinks.py` (temporary `_IAST_SINK_BY_CLASS`).
Import direction (import-linter, added with the boundary): `confirmation_oracle` may import `stage_ii.contracts`
primitives and `domain.hashing` only (the registry and loop controller live outside it, in `runtime_loop`); it must **not** import `stage_ii.*provider*`, `model_boundary`, `prompting`,
`openai_provider`, `runtime_loop`, or any agent module. `src.* → evaluation.*` stays forbidden (WI-01).
`evaluation/four_agent_loop/execution_oracle.py` keeps `deterministic_validate`/`execute` for the research harness and
becomes a thin caller; its `oracle()` re-exports from `confirmation_oracle` behind a `DeprecationWarning` shim for one
release (no importer is rewritten at once). `execute()` is changed to the §8.A host-collected channel for the product path
(the research-harness stdout carving stays only behind the shim). Order dependency: WI-01 first, so the new module never needs a
`src → evaluation` import.

### 9.2 Contract mapping (current → target)

| Current | Target | Change | Conflict |
| --- | --- | --- | --- |
| `ExecutionResultV1` (BASELINE/PROOF `case_results`, `runtime_events`) | `ExecutionOutputV2` (+`iast_trace`) | additive wrapper; `V1` retained as the Runner's internal case record; V2 is the loop-facing projection | Low: V1 `min_length=2` cases; V2 is a projection, so no V1 field changes |
| `EvaluationOutputV1.assessment` ∈ `CONTINUE/CONFIRMED_CLAIM/SUPPORTED_CLAIM/NOT_TRIGGERED_CLAIM/CONTRADICTED_CLAIM/BLOCKED_CLAIM` | removed in `EvaluationOutputV2`; replaced by host-derived `loop_signal` | **breaking for the V3 path**; V1 stays valid for the legacy path until retired | **Yes** — `CONFIRMED_CLAIM` conflicts with I1/I2 intent; `V1` also drives `RuntimeLoopOutcomeV1.terminal_evaluation` |
| `EvaluationOutputV1.expectation_match/reachability/impact/failure_class/evidence_event_refs` | dropped from V2 (derived facts now come from oracle `reason_code`/events) | information loss accepted for V2; V1 consumers untouched | Medium: Host Evidence Gate floors read these |
| `ValidationDecisionV2` (`APPROVE/REVISE/REJECT_UNSAFE`, `issue_codes`) | kept; extended with route/precondition issue codes (DECISION-③a) | enum extension = public contract amendment, **separate follow-up** | Low |
| `RuntimeLoopOutcomeV1` (`terminal_evaluation: EvaluationOutputV1`, `TERMINAL_CLAIM/HOST_BLOCKED/BOUNDARY_FAILURE`) | new `RuntimeLoopOutcomeV2` embeds `oracle_verdict` + `loop_signal`; `V1` unchanged | additive | **Yes**: `validate_terminal_outcome` forbids terminal `CONTINUE/BLOCKED_CLAIM`; V2 needs its own validator |
| `RuntimeFinalVerdictV2.label` ∈ `CONFIRMED/REFUTED/INCONCLUSIVE` (3) and `RuntimeVerdictV1` 7 labels | label `CONFIRMED` requires oracle `CONFIRMED`; `UNOBSERVABLE` has no current label | `RuntimeFinalVerdictV3` adds the 4th value + orthogonal `review_disposition` | **Yes**: the 4-verdict set differs from today's 3-label C4 output — DECISION-⑤ = A owner-RESOLVED (§9.3) |
| IAST shim event / `/tmp/ev.jsonl` | `IastEventV1`; artifact path | shim emits renamed fields | **Yes**: `neutralized` semantics (§4.1) |

### 9.3 Final verdict composition — **owner-RESOLVED (결정잠금 2026-11-13 §2: Option A + 2-field split)**

owner 결정: **Option A (no demotion) + verdict/review 2필드 분리.** The agent≠evidence invariant means an agent "cannot
mint `CONFIRMED`", not "cannot route a confirmed finding to a human"; the two concerns are separated into orthogonal fields:

```python
class RuntimeFinalVerdictV3(frozen):
    candidate_id: Identifier
    confirmation_verdict: ConfirmationVerdictV1          # oracle-owned, immutable. CONFIRMED/REFUTED/INCONCLUSIVE/UNOBSERVABLE
    review_disposition: Literal["AUTO", "NEEDS_REVIEW"]  # orthogonal; human-review routing only
    review_reason_codes: tuple[str, ...]                 # host-deterministic codes from Critique/Evidence Gate (no LLM judgment)
```

Rules:
- **Final confirmation label = `confirmation_verdict.verdict` (oracle).** Agent, Critique and Evidence Gate can
  neither **promote nor demote** this value (I1 holds). `assessment == CONFIRMED_CLAIM` and similar agent claims have
  zero effect on the label. The prior `CRITIQUE_DOWNGRADE → NEEDS_REVIEW` path no longer changes the verdict.
- **`review_disposition` does not change the verdict.** Only host-deterministic codes may raise it to `NEEDS_REVIEW`,
  meaning "confirmation stands, but a human should review severity/context once". `CONFIRMED + NEEDS_REVIEW` is a valid
  state (confirmed, pending human review).
- **Loop termination (routing per I4/§6, unchanged):** the loop ends on any oracle terminal verdict, but the loop
  signal differs — `CONFIRMED`/`REFUTED` → `halt`; `UNOBSERVABLE` → `escalate` (human queue, mandatory, never `halt`);
  `INCONCLUSIVE` → `replan` within budget then `escalate`. For every terminal verdict the confirmation label is final
  regardless of signal, and `review_disposition` is applied **after** loop termination, so it never overrides the
  `halt`/`escalate` routing nor the oracle label.
- `RuntimeFinalVerdictV2` (3 labels) is unchanged on the legacy path; V3 adds the 4th `UNOBSERVABLE` (additive). Legacy V1
  behavior is not modified by this unit.
- Consequently the "final `CONFIRMED` iff oracle `CONFIRMED`" claim and the `T-XXE` final label now hold **unconditionally**.

### 9.4 Allowed changes and ownership (replaces "no `.py` outside the module")

The V3 path needs new loop contracts, verdict integration and an execution path, so code changes are allowed outside
the new module, each limited to the named purpose (V1 behavior stays pinned by its existing tests):
- `src/agent_workflow/stage_ii/confirmation_oracle/` (new; all contracts, `decide`, `iast_log`, `sinks`, registry types).
- `src/agent_workflow/stage_ii/runtime_loop.py`: V3 loop controller — build `ConfirmationInputV1`, call `decide()`,
  registry write, `derive_loop_signal`, budget clamp, `RuntimeLoopOutcomeV2`; additive, V1 classes untouched.
- `src/agent_workflow/stage_ii/verdict.py` (+ `contracts.py`/`product_contracts.py` if the `V3` label needs it): final
  composition per §9.3 (⑤ = A owner-RESOLVED); additive `RuntimeFinalVerdictV3` (confirmation_verdict + review_disposition).
- Execution path producing `ExecutionOutputV2` (`runtime_v3_execution.py`/`docker_*` adapters as the code shows) with
  the §8.A collection; no model import.
- `evaluation/three_layer_poc/iast/sitecustomize.py` (field rename/split, log header) and
  `evaluation/four_agent_loop/execution_oracle.py` (shim).
- `schemas/` registry, import-linter config, structure docs, tests.
Any other `.py` change requires amending this section first.

## 10. 에러 동작 (Error behavior) / 테스트 시나리오

### Error behavior
- Unparseable/oversize IAST log ⇒ `INCONCLUSIVE/TRACE_INCOMPLETE`; oversize is truncated at the bound and flagged,
  never silently dropped.
- Missing `oracle_verdict` for Evaluation ⇒ construction error (`ValidationError`), no fallback to a stdout-only mode.
- Oracle internal exception ⇒ no verdict; loop ends `BOUNDARY_FAILURE` (fail closed; never defaults to `CONFIRMED`).
- Unknown `vuln_class` / `oracle_mode` ⇒ `UNOBSERVABLE`.
- Budget exhausted on `INCONCLUSIVE` ⇒ `escalate`; budget exhausted with a 6a-qualifying history ⇒ `REFUTED` (exhaustive) ⇒ `halt`.
- Registry mismatch / second differing `decide()` for the same key ⇒ `BOUNDARY_FAILURE`.

### Test scenarios (all offline; deterministic; no provider call)

| ID | Scenario | Pass condition |
| --- | --- | --- |
| T-I1a | Agent-authored text/JSON claims `CONFIRMED` / `CONFIRMED_CLAIM`; no oracle event | candidate label ≠ `CONFIRMED`; model parse of `ConfirmationVerdictV1` from agent output rejected |
| T-I1b | Hand-construct `ConfirmationVerdictV1(issued_by=…)` outside `decide()` | rejected / not constructible without capability token |
| T-I1c | AST test: no assignment of `issued_by` outside `confirmation_oracle/` | 0 hits |
| T-I2 | Field-name set of `EvaluationOutputV2` | contains none of verdict-like names; extra key rejected |
| T-I3a | `EvaluationInputV2` with stdout/stderr/exit only | `ValidationError` |
| T-I3b | `oracle_verdict.input_hash` ≠ hash of the paired `confirmation_input`, or ref not in registry, or `confirmation_input.execution_output` ≠ `execution_result` | `ValidationError` |
| T-BIND | verdict from candidate A / attempt 1 attached to candidate B / attempt 2 with self-consistent public fields | rejected (registry key mismatch) |
| T-I4 | Table-driven `derive_loop_signal` for 4 verdicts + budget edge + exhaustive REFUTED | matches §6 exactly; `INCONCLUSIVE` at limit ⇒ `escalate`; exhaustive `REFUTED` ⇒ `halt` |
| T-XXE | c3 regression: oracle trace has `lxml.etree.fromstring` event with marker; Evaluation advisory output = "failed/not matched" | oracle `CONFIRMED`; loop_signal `halt`; final label `CONFIRMED` **unconditional** (⑤=A owner-RESOLVED); `review_disposition` may be `AUTO` or `NEEDS_REVIEW` without changing the label |
| T-RCE | `cmdi`/`deserialization` class with suppressed-sink event | `UNOBSERVABLE/NO_INSTRUMENTATION_FOR_CLASS` (no false CONFIRMED) |
| T-SUPP | event with `sink_suppressed=true`, `marker_sanitized=false` | not treated as `REFUTED` |
| T-BASE | baseline control also carries marker at sink | `INCONCLUSIVE/BASELINE_CONTAMINATED` |
| T-NOREACH | no matching event, healthy trace | `INCONCLUSIVE/SINK_NOT_REACHED`, not `REFUTED` |
| T-FORGE | app stdout prints forged IAST-looking lines / "CONFIRMED" | verdict unchanged (stdout never parsed) |
| T-FORGE2 | target writes malformed/oversize/symlinked/non-monotonic-`seq`/pre-seeded (marker already in baseline) log into the sink dir | `TRACE_INCOMPLETE` or `BASELINE_CONTAMINATED`; never `CONFIRMED`; symlink not followed |
| T-FORGE3 | target forges a *well-formed* matching sink event (documented residual) | test asserts verdict carries `sensor_trust=IN_PROCESS_UNATTESTED` and report surfaces it; ⑥ owner-RESOLVED = unattested accepted + label mandatory, host-attested sensor is roadmap |
| T-EXH | final attempt, no event, all prior attempts `APPROVE`+`trace_complete` | `REFUTED/SINK_NOT_REACHED_EXHAUSTIVE`, `halt` |
| T-EXH2 | same but a prior attempt `REVISE` or `TRACE_INCOMPLETE` | `INCONCLUSIVE/SINK_NOT_REACHED` then `escalate` (never `REFUTED`) |
| T-EXEC0 | AST/import scan of Execution module and its transitive src imports | zero provider/model/prompting imports; zero model-call sites |
| T-BOUND | import-linter: `confirmation_oracle` forbidden imports; `src→evaluation` | passes |
| T-SHIM | legacy `execution_oracle.oracle` import | works, emits `DeprecationWarning`, same verdict mapping |

## 11. DECISIONs

| ID | Decision | Resolution | Rationale / status |
| --- | --- | --- | --- |
| ②(a) | `expected_sink` source | **RESOLVED:** design ④ recipe is the target source; until it lands, `_IAST_SINK_BY_CLASS` (moved to `confirmation_oracle/sinks.py`) is the temporary source, flagged `SINK_MATCH_LEGACY_SUBSTRING` | Backlog recommendation. Substring `"open"` is over-broad (matches any sink containing `open`); the flag keeps the debt visible and recipe-supplied sinks must use exact/suffix match |
| ②(b) | RCE-class handling | **RESOLVED:** return `UNOBSERVABLE` (`NO_INSTRUMENTATION_FOR_CLASS`); no `CONFIRMED` | Safe default (no fake CONFIRMED). Note the shim already records suppressed RCE sinks and the 2026-11-09 amendment reports 4/4 instrumentation confirms — enabling tier-B for suppressed-sink classes is a later amendment gated on the recipe's `confirmed_meaning` and an explicit owner decision; not enabled here |
| ③(a) | Validation placement | **RESOLVED:** syntax/symbol checks deterministic; only route/precondition judgement lightweight; extend `ValidationDecisionV2` issue codes | Matches existing deterministic `deterministic_validate`; enum extension is a separate public-contract amendment (not in this change) |
| ③(b) | INCONCLUSIVE budget | **RESOLVED:** default 3 per class, then `escalate` | Consistent with existing `RuntimeApprovalV2.attempt_no/max_attempt_no ≤ 3`; per-class override only via recipe, never above approval `max_attempt_no`. (`ProgramLoopPolicy.max_attempts` default 4 must be clamped to the approval bound in the V3 path.) |
| ⑤ | demotion of oracle `CONFIRMED`; terminal meaning of `halt`; 4th verdict `UNOBSERVABLE`/`V3` | **owner-RESOLVED (결정잠금 2026-11-13 §2): Option A + 2-field split.** No demotion — the confirmation label is `confirmation_verdict.verdict` (oracle), neither promoted nor demoted by Critique/Evidence Gate. Human routing is the orthogonal `review_disposition` (`AUTO`/`NEEDS_REVIEW`) set only by host-deterministic codes. `halt` on an oracle terminal verdict is label-final; `review_disposition` routes after loop end. `RuntimeFinalVerdictV3` emitted (additive, adds `UNOBSERVABLE`). See §9.3. | agent≠evidence = "cannot mint CONFIRMED", not "cannot route to a human"; the 2-field split resolves the I1-vs-`CRITIQUE_DOWNGRADE` conflict |
| ⑥ | Sensor trust (§8.A): is an in-process, unattested IAST sensor acceptable as the basis of `CONFIRMED`? | **owner-RESOLVED (결정잠금 2026-11-13 §1): `IN_PROCESS_UNATTESTED` accepted + label mandatory.** Host-attested/out-of-process sensor is roadmap, **not a blocker**: RCE-class is already `UNOBSERVABLE` (forgery main path removed), residual is narrow, and attestation is a large new component. Every `CONFIRMED` must expose `sensor_trust`; re-examine at financial-grade productization. | Interim rules §8.A stay mandatory; the narrow forgery residual (T-FORGE3) is an accepted, surfaced gap under this decision |

## 설계결정 — **owner-RESOLVED (결정잠금 2026-11-13)**

Both decisions are resolved by the owner. Details in §11 rows ⑤ and ⑥ and §9.3.
1. **DECISION-⑤ (§2 of 결정잠금) — Option A + 2-field split.** No demotion of the oracle verdict; human routing is the
   orthogonal `review_disposition`; `halt` is label-final; `RuntimeFinalVerdictV3` emitted (additive `UNOBSERVABLE`).
2. **DECISION-⑥ (§1 of 결정잠금) — `IN_PROCESS_UNATTESTED` accepted + `sensor_trust` label mandatory.** Host-attested
   sensor is roadmap, not a blocker; no `CONFIRMED` may be presented as host-attested until that roadmap lands.

## 12. 완료 기준 (Completion criteria)

1. Tests T-I1a…T-SHIM (incl. T-BIND, T-FORGE2/3, T-EXH/2) implemented and green; `.py` changes limited to §9.4; V1 path tests unchanged and green.
2. `schemas/` registers all `V1`/`V2` contracts here with load-time validation.
3. Import-linter contracts for §9.1 added in the same change as the boundary.
4. `DeprecationWarning` shim for `evaluation…execution_oracle.oracle`.
5. DECISION-⑤ and DECISION-⑥ are owner-RESOLVED (결정잠금 2026-11-13 §1·§2); the final-verdict composition is implemented
   per §9.3; no `CONFIRMED` is presented as host-attested until the ⑥ roadmap (host-attested sensor) lands.
6. Both living documents updated (see work item); independent Codex review with unresolved Critical/High = 0.
7. Structure authority: `docs/structure/src/` Stage II module page updated for the new authority split; `build_structure_docs.py --check` passes.

## 13. 배치 (Placement)

Depends on WI-01 (no `src→evaluation`), design ① (`Provenance.CONFIRMED` issuer). Consumes design ④ (`expected_sink`).
Parallel with WI-02. Feeds design ⑥ (md boundary) and the `ground_truth` rename.

## Amendment — 2026-11-13: 구현 반영 계약 조정 (owner-RESOLVED 경로 구현·독립 리뷰 C/H=0 중 확정)

기존 조항과 충돌하지 않는 추가·정밀화만. 계약 델타:

- `IastEventV1.ts`는 `int` µs(정규 해시가 float 거부). `ExecutionOutputV2.iast_trace_unparseable` 추가(파싱 실패 ≠ truncation, fail-closed).
- `AdmittedActionV1`(`admitted_action_hash` 해시 소스), `EvaluationAdvisoryDraftV2`(모델이 파싱하는 유일 shape) 추가. `VulnClass`에 `unknown` 멤버(어휘 밖 ⇒ rule 1). `expected_sink` nullable(rule 1 "no expected_sink").
- `OracleMode`에 `unknown` 추가(`VulnClass`와 대칭): 미등록 mode ⇒ `unknown` ⇒ `UNOBSERVABLE/MODE_NOT_IMPLEMENTED` ⇒ `escalate`(§10).
- **§5.1 rule 2 선결조건(§8.A fail-closed 강화):** `CONFIRMED`/`REFUTED`는 `final_status=="ok"` ∧ `exit_code==0`(+ `iast_sink`은 완전 trace ∧ baseline)일 때만. 아니면 sink 매칭이 있어도 `INCONCLUSIVE/TRACE_INCOMPLETE`. ("sink 관측 전 error" 조항 대체.)
- **§8.A 수집 규칙(2):** (a) 실행 스크립트는 `set -euo pipefail`로 모든 단계(baseline/attack 요청·mv·헤더 기록) 실패를 비정상 exit로 충실 전파; (b) `docker run` exit ≠ 0(타임아웃 포함)이면 `docker rm -f` 후 채널 미독취(미수집); (c) baseline/attack 두 요청 기록이 모두 정규파일로 승격됐을 때만 수집(아니면 `TRACE_INCOMPLETE`); (d) baseline 요청 실패 ⇒ baseline 미확립 ⇒ `TRACE_INCOMPLETE`; (e) 앱 레벨 HTTP 응답(500 등)은 trace로 판정, curl 프로세스 실패는 수집 중단으로 구분. 비정상 실행에서 CONFIRMED를 구조적으로 배제.
- baseline은 probe `__iast_installed__` 레코드를 포함해야 함(아니면 `TRACE_INCOMPLETE`). truncated 응답 본문 ⇒ error.
- recipe sink 매칭은 정확 또는 점-멤버 포함(`sqlite3.Cursor` ⊂ `sqlite3.Cursor.execute`).
- `verify_for_evaluation`는 기대 `(run_id, candidate_id, attempt_no)` 키도 받음(T-BIND).

잔존(비차단, 로드맵): T-FORGE3 in-process 위조(⑥ 로드맵); V3 루프의 제품 Docker backend 미연결(포트 주입, 연구 `execute()`는 채널 사용); provenance `(CONFIRMATION_ORACLE, CONFIRMED)` sentinel는 `graph_schema/provenance.py`(§9.4 밖)에서 후속 생성.
