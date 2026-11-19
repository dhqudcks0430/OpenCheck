---
name: stage2
description: Start OpenCheck Stage 2 (dynamic confirmation) from a Stage 1 handoff file — drive the Planner/Validation/Execution/Evaluation loop to confirm or refute each forwarded candidate in an isolated sandbox. Use when asked to run Stage 2, confirm Stage 1 findings, or reproduce candidates.
---

# OpenCheck Stage 2 — dynamic confirmation from the Stage 1 handoff

Stage 2 takes Stage 1's forwarded candidates and tries to **reproduce each one in an isolated sandbox** to decide
whether it is really exploitable. Its safety claim is limited to the **forwarded** candidates: suppressed / inconclusive
ones were dropped by Stage 1 and Stage 2 cannot recover them.

> **Status: out-of-core, not yet code.** The old Stage II runtime was removed in the reset; its execution-boundary
> contract has not been rebuilt (static-domain-analysis §12). So this skill is an **agent-driven procedure** grounded in
> the preserved design, not a runnable pipeline yet. Follow the role contracts; do not invent a new execution path.

## Input — the Stage 1 handoff

Start from a `stage1-handoff.json` (produced by the `stage1` skill): `handoff_version: opencheck.stage1-handoff.v1`,
a `forwarded[]` list, each entry with `candidate_id`, `domain`, `cwe`, `entry`, `focus{file,line}`, `claim`,
`confidence_band`, `cited_loci[]`, `witness_edges[]`. If no handoff path is given, ask for it or run `stage1` first.

## The four roles (one iteration = one admitted action)

Role contracts (authority): `docs/references/stage2-legacy/agents/`. The hardened wire schemas live in
`docs/references/stage2-legacy/runtime-poc/runtime-agent-loop.md`. Per forwarded candidate, loop until confirmed,
refuted, or budget-exhausted:

| # | Role | Doc | Does | May NOT |
|---|---|---|---|---|
| ③ | Planner | [vulnerability-reproduction-planner.md](../../../docs/references/stage2-legacy/agents/vulnerability-reproduction-planner.md) | ground the candidate, plan, pick **one** next action (host-registered adapter template, not raw shell) | execute, admit, verdict |
| ④ | Validation | [plan-validation-agent.md](../../../docs/references/stage2-legacy/agents/plan-validation-agent.md) | pre-check the action (type, safety, intent, readiness) | approve, finding verdict |
| ⑤ | Execution | [action-execution-agent.md](../../../docs/references/stage2-legacy/agents/action-execution-agent.md) | run the admitted action in a `--network=none` sandbox, fail-fast, collect the exact result | model calls, retry, judgement |
| ⑥ | Evaluation | [security-evaluation-agent.md](../../../docs/references/stage2-legacy/agents/security-evaluation-agent.md) | interpret the result into a typed assessment + event refs, give the Planner one correction | execute, graph-write, final label |

## Procedure

1. **Load** the handoff; for each `forwarded[]` candidate, open a bounded confirmation run.
2. **Ground** (Planner): read the cited loci / focus from the target snapshot; do not execute target code here.
3. **Loop** Planner → Validation → Execution(sandbox) → Evaluation, one admitted action per iteration, until the typed
   verdict is reached or the budget is spent. Execution is a deterministic host step in an isolated container.
4. **Verdict** per candidate: `CONFIRMED` (attack-induced observable), `REFUTED` (observable surface, payloads failed),
   or `UNOBSERVABLE` (sink ran, no black-box observable — zero information, never a false positive). See
   [heldout-dynamic-verification](../../../docs/references/stage2-legacy/heldout-dynamic-verification/detailed-spec.md).
5. **Write** `stage2-verdict.json` next to the handoff: per `candidate_id` the verdict, the admitted-action trace, and
   event refs. Report the confirmed / refuted / unobservable counts.

## Safety

- Only candidates the handoff **forwarded** are in scope.
- Execution runs host-registered adapter templates in an isolated `--network=none` sandbox against the target the user
  supplied — never raw model-authored shell, never a networked or production target.
- A reproduction attempt that needs a real deployment, credentials, or an external target is out of scope: record it
  `UNOBSERVABLE` with the reason, do not improvise an execution path.
