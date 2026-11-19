# Work item — Evidence-Graded Verification (EGV)

Risk: **high** (new independent unit; held-out measurement contract). State: **dev gate FAIL — stopped before held-out** (spec r4; T1–T7 done; T8 not started by design).
Spec: [detailed-spec](../../design/infra/egv-harness.md). Plan:
[plan](../../design/infra/egv-harness.md). Harness: `evaluation/Evidence_Graded_Verification/`.

## Goal

Measure whether graph witness evidence + deterministic class checkers raise verification precision over a no-graph LLM
verifier (Arm B) without recall loss, first on dev data, then once on pre-registered held-out targets.

## Non-goals

Product (`src/`) integration; Stage II dynamic confirmation; DVGA (reserved for `heldout-registration-v2`); non-taint classes.

## Acceptance

- [x] Unit tests (§9) and opt-in Joern integration fixture pass; ruff clean; no target tokens in harness code.
- [x] Dev gate (§10) evaluated per dataset: VulnPy PASS (EXP-0013, Δprec +0.282 [0.149, 0.421], all from the ReDoS cluster);
  BenchmarkPython **FAIL** (EXP-0014, Δprec +0.010 [−0.073, 0.091], Δrecall −0.032) → kill criterion met.
- [ ] ~~Held-out run~~ — not executed (gate failed). djangoat/dvpwa stay unexposed `heldout_frozen`.

## Discovery supplement (amendment 2026-11-15)

Goal: separate the discovery recall ceiling (EXP-0014: 19/63 real vulns unclaimed) into a batching effect (D0p: ≤3 files / ≤12_000 B)
and a graph-scope effect (D1 scope functions, D2 union), verification fixed to `armB` k=1, on a disjoint BenchmarkPython dev sample.
Non-goals: held-out access, tuning iterations, verification changes. Risk: high (amends the pre-registered measurement contract).

- [x] T9: modes D0/D0p/D1/D2, `--union-from`, second sample (seed `egv-disc-20261115`, 136 cases — sqli has only 6 left after
  sample 1), `bench_dev gate`; 71 tests with `EGV_JOERN=1 EGV_CLEANROOM=1`; ruff clean. Orca run `run_3edfc7834bff`
  (spec A sonnet-5.5 medium, impl B/D opus-5.5 high, review C/E codex `gpt-6.1-sol` high).
- [x] T10: EXP-0015 **SUPPLEMENT_FAIL** — D0p−D0 recall +0.246 [0.111, 0.385] (batching was the cause); D1/D2 over D0p +0.018/+0.035
  (below +0.05, CI includes 0); taint discovery recall D0 0.541 / D0p 0.919 / D1 0.973 / D2 1.000.
- [x] Follow-up (amendment 2026-11-16): harness default discovery mode is now `small` (D0p); `batch` kept for reproduction.
- [x] Review: C (sol) REQUEST_CHANGES 1 HIGH / 3 MEDIUM — C1 D2 re-ran discovery → `--union-from` on stored D0/D1 claims;
  C2 receiver excluded → restored; C3 D0p cap → oversized single file sent alone and counted; C4 request ancestors promoted →
  exact predicate + one documented `request`-rooted accessor rule (real Joern does not propagate from the module-level `request`
  identifier); nonblocking timeout/error split and unknown-end policy documented. E (sol) re-review **APPROVE**, 0 new findings.

Living specs: `docs/현재_구현_상태.md` 08 row notes the supplement harness and EXP-0015; integrated spec unit row unchanged in status.

## Review disposition — Codex `gpt-6.1-terra` high, spec r1 (REQUEST_CHANGES, 8 HIGH / 2 MEDIUM)

