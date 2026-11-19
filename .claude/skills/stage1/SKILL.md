---
name: stage1
description: Run OpenCheck Stage 1 (static-domain analysis) on a target repository and write the Stage 2 handoff file — the forwarded candidate findings with cited evidence and confidence. Use when asked to run Stage 1, scan a repo for candidates, or produce the file that starts Stage 2.
---

# OpenCheck Stage 1 — static discovery → Stage 2 handoff

Stage 1 reads an exact source snapshot and proposes candidate vulnerabilities with cited evidence and an agent
confidence. It does **not** finally decide exploitability — that is Stage 2's job. This skill runs the pipeline and
writes the **handoff file** (`stage1-handoff.json`) that the `stage2` skill starts from.

## What runs (code + knowledge)

Entry: `evaluation/scoring/static_domain/stage1_run.py` → `evaluation/scoring/static_domain/pipeline.run_pipeline`.

1. **L0 enumerate** — `opencheck.core.repo_map` + `opencheck.graph.cpg.discovery` freeze the snapshot (content hashes).
2. **L1a floor** — `opencheck.core.dispatch.build_floor` enumerates one unit per `(served file, threat model)` from
   `src/opencheck/threat_models/data/threat-models/*.json` (today: `injection-sql` only).
3. **Orchestrate** — `opencheck.agents.orchestrator.run_orchestration` drives, per candidate, through
   `opencheck.core.state_policy.decide_next`:
   - **Analysis** 🤖 `opencheck.agents.analysis` — prompt = `agents/harness/analysis.md` + threat model (data) +
     `playbooks/<domain>.md` + read-scope files. Proposes candidates + grade.
   - **Evidence Verifier** ⚙️ `opencheck.core.evidence_verifier` — checks each cited path/line/hash against the snapshot.
   - **Critique** 🤖 `opencheck.agents.critique` — prompt = `agents/harness/critique.md` + candidate + playbook + files.
     Tries to refute; only a grounded decisive refutation kills (`suppressed`); an ungrounded one cannot.
   - **REFINE** 🤖 `opencheck.agents.refine` (only with `--max-rounds N>0`) — prompt = `agents/harness/refine.md`. After a
     reference gap or a Critique `weaken`/`unresolved`, Analysis is asked to strengthen the evidence (identity frozen).
     Rounds run out → `forwarded_refine_exhausted` (no kill, goes to Stage 2).
4. **Handoff** — the forwarded (retained: `stands` / `stands_conservative` / `forwarded_refine_exhausted`) records are
   written with their evidence and confidence band. Suppressed / inconclusive candidates are **not** forwarded.
   Grades are witness-free: `INFERRED` or `AGENT_PROPOSED` only.

## How to run

From the repo root. `PYTHONPATH=src:.` is required (the runner imports `opencheck` and `evaluation`).

```bash
# Plumbing smoke, NO billing (no-finding fake LLM; proves the handoff file is produced):
PYTHONPATH=src:. python3 evaluation/scoring/static_domain/stage1_run.py --target <repo> --mode dry

# Real Stage 1 (BILLABLE clean-room gpt-5.6-luna; masks the target from the model):
PYTHONPATH=src:. python3 evaluation/scoring/static_domain/stage1_run.py --target <repo> --mode real --budget 50
```

- `--target <repo>` = the exact snapshot to analyze (a directory).
- `--out <dir>` optional; default `results/stage1/<target>-<stamp>/`. It must not exist yet: the runner creates it before any
  model call and refuses an existing directory (exit 1).
- `--max-rounds N` REFINE rounds per candidate (default 0 = no REFINE). `--budget` counts initial + REFINE Analysis calls.
- `--mode real` makes billable LLM calls through `evaluation/harnesses/egv/strict_room.py` (clean room: HOME/tmp and
  the target path are masked, tools off, fail-closed). Confirm the user wants a billable run before using `real`.

## Output (the file Stage 2 starts from)

`<out>/stage1-handoff.json` — `handoff_version: opencheck.stage1-handoff.v1`, with `forwarded[]` carrying each
candidate's `candidate_id`, `domain`, `cwe`, `entry`, `focus{file,line}`, `claim`, `grade`, `confidence_band`,
`disposition`, `cited_loci[]`, `witness_edges[]`. Also `<out>/report.json` (every record, every disposition).

Report the handoff path and the counts (`records`, `forwarded`, `not_forwarded`), and `run_status` from report.json.
Exit code 0 = completed. Exit code 2 = `CLEANROOM_BREACH`: the clean-room audit saw a tool use or injected context in an analysis call, every later
model call was stopped, and the handoff forwards **nothing** for that run (report.json still lists the records). Tell
the user; do not rerun silently. To confirm the findings, hand the
handoff file to the **`stage2`** skill.

## Scope today

Only the `injection-sql` threat model exists, so Stage 1 covers the injection domain (the pipeline is single-playbook
per run in v1). authz / config / logic playbooks exist but need their threat-model JSON before they enter the floor.
