# Pipeline reset (2026-11-17, branch `feat/pipeline-reset`)

The repository was stripped to the **intended pipeline** (domain-agent + per-domain threat model + dynamic
confirmation), reusable infra, and records. Everything removed is preserved on `feat/working-security-graph-phase0`
(full history), so the reset is recoverable.

## Removed (old product)

- Stage I source-review v5–v8, Control Room, `static_analysis` (except the CWE taxonomy below), the whole
  `stage_ii` product module, `repository_scanner/graph/kernel/harness`, `working_security_graph` (Graft), `broker`,
  `observability`, `heldout_source_review`, `analysis_flow_graph/analysis_graph/taint_graph/evidence_graph`,
  `private_experiments`, `analysis_lifecycle`, `api`, `workspace`, `adapters`, `shared`, `tools`.
- Frontend/web React UI and the PocketBase operator layer (`infra/pocketbase`).
- ~24 dead evaluation E2E/qualification harnesses; all old-product scripts (v5–v8 runners, preflight, label
  manifest, ground-truth, structural-recall).
- Their tests and fixtures; dangling local doc links were un-linked (label kept, removed path backticked).

## Kept

- **Infra**: `cpg_substrate` (Joern runner), `policy` (threat recipes), `contracts`, `graph_schema`, `domain`,
  and `static_analysis/source_review_v7_classes.py` (MITRE CWE View-1003 taxonomy — a threat-model reference).
- **self-evolution** (`src/opencheck/memory`, Consolidator/memory, decoupled from the old product).
- **Harnesses**: `evaluation/{Evidence_Graded_Verification, Crossfile_Navigation_Pilot, Answer_Key_Scoring}`.
- **Records**: all of `docs/` (experiment units EXP-0001…0021, `PITFALLS.md`, registry, living docs, specs),
  `scripts/{build_experiment_registry,build_structure_docs}.py`.

## To rebuild for the new design (not carried over)

- **Control Room**: a fresh operator surface matched to the domain-agent pipeline (the old PocketBase one was
  coupled to the removed scanner/stage_ii/frontend).
- **Memory/Consolidator**: self-evolution is kept, but a clean memory surface for the new design may be built.
- **Per-domain threat models**: extend `policy` recipes (currently 6 taint-flow classes) with non-taint domains
  (authn/authz, infra/config, business logic) — a polymorphic schema with differential/stateful oracles. See the
  threat-model design discussion; references CoRedteam-CTF's per-CWE playbooks.

## Living documents

`docs/Agent_Workflow_통합_명세서.md` and `docs/현재_구현_상태.md` still describe the old product and are
**stale after the reset**; they will be rewritten when the new design's structure exists. This file records the
reset itself.