| Finding | Disposition |
| --- | --- |
| H1 arm confounds (k, context) | Accepted: `nograph_k3` control arm; checker output removed from the prompt so `egv_nochecks` is a pure ablation |
| H2 ReDoS false REFUTED | Accepted (modified): REFUTED only for prefix-accepting APIs where every attack string is accepted at the attack position and timing is linear; 3 repeats; growth ≥ 3 per doubling; otherwise UNRESOLVED |
| H3 compile effect | Accepted: never REFUTED; CONFIRMED only for ROLE_FLOW + result→exec/eval |
| H4 weak-primitive presence | Partly accepted: stdlib module identity via imports, `usedforsecurity=False` → UNRESOLVED; PRESENCE kept as pre-registered label philosophy, reported separately (grade + ablation) |
| H5 isolation | Accepted: probe network isolation mandatory (else UNRESOLVED), process-group kill, empty env, self-imposed rlimits; RealVuln clone deleted from disk before held-out runs. Filesystem sandbox for the probe rejected: it executes only its own code, the pattern is data for `re` (no I/O path) |
| H6 inconsistent gates | Accepted: per-dataset dev gate; exhaustive per-target held-out verdict table |
| H7 small samples / overfitting | Accepted: per-dataset/per-cluster reporting, paired bootstrap CI, ≤ 3 tuning iterations then freeze |
| H8 run binding / disclosure order | Accepted: per-run `launch_heldout_access`, sealed run manifest fields, `assess_measurement`, all RUN_STARTED before RESULTS_DISCLOSED |
| M1 identities / ambiguity | Accepted: `SINK_AMBIGUOUS`, `arg_name`, path containment, failure accounting |
| M2 scorer inputs | Accepted: metric formulas, CONFIRMED-only export, undefined precision → INCONCLUSIVE |

## Review disposition — r2 (REQUEST_CHANGES; 1 RESOLVED, 8 PARTIAL, 1 UNRESOLVED + 3 HIGH / 2 MEDIUM new)

| Finding | Disposition (spec r3) |
| --- | --- |
| H1 path-derived context confound | Accepted: egv and nograph_k3 use the identical slice; egv adds only witness + checker observations |
| H2 ReDoS REFUTED unsound | Accepted: the ReDoS checker never REFUTES; acceptance/linearity is an observation for the verifier |
| H4 PRESENCE not a vulnerability verdict | Accepted: weak_primitive is observation-only |
| New HIGH ReDoS confirm without attacker control | Accepted: CONFIRMED requires witness ROLE_FLOW |
| New HIGH effect follow-up confirm | Accepted: observation-only |
| H5 / new HIGH clean room | Accepted: every LLM call runs in bubblewrap (/ ro, /tmp, /var/tmp, repo results/ masked by tmpfs); labels and target checkouts live only under /var/tmp; pre-launch audit; fail-closed without bwrap |
| H6 term mismatch | Accepted: per-target `UNDECIDED`, final `INCONCLUSIVE` |
| H7 bootstrap unit | Accepted: resample at the scorer's independent unit (seed / test file / file); residual overfitting stated |
| H8 launcher one event per call | Accepted: one `launch_heldout_access` call per event |
| M1 claim shape | Accepted: §4.1 lists arg_name, source.function/file |
| M2 scorer rules | Accepted: RealVuln matching/duplicates per pinned scorer; undefined precision → UNDECIDED |
| New MEDIUM fixture contract | Accepted: fixture expects UNRESOLVED for unused compile |

## Review disposition — r3 (REQUEST_CHANGES; 10 RESOLVED, 3 PARTIAL + 2 HIGH / 2 MEDIUM new)

| Finding | Disposition (spec r4) |
| --- | --- |
| HIGH regex identity by callee name / subject argument | Accepted: witness reports `regex_form` (module / compiled / unknown); CONFIRMED requires a verified form and claim arg index == matched-subject index; tests for custom `fullmatch` and `re.sub` replacement flow |
| MEDIUM checker contract | Accepted: outcomes CONFIRMED/UNRESOLVED only; `DECISIVE_CHECKERS = {redos}` |
| HIGH held-out entry point (clean room enforced, audit, launcher sequencing, scoring block) | Accepted, **deferred to T8 and blocking any held-out access**; re-review r4 covers it |
| MEDIUM audit vs target names | Accepted: audit by label SHA-256, scan-results dirs and checkout tree id; pre-registration metadata allowlisted |
| PARTIAL H5/H8 | Same as the T8 item above |

## Verification evidence

- `pytest tests/evaluation/` → 48 passed (with `EGV_JOERN=1 EGV_CLEANROOM=1`: real-Joern role-aware witness fixture and bubblewrap
  clean-room mask check included). `ruff check` clean.
- Joern fixture: SSRF destination `ROLE_FLOW` vs path-only `OTHER_ARG_FLOW` vs constant host `NO_FLOW`; compile→exec flow
  observed; ReDoS `((a)+)+` fullmatch CONFIRMED (≈6 s probe), compiled `search` UNRESOLVED with acceptance observation.

## Living specifications

- `docs/Agent_Workflow_통합_명세서.md`: unit index row (IN PROGRESS, dependencies, decision it informs).
- `docs/현재_구현_상태.md`: 08-evaluation-experiments row names the harness; §8 item states the re-measurement plan.
