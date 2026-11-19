# Work item — Static Domain Analysis

Risk: **high** (new independent unit; analysis pipeline redesign, Agent/tool authority). State: **SPECIFIED — design approved,
not implemented** (spec r10, amendment APPROVED). Spec: `docs/specs/static-domain-analysis/detailed-spec.md`. Plan:
`docs/plans/static-domain-analysis/README.md`. Branch `feat/pipeline-reset` (post-reset greenfield;
`docs/development/PIPELINE_RESET.md`). Supersedes the `pull-context-pipeline` direction.

## Goal

A static multi-agent vulnerability-candidate analyzer: domain agents (injection / authz / config / logic) each given their
domain threat model as DATA, a Critique that can REJECT (soundly) or grade confidence, output = evidenced ranked candidates,
measured against labels. No dynamic oracle in the core (optional extension, spec §12). Runs on any Python repo where Joern builds.

## Non-goals

Dynamic confirmation / PoC execution (§12), operator UI / Control Room, product service, held-out runs (manifest + confirm
first), other languages. Not a confirmed-exploit tool — candidates for review.

## Acceptance

- [x] Detailed spec with required sections + owner-requirement traceability.
- [x] Independent review gpt-6.1-sol high: r1 REVISE (10) → r2 REVISE (7 partial + 2 new) → r3 REVISE → r4 REVISE → r5 REVISE
  (1 new) → **r6 APPROVE** (no new defects, no Critical/High blockers). Review outputs in coordinator scratchpad (not committed).
- [x] §13 owner decisions recorded (2026-11-17): 3-band confidence; LLM = flow graph-traversal + edge-extension (not dispatch
  classification); L1 = deterministic floor + recon agent + orchestrator (placement/budget allocation, host-owned floor
  reconciliation; ledger enforces, LLM allocates); absence (authz/logic) = structural matchers; dev corpus = RepoPairBench + VulnPy/PyGoat
  reported per-corpus, no VulnPy overfit. Amendment re-reviewed r7→r10 APPROVE (new HIGHs found+closed: inferred-edge cap
  enforcement, G+ refutation asymmetry).
- [ ] M1 is reuse-with-re-contracting, not greenfield: kept machinery (graph.cpg.discovery.collect_inventory=L0, EGV witness.py=G_det
  reachableByFlows, EGV bridge.py=llm_inferred/G+, discover.py=L2 batch, provenance.py+checkers.py=L2′, verify/decide=L3
  scaffold, Crossfile budget.py=ledger, scorer.py=scoring utils) is reused; the new contracts (v2 loader, G_det/G+,
  floor/recon/orchestrator, presence/absence ceilings, barrier validator, ScoringV1 matching, injection threat model) are new.
  See the plan's reuse map. Each reused module gets a test at its new-contract boundary.
- [~] M1 started: **v2 schema/loader + injection threat model landed** — `policy/models_v2.py`, `loader_v2.py`,
  `data/threat-models/injection-sql.json`, 8 new THREAT_MODEL_* fail-closed codes; 23 tests, ruff clean, policy suite 166 green.
- [~] L0 unit 2a landed: **RepoInventoryV1 enumeration floor** — `static_domain/repo_map.py` over `graph/cpg.
  collect_inventory` (complete non-vendor inventory, served/excluded classification, deterministic tree_digest,
  symlink-rejecting); 8 tests, ruff clean. Graph-derived RepoMap fields (entry_points/call_edges from the Joern projection)
  are unit 2b.
- [~] L1a unit 3 landed: **CoverageFloorV1 deterministic floor** — `static_domain/dispatch.py` composes the threat-model
  catalog × L0 inventory into the complete (served file, threat_model) obligation set + seed loci (hint-only; obligation is
  the file) + content hash-check + ReDoS-bounded scan (idioms are trusted data, 측정-13); 24 tests. Reconciliation/orchestrator
  (L1b/L1c) are later units.
- [~] L2′ unit 4 landed: **deterministic grader** — `static_domain/grader.py` reuses provenance.assert_may_issue; witness→
  grade (OBSERVED only on G_det witness, inferred→INFERRED, none→AGENT_PROPOSED), per-grade issuer authority, CONFIRMED
  impossible, ceiling cap, claimed_grade ignored; sanctioned graph/schema consumer; 13 tests.
- [~] L3 unit 5 landed: **Critique decision + confidence (deterministic core)** — `static_domain/critique.py`: ordered
  transition (REJECTED only on refutation + passing validator; absence never rejects), total grade×outcome confidence
  (HIGH only OBSERVED+STANDS, LOW floor), baseline freeze; reject validator itself (G_det/G+) is a later slice; 16-combo
  matrix + tests.
