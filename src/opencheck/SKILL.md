# Static Domain Analysis — skill

Agent-centric static security review. Two LLM agents reason about source code under a tool harness that grounds
every claim; a later dynamic stage decides what is really exploitable. Nothing here names a target repository or
an expected answer — the knowledge is framework- and threat-model-general.

## Core principles

- **The agents judge; the code grounds.** Analysis and Critique are both LLM agents. Hallucination is controlled
  by the **harness + threat model + playbook** scaffolding, not by deterministic rules. The Evidence Verifier
  (deterministic) only checks that a cited path/line/snippet/content-hash **matches the snapshot** — it never
  decides reachability, grade, or kill. A citation that does not match returns as a typed *evidence gap*, never a
  rejection.
- **Presence-based.** Emitting no candidate is not a claim of safety; it only means no flow was found.
- **Grade is the agent's, and its honesty is checked.** No deterministic grader issues or caps a grade.
- **Stage 1 proposes with evidence + confidence; Stage 2 (dynamic) is the final arbiter of exploitability.**
- **Read scope is the grounding scope.** An agent may only cite files it was shown; a citation outside the read
  scope cannot ground.

## Agents (one harness per agent)

| Agent | Harness | Role |
| --- | --- | --- |
| **Analysis** | [`harness/analysis.md`](agents/harness/analysis.md) | Reads code, **proposes** vulnerability hypotheses with cited evidence and an honest grade. |
| **Critique** | [`harness/critique.md`](agents/harness/critique.md) | Adversarially tries to **refute** each hypothesis with grounded counter-evidence; conservative — an ungrounded refutation cannot kill a candidate. |
| **Orchestrator** | `agents/orchestrator.py` | Deterministic driver: dispatch, freeze the baseline, run Analysis↔Verify↔Critique through the State Policy, emit one terminal record per candidate. |

The Evidence Verifier (`core/evidence_verifier.py`) and State Policy (`core/state_policy.py`)
are deterministic code, not agents.

## Vulnerability types (one playbook per type)

Each playbook is the class-specific reasoning method (what counts as a sink/violation, the common false
positives). The machine idioms that seed the coverage floor live in the threat model JSON, not here.

| Type | Playbook | Claim kind |
| --- | --- | --- |
| Injection (SQL / command / code / deserialization / open-redirect) | [`playbooks/injection.md`](playbooks/injection.md) | `taint_flow` (presence) |
| Broken access control (authz / IDOR) | [`playbooks/broken-access-control.md`](playbooks/broken-access-control.md) | `missing_control` (absence, ≤ INFERRED) |
| Insecure configuration | [`playbooks/insecure-config.md`](playbooks/insecure-config.md) | `insecure_config` (presence) |
| Business-logic invariant (e.g. finance balance) | [`playbooks/business-logic.md`](playbooks/business-logic.md) | `invariant_violation` (absence, ≤ INFERRED) |

## Workflow (per candidate)

1. **Snapshot & structural inventory** — enumerate the repository, freeze content hashes, enumerate
   `(served file, threat model)` work units.
2. **Analysis** — for each unit, the agent proposes candidates (harness + threat model + playbook + read scope).
3. **Freeze baseline** — the identity, claim, grade and grounding of the original output are frozen for scoring.
4. **Verify** — the Evidence Verifier grounds every citation against the snapshot. A gap drives a bounded REFINE
   loop (supplement evidence) or terminates as `inconclusive` (an abstention, never a drop).
5. **Critique** — the Critique agent tries to refute grounded candidates; a bound refutation with grounded
   counter-evidence can suppress, an ungrounded one leaves the candidate standing conservatively. `weaken` /
   `unresolved` send the finding back to Analysis for a bounded REFINE round (supplement evidence or repair the
   inferred flow), after which the candidate is grounded and critiqued again.
6. **Terminal record** — exactly one per candidate (`stands` / `suppressed` / `stands_conservative` /
   `inconclusive` / `forwarded_refine_exhausted`). Scoring (ablation, pre vs post Critique) runs on the dev set.

## Sources: what is loaded vs. legacy authoring

The **loaded** sources are these `.md` playbooks (reasoning) + `harness/*.md` (per-agent) + the threat-model JSON
under `src/opencheck/threat_models/data/threat-models/` (machine idioms that seed the floor). Injection is fully
migrated (`injection.md` + `injection-sql.json`). The remaining `playbooks/*.v2.yaml` files are **legacy
authoring**: their reasoning is superseded by the `.md` playbooks here; their source/sink idioms still await a
per-domain threat-model JSON and will be migrated when each domain is wired into the pipeline.

See the module design documents ([`docs/design/README.md`](../../docs/design/README.md)) for the full contract.
