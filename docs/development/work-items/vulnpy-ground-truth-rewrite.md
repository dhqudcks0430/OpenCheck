# Vulnpy source-path ground truth V3

Status: **complete and integrated into the Working Security Graph worktree**.

Authority: [V3 plan](../../references/vulnpy-ground-truth/README.md), [audit basis](../../references/vulnpy-ground-truth/audit-basis.md), and [implementation units](../../references/vulnpy-ground-truth/implementation-units.md).

## Goal

Replace the mixed historical 60-row scorecard with an additive source-reviewed V3 corpus that accounts for all 13 labels and 64 seeds, scores canonical terminal findings separately from source-to-sink witnesses, preserves uncertainty, and is usable in both OpenCheck worktrees.

## Non-goals

- No target execution, PoC, provider call, Graft change, candidate admission change, or historical result rewrite.
- No new publisher, access/receipt store, approval state machine, or security subsystem.
- No change to V1/private V2/public V2 defaults or access contracts.

## Risk

High: the new artifact defines evaluation truth and metric denominators. It is additive and rollback is configuration/path selection, but a wrong row or scorer can invalidate evaluation conclusions.

## Acceptance criteria

- A single V3 manifest covers the complete 143-file inventory, 13 labels, 64 seeds, canonical findings, path witnesses, profiles, counterexamples, provenance, and one digest.
- Authoring uses pinned source/tests/configuration only; OpenCheck/Graft predictions are excluded.
- Validator proves pin, inventory, AST coordinates, references, counts, deterministic order, and digest.
- Evaluator uses exact finding-key lookup and reports structural, profile-impact, conditional, and witness metrics separately.
- Focused tests include audited ambiguity/non-witness cases and leave unresolved evidence unscored.
- Independent Codex review has no unresolved Critical/High finding.
- The actual manifest/tools/tests/docs are integrated into the Working Security Graph worktree; both worktrees pass validation and the same invented sample evaluation, with byte-identical manifest content.

## Delivery state

| Unit | State | Evidence needed |
| --- | --- | --- |
| Revised plan | Complete | Cycle 2: 0 Critical, 0 High; Medium dispositions recorded in the plan |
| U1 corpus | Complete | 13 labels, 64 seeds, 143 inventory files, 51 findings, 550 witnesses, 20 counterexamples; approved manifest digest recorded by validation |
| U2 validator | Complete | Source/inventory/AST/reference/order/digest and witness-closure mutations; focused suite passes |
| U3 evaluator | Complete | Exact structural/profile/witness scoring, foreign-profile and duplicate ordering regression pass |
| U4 integration | Complete | Codex final review has no findings; both worktrees pass validation and focused tests with byte-identical manifest |

## Living documents

Implementation must update `docs/Agent_Workflow_통합_명세서.md` and `docs/현재_구현_상태.md` only where current behavior or verification actually changes. The new current-behavior component document and generated HTML are added with working code, not during planning.

## Review disposition

Cycle 1 Codex architecture review returned 0 Critical, 0 High, 4 Medium, and 1 Low. All findings were accepted: security/access machinery and row-approval workflow were removed; the real destination deliverable was defined; the implementation was collapsed to corpus/validator/evaluator/integration; exact-key lookup replaced general assignment.

Cycle 2 approved the revised plan with 0 Critical, 0 High, and 3 Medium. Candidate/witness matching and metric denominators were specified; explicit `--inventory` mapping was added for both worktrees. The request for mandatory Claude reviews was rejected because the current user-supplied instructions make external Claude review opt-in and the user selected Codex `gpt-6.1-sol high` for review.

The first implementation review found 1 High, 3 Medium, and 1 Low. All were fixed: Falcon branch evidence, WSGI ordering/output evidence, profile-specific counterexample ownership, witness path closure, and disposition prose. The final targeted rereview returned 0 Critical, 0 High, 0 Medium, and 0 Low.

## Final evidence

No implementation unit remains. The destination copy is byte-identical to the independently reviewed source commit.
The 57 focused tests pass, the manifest validator reports 51 findings, 550 witnesses and 20 counterexamples, and the
full-corpus Stage I result scores structural TP 38/48, precision 70.37% and recall 79.17%. GT metrics remain separate
from Stage II runtime reachability.
