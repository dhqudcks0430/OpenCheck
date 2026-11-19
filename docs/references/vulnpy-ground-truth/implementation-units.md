# Vulnpy GT V3 implementation units

These units implement the [V3 plan](README.md). They are deliberately small: the GT rewrite does not create a publisher, access service, approval workflow, or new admission layer.

Status: **U1–U4 complete**. Source-owned files can be committed without staging the active documentation migration's registry/HTML. The destination commit is deferred while that worktree's Git index is owned by an existing qualification session.

| Unit | Work | Completion evidence |
| --- | --- | --- |
| U1 — corpus | Author the real manifest from pinned Vulnpy source only: 13 labels, 64 seeds, canonical terminal findings, profile/source-to-sink witnesses, scoped counterexamples, provenance, one digest | Complete 143-file inventory; every seed and applicable profile/root dispositioned; OpenCheck/Graft output absent; independent source review recorded |
| U2 — validation | Implement the portable standard-library validator and focused mutation tests | Pin/inventory/AST/coordinate/reference/order/digest/count checks pass; failure codes are deterministic; legacy files unchanged |
| U3 — evaluation | Implement exact-key offline scoring and invented candidate fixtures | Structural, profile-impact, conditional, and witness metrics remain separate; duplicates and unknowns handled deterministically; no fuzzy/general assignment |
| U4 — integration | Add current behavior docs, verify the full source diff, then copy the actual deliverables into the Working Security Graph worktree | Independent Codex review has 0 unresolved Critical/High; both worktrees validate and evaluate the same fixture; manifest bytes/digest are identical; owned paths only |

## Execution rules

- Preserve legacy V1/private V2/public V2 readers, defaults, results, and access contracts.
- Freeze the manifest digest before reading evaluation candidates. Do not expose GT rows to analysis prompts, graph construction, navigation, or candidate generation.
- Do not claim runtime exploitability, target execution, or newly blind qualification from source-only evidence.
- External analyzers may locate evidence but never author dispositions.
- Keep the implementation at the minimum file set in the plan. Add a shared module only after real duplication appears.
- Before each edit or copy, inspect HEAD, index, staged paths, and assigned-file baselines. Never stash, reset, clean, bulk stage, or overwrite unrelated work.
- A failing or missing semantic decision remains `NOT_ESTABLISHED`; it does not block the rest of the corpus or become a fabricated negative.

The coordinator owns integration, final validation, staging, and commit. Unit workers report exact files, checks, and unresolved semantic rows.
