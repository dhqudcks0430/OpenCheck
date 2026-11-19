# Threat Model Two-Layer (design ④ / WI-03)

## State

- Risk: high; new schema/contract, scope authority, compile surface into Joern scripts
- Status: `owner-RESOLVED` (specification amended for Codex round-1 findings; open items owner-RESOLVED per 결정잠금 2026-11-13 §1 = fail-closed defaults adopted; Codex 재리뷰·구현 대기, no code)
- Baseline: `c6dc2888`
- Specification: [Threat Model Two-Layer](../../design/02-threat-models.md)
- Plan: not yet written (follows approved specification)
- Depends on: WI-01. Feeds: design ② (`expected_sink`/`oracle_mode`/`confirmed_meaning`), design ⑤ (CPGQL source/sink), WI-04.

## Goal and non-goals

Extract reusable per-class **recipes** (≤30-line declarative JSON) under a per-target **policy** (scope and
overrides only); promote the PoC `compile_cpgql` into `src/agent_workflow/policy/` as a pure
`(recipes ⊕ target, language) → CPGQL` compiler; make recipes the supplier of `expected_sink` to ② and
source/sink idioms to ⑤.

Non-goals: new CWE/language, Joern execution (⑤), logic-flaw classes, sanitizer pruning, runtime-loaded LLM
recipes, any edit under `results/`.

## Acceptance criteria

- Recipe and per-target schemas defined, registered in `schemas/v2/`, validated on load; recipe ≤ 30 lines.
- Same class stated once across `dvna-baseline` and `dvna-extended`; targets carry no `cwe`/`sink_idioms`.
- Compile output byte-equal to the PoC emitter for both DVNA policies (golden fixture).
- DVNA policy-swap regression reproduced: baseline 3 → extended 5 findings, recall 3/5 → 5/5, engine unchanged.
- `confirmed_meaning` default `tainted_reaches_sink`; `working_exploit` only for capability-listed safe-demo classes;
  cmdi/deser/code `unobservable` (no fake CONFIRMED); per-target overrides cannot change authority fields.
- Idiom charset validation (recipe and target) and `cpg_path` validation prevent Scala-string breakout; import rule
  `policy → contracts only`, authority data injected.
- Oracle-only entries representable and excluded from compile; `flow` emit output reconstructs source→sink hops, with a
  golden independent of the frozen PoC `parity` golden.

## Decisions recorded

- DECISION-④(a): class format = JSON + optional non-normative `.notes.md` (resolved; no BLOCKED items).
- `policy_engine.py` `run()`/Joern subprocess is not promoted (belongs to ⑤); no re-export shim needed because
  nothing in `src/`/`tests/` imports the PoC file. No conflict with the current PoC; its behavior is the parity golden.
- Legacy oracle needles are substring needles; recipes copy them verbatim; tightening is a ② amendment.

## Verification and review

Planned: schema/loader/compile/golden/injection/meaning/architecture tests; opt-in live DVNA Joern regression;
`git diff --check`; independent Codex read-only review of the specification before the plan (GPT-6.1-Terra high per
the Orca worker contract). Review disposition: Codex round 1 (3 HIGH, 3 MEDIUM) applied to the specification, re-review pending:
H1 `cpg_path` validated (not escaped) → I7, `POLICY_CPG_PATH_UNSAFE` + injection tests; H2 `static_discovery:false`
oracle-only entries excluded from compile (§4.1); H3 `emit=parity|flow` split, `FLOWHOP` per-hop contract, separate
versions/goldens (§6.1.1); M4 caller-injected `PolicyAuthorityV1`, fail closed (§6.5); M5 `;` excluded from charset and
the validator also applies to `extra_sources` (`POLICY_IDIOM_UNSAFE`); M6 null `expected_sink` collapses only
IAST-sensor-dependent meanings, not `marker_file`/`oob_callback`.

## Living-document effect (proposed text only — not applied by this worker)

`docs/Agent_Workflow_통합_명세서.md` — add a development-unit entry: *Threat Model Two-Layer (WI-03/design ④):
per-class recipe ⊂ per-target policy; policy = scope (declared, auditable, LLM proposes only), evidence stays with
`reachableByFlows` and runtime IAST; recipe supplies `expected_sink` to the confirmation oracle and source/sink to
the Joern adapter. Status: specification drafted, review pending; depends on WI-01, precedes WI-04/⑤ consumption;
detailed spec link.*

`docs/현재_구현_상태.md` — add a status-table row: *위협모델 2층(recipe ⊂ per-target policy) — 상세 명세 초안 작성,
구현 0; PoC(`results/threat-model-policy-poc-20261109-r1`, DVNA 3→5/5)는 승격 전 연구 증거로만 유지.* The existing
PoC paragraph remains accurate (it describes the PoC, not the target architecture); the checkpoint narrative goes to
`docs/development/checkpoint-log.md` on implementation, not into the living documents.

## Decisions (owner-RESOLVED)

Specification section `설계결정 — owner-RESOLVED`: **owner adopted the spec's fail-closed defaults (결정잠금 2026-11-13 §1)** —
authority-data location = caller-injected `PolicyAuthorityV1` (not moved to `contracts`); `;` in regex idioms = forbidden
(`\x3b`); `parity` emit mode = kept for golden/regression only. None blocks implementation; Codex re-review is the gate.