- [~] L4 unit 6 landed: **ScoringV1 (dev-eval tier)** — `evaluation/scoring/static_domain/scoring.py` + CWE helper
  `static_domain/cwe_view1003.py`. Deterministic maximum-cardinality, lexicographically-minimal 1:1 matching
  (greedy+feasibility; verified by sol's exhaustive oracle over 11,060 cases); matchable = domain+file+**entry**+focus∈span
  +View-1003 CWE compat (same/ancestor/descendant; synthetic OTHER-WEAKNESS never unifies); dedup on domain+file+entry+focus
  +cwe-set; unmatched prediction=FP, unmatched label=FN; precision/recall overall + per threshold + per domain (Wilson reuse
  only). Critique ablation: pre (baseline band, incl. REJECTED) vs post (survivors), REJECTED split by pre-arm assignment
  (killed-TP vs killed-FP). Placed in `evaluation/` (not `src/`) so it reuses `Answer_Key_Scoring.scorer.wilson` without an
  src→evaluation layer inversion. 48 tests (38 scoring + 10 CWE); sol 6.1 high r1 (3 High+3 Medium) → r2 clean (0 Critical/High).
  Remaining M1: L2 discovery (EGV+clean-room+traversal), L0 2b graph fields, reject validator, L1b/L1c.
- [~] L2 unit 7 landed: **discovery CandidateV1 contract** — `static_domain/discovery.py`: the typed candidate a
  domain Analyst emits before grading ({id, domain, claim_kind, cwe, entry, focus, claim, cited_loci[+ledger_key],
  unresolved, witness_edges[deterministic|llm_inferred], depends_on_inferred, claimed_grade}). Enforces the
  claim_contract (CLAIM_MUST_CITE roles per kind), depends_on_inferred == any llm_inferred edge, domain↔claim_kind
  coherence (FACET_CLAIM∘DOMAIN_FACET), ledger_key present, claimed_grade a real grade ≠ CONFIRMED; witness-edge
  from/to aliased to the spec JSON. claimed_grade is a request — L2′ caps it (not here). 18 tests; sol 6.1 high r1
  0 Critical/High (2 Medium: spec-JSON alias, domain/claim coherence — both fixed).
- [~] L2 unit 8 landed: **taint-flow projection** — `static_domain/taint_adapter.py` `build_taint_candidate`:
  finding (from LLM `discover`) + traversal witness (Joern `witness`/`bridge`) → validated CandidateV1.
  Deterministic core: derives claimed_grade REQUEST (deterministic path→OBSERVED, llm_inferred edge→INFERRED,
  no path→AGENT_PROPOSED), assigns citation roles by field (not trusted), rejects edges that aren't one
  continuous simple path (`_single_path`, sol-verified over all 2^16 four-node edge sets), and rejects
  finding↔citation location mismatch. Cited loci arrive PRE-METERED (ledger_key from the upstream clean-room
  charge) so the ledger stays evaluation-tier and src keeps no src→evaluation inversion. 15 tests; sol 6.1 high
  r1 0 Critical/High (3 Medium fixed) → r2 clean. REMAINING L2: the gated discover+traversal+budget LOOP
  (EGV `discover` LLM + `strict_room` clean-room + `witness`/`bridge` Joern + Crossfile `Budget` ledger) that
  produces these finding/traversal inputs and owns §8 charging/truncation.
- [~] L3 unit 9 landed: **sanitizer-barrier reject validator (decision core)** — `static_domain/reject_validator.py`:
  `evaluate_sanitizer_barrier(witness)` → the `validator` input `critique.decide_outcome` takes as a seam. PASS
  iff pre-barrier reachableByFlows on G_det is non-empty AND post-barrier paths on G+ are 0; empty pre-barrier →
  UNRESOLVED (vacuous, no witness); surviving path → FAIL (proof/refute asymmetry: refutation must survive all
  of G+, so an llm_inferred bypass → at most WEAKENED). `reject_validator(claim_kind, witness)` dispatches:
  taint_flow→barrier, absence kinds→NOT_APPLICABLE (never REJECTED), insecure_config→NotImplementedError (its
  milestone), unknown→ValueError. The Joern reachableByFlows computation that fills the witness is the gated
  upstream (L0 2b). 12 tests; sol 6.1 high r1 0 findings.
- [~] L0 unit 10 landed: **RepoMapV1 graph-field contract + assembly** — `static_domain/repo_graph.py`
  `build_repo_map`: flattens the unit-2a inventory to the spec's top-level snapshot + input_inventory and
  composes the Joern-projected entry_points/call_edges/security_context into RepoMapV1. Enforces reference
  integrity (entry_points + call-edge callers must name SERVED files; security_context must be present —
  config sites may be non-served; callees unchecked), caller = "file::symbol", frozen count-consistent stats,
  and no duplicate inventory paths. The Joern projection that EXTRACTS the fields is the gated upstream. 17
  tests; sol 6.1 high r1 1 High (spec shape — fixed) + 2 Medium → r2 0 Critical/High (1 Medium dup-paths
  fixed).
- [~] L1 unit 11 landed: **host-owned floor reconciliation** — `static_domain/reconcile.py` `reconcile_floor`:
  at run end, closes every L1a floor obligation with exactly one disposition from the Host's OWN authoritative
  state (FloorOutcomeV1 = completed/partial/dispatched sets), NOT agent self-attestation — completed derives
  from a host-held receipt (byte exposure never counts), dispatched-without-result → failed, never-dispatched
  → deferred. Fail-closed on phantom refs, output-without-dispatch, completed∩partial. Enforces the
  floor-completeness invariant. 12 tests; sol 6.1 high r1 1 High (self-attested completion) + 1 Medium →
  redesigned around host-owned state → r2 0 Critical/High (exhaustive 64 valid / 448 invalid). The recon/
  orchestrator agents that PRODUCE the FloorOutcome are the gated L1b/L1c units.
- [~] L0 2b **Joern projection** landed — `static_domain/joern_projection.py` `build_repo_map_with_joern`: inventory →
  served-Python files staged (bytes re-checked vs content_hash) → one pysrc2cpg CPG + one rule-free fact script via the
  injected JoernExecutor (EGV parse/query pattern; script embedded so it ships) → framework-general rules in Python
  (decorator routes/views/CLI/task/event/hook, WSGI/ASGI app objects + signatures, urlconf/add_route CALLBACK args,
  class views via scoped imports + served-base inheritance, `__main__`/argparse; sink/auth/csrf/config sites) →
  `build_repo_map`. In-repo callee trusted only for receiver-less / own-class `self` calls (Joern name-binds methods).
  Fail-closed coded `JoernProjectionError`: no Joern, parse/query failure or cap, completion-tally mismatch, malformed
  record, CPG file set ≠ staged, Python-unparseable source, any staged module/`def` absent from the CPG (pysrc2cpg
  recovers from syntax errors silently), cross-file attribution, a projected path containing `::` (ambiguous
  `file::symbol`; rejected before Joern runs). Only served `lang=python` files are projected. Rules
  unit-tested over the verbatim real-Joern fact stream of `tests/graph/fixtures/joern_projection_repo`;
  134 offline tests + 2 SDA_JOERN=1 real-Joern tests (passed, Joern 4.0.677); sol 6.1 high r1 REVISE (2 High + 5 Medium + 1 Low)
  → r2 APPROVE (0 Critical/High; gate met) → r3/r4 APPROVE (residual Medium polish) → r5 2 High fixed → r6 confirmed
  them, found 1 High (a class-view factory nested in the callback's arguments was claimed; facts now carry `top` per
  factory call) + 1 Medium (`::` path → uncaught ValidationError), both fixed with regressions.
  Known M1 precision limits (deferred; may miss/mis-bind endpoints, never bypass fail-closed): imports resolved
  file-wide, not lexically; Joern drops the `from . import x` dot, so it can bind a same-named absolute module;
  unresolved positional aiohttp `add_route` reads arg 2, not 3; wrapped callbacks (`partial(view)`,
  `csrf_exempt(V.as_view())`) not claimed.
- [~] L2 **Analysis agent scaffolding** (agent-centric, amendment cl. 1-2/6) — `agents/analysis.py` +
  harness `../specs/platform/static-domain-analysis/harness/injection.md`. `build_analysis_prompt` (harness + threat
  model as JSON data + playbook + read-scope files with content hash and numbered lines; deterministic, path-sorted, no
  added tokens), `parse_analysis_proposals`/`parse_analysis_output` (whole-reply JSON only → `CandidateV1` reused
  exactly, **agent-assigned** grade carried uncapped, aligned `CitationV1`s for the Evidence Verifier; harness derives
  id + `depends_on_inferred`; provisional `ledger_key = sha256:<served hash>`), `run_analysis[_proposals]` (injected
  `LlmFn`, domain pinned to the threat model). Fail-closed coded `AnalysisOutputError` (LLM_FAILED / OUTPUT_MALFORMED /
  OUTPUT_SCHEMA_INVALID / CANDIDATE_REJECTED — rejected candidates reported with raw item + accepted set, never
  dropped). Grounding is NOT done here (Verifier's job). Prompt hardening: read-scope paths printable-only and
  marker-free; non-printable source chars rendered as `⟪U+XXXX⟫` (no fake line breaks / boundaries). 66 fake-LlmFn tests
  (no provider call); static_domain suite 378 passed / 2 opt-in skipped; ruff clean. sol 6.1 high r1 REVISE (2 High:
  duplicate-JSON-key erasure, prompt-boundary impersonation; 2 Medium: uncoded int-limit decode error, raised LLM
  exception) → all fixed with regressions → r2 APPROVE (0 Critical/High, no residuals). Remaining: real strict_room + §8
  ledger wiring, REFINE re-entry, Critique/Orchestrator agents.
- [~] L3 **Critique agent scaffolding** (agent-centric, 결정사항 §3.3, amendment cl. 3/7) — `agents/critique.py` +
  harness `../specs/platform/static-domain-analysis/harness/critique.md` (domain-general). `build_critique_prompt` (harness +
  frozen candidate as ASCII-escaped JSON data + playbook + read-scope files rendered as Analysis renders them; read scope must
  hold every candidate-cited file; deterministic, no added tokens), `parse_critique_output` → `CritiqueResultV1` {verdict ∈
  `state_policy.CritiqueVerdict` exactly, requested_verdict, refutation{bounded mechanism, applicability ALL|SOME|UNKNOWN,
  target_claim, affected_value, rebuttals[support locus → counter_evidence idx]}, counter_evidence: `CitationV1`s, argument,
  reason_code, detail}. **Fail-closed = RETAIN**: never raises on agent output — malformed/schema-invalid/wrong-target/LLM
  failure → `failed` + coded CRITIQUE_* reason. §7 structural binding: `suppress` needs target_claim == candidate claim,
  applicability ALL, counter_evidence only in candidate-cited files with one citation AT the focus line containing
  affected_value, and rebuttals covering every candidate cited locus; else downgraded to `unresolved` + SUPPRESS_* code (agent
  evidence kept for audit). Grounding of counter_evidence is the Verifier's (ungrounded suppress retained by `decide_next`).
  No REJECTED, no deterministic barrier logic. `run_critique` (injected `LlmFn`). 127 fake-LlmFn tests; static_domain suite
  505 passed / 2 opt-in skipped; ruff clean. sol 6.1 high r1 REVISE (1 High: same-file citation could suppress unbound;
  1 Medium: candidate strings could fake prompt sections; 1 Low: model invariants) → fixed → r2 REVISE (1 High: blank
  rebuttal reasons counted as coverage; 1 Medium: result model allowed dangling evidence indexes) → fixed → **r3 APPROVE** (0 Critical/High, no residual Medium). Known limit (amendment §7): a bound + grounded but semantically wrong suppression remains possible (Stage 2 net).
  Remaining: strict_room/ledger wiring, Orchestrator loop.
- [~] L1c **Orchestrator loop** (agent-centric, 결정사항 §3.1/§3.5, amendment cl. 6-10) — `agents/orchestrator.py`
  `run_orchestration(work_units, *, analyze, critique, verify, max_rounds, budget)`: deterministic allocation/drive with
  INJECTED seams (no model judgment in early impl). Coverage-first dispatch (1 budget unit per initial Analysis; unplaced
  → deferred), baseline frozen right after Analysis (identity/claim/agent grade/confidence=None (CandidateV1 has none) +
  original output; baseline grounding = first verify), then per candidate every transition via `state_policy.decide_next`
  only (VERIFY / REFINE_ANALYSIS — 1 budget unit, references only, identity+grade immutable / CRITIQUE once per grounded
  candidate / TERMINAL). Critique results re-validated by `parse_critique_output` (§7 binding); counter-evidence grounded
  before `decide_next` (ungrounded suppress → retained); ungrounded weaken normalized to unresolved (coded). Identifiable
  contract-rejected items (cl. 6) are tracked at `verified`/EVIDENCE_REFERENCE_INVALID and REFINEd or recorded
  inconclusive; only identity-unparseable items fail the unit. Exactly one `TerminalRecordV1` per identifiable candidate
  (cl. 9b/9d fields + frozen_baseline). `FloorOutcomeV1` (dispatched / completed / partial = budget-truncated) feeds
  `reconcile_floor`. Wiring defects (citations misaligned with cited_loci, id outside prefix, domain mismatch, verifier
  crash) fail closed; a REFINE that drops a frozen support locus cannot later be suppressed (retained). 59 fake-seam tests
  (no provider call); static_domain suite 564 passed / 2 opt-in skipped; ruff clean. sol 6.1 high r1 REVISE (3 High + 1
  Medium) → fixed → r2 REVISE (3 High + 1 Medium) → fixed → r3 REVISE (2 High + 2 Medium; bounded, not re-reviewed):
  whitespace-claim abort + forged-verdict bypass fixed with regressions. **Residual:** (High) `witness_edges` are not
  grounded — the reused Evidence Verifier has citation grounding only; records mark `witness_grounding=NOT_VERIFIED`
  pending a verifier contract amendment; (Medium, disputed) grounded `weaken` with applicability SOME/UNKNOWN maps to
  `weakened` per the reviewed Critique contract (retained in the post arm, not killed).
  Remaining: witness-edge grounding, real seam wiring (strict_room/ledger), Orchestrator LLM priority judgment (§3.1).
- [ ] Remaining M1 (all gated external substrate — to be built via orchestration toward an E2E run): L2
  discover+traversal+budget loop (LLM clean-room + Joern), Joern reachableByFlows
  witness computation, L1c real-seam wiring (L1b recon dropped, amendment cl. 10). Then preregistered dev E2E on RepoPairBench flow-type +
  VulnPy (dev-set only; held-out needs manifest + confirm).
- [ ] One non-taint domain (authz) threat model + adapter + paired fixtures.

- [~] Domain methodology playbooks DRAFTED for all 4 domains (`../specs/platform/static-domain-analysis/playbooks/`):
  injection-sql, authz-idor, config-insecure-settings, finance-balance-invariant — v2 schema, reasoning_playbook content,
  gpt-6.1-sol 4-round APPROVE-DRAFTS (concrete Joern/AST matcher predicates deferred to M2/M4). Not yet loader-consumed.

**Domain order (owner 2026-11-17):** injection (M1) → authz/인증 (M2, missing_control) → infra/config (M3, insecure_config,
presence-based) → financial logic (M4, invariant_violation + finance invariants, absence-based, headline for the finance
target). Finance-logic is lowest-assurance by design (max INFERRED; stateful/cross-transaction defects stay AGENT_PROPOSED —
static flags, cannot confirm).
- [ ] docs/structure module added with the first implementation milestone.

## Key design decisions (from review)

- Presence-based kinds (taint_flow, insecure_config): OBSERVED→HIGH and Critique REJECT allowed (deterministic validator:
  taint = nonempty pre-barrier witness + empty post-sanitizer-barrier reachableByFlows; config = positive `safe_values`).
- Absence-based kinds (missing_control, invariant_violation): max INFERRED, never OBSERVED, Critique cannot REJECT (only WEAKENED).
- Grades issued by a deterministic grader (LLM outside); agent grade is a request. Reachability ≠ vuln claim.
- Scoring = class-compatible localization vs labels (lex-minimal maximum-cardinality 1:1 match, CWE via View-1003 ancestry,
  unmatched predictions = FP); + Critique kill/weaken ablation on a frozen candidate set.
- L2 mechanism splits by domain: FLOW (taint, config reachability) = attack-surface seeds → graph traversal + LLM edge-extension;
  ABSENCE (authz, logic) = structural matchers, no traversal. **Proof/refute asymmetry**: OBSERVED proof on G_det only
  (llm_inferred edges capped at INFERRED); REJECTED refutation on G+ = G_det ∪ llm_inferred (a surviving inferred bypass → max
  WEAKENED). Traversal truncation recorded as partial coverage (not exhaustive). Traversal ablation is 3-arm
  (batch / traversal-only / traversal+extension) to isolate extension's causal benefit.

## Deferred extensions

- **Severity (CVSS Base estimate)** — owner 2026-11-17: add later, after detection runs. A `severity` facet in the v2
  threat model (per-class `cvss_base_vector` + context refinements AV/PR from L0 entry-point/auth), a deterministic
  estimator → `{cvss_base_score, vector, band, assumptions}` as a FindingV1 field SEPARATE from confidence (orthogonal:
  severity = how bad if real, confidence = is it real). Base-only estimate with stated assumptions; not a CVE (can't mint),
  not authoritative CVSS. Ranking then = (confidence band, severity, evidence completeness). Amend the spec in place when added.

## Living specifications

- `docs/Agent_Workflow_통합_명세서.md`, `docs/현재_구현_상태.md`: bannered stale post-reset; a unit pointer is added. Full
  rewrite deferred to first implementation (these describe the removed product).
