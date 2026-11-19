# Broken access control (IDOR) — playbook

> Reasoning guidance for the **authz** domain, sent to the Analysis agent after the harness and threat model.
> Class-general; names no target. Claim kind: `missing_control` — an **absence** claim (no enforcing check),
> which is honest only up to `INFERRED`.

## The class

**Broken object-level authorization (IDOR, CWE-639 / CWE-285):** a user-supplied identifier is used to **disclose
or mutate** an object **without an object-level authorization check that dominates that disclosure/mutation and
enforces denial**. The protected thing is **not the lookup** — it is the *use* that follows it.

A correct shape is fine, even if the check does not dominate the lookup:
`obj = get_object_or_404(id); deny_unless_owner(obj); return serialize(obj)` — lookup → check → use.
The required check must dominate and enforce denial at the point where the object is **returned / serialized /
rendered, or updated / deleted / written**. The lookup locus is only the anchor that says *which object*.

## Two fatal false positives to avoid

- **Authentication ≠ object authorization.** `login_required`, `is_authenticated`, `permission_required`,
  `user_passes_test` answer "is the user logged in / does the user hold a feature permission" — they do **not**
  stop an authenticated user from passing **someone else's object id** (the classic IDOR). Do **not** count them
  as the required check; their presence is not evidence of safety.
- **A dominating predicate ≠ an enforced guard.** Calling `has_object_permission()` but **ignoring its return
  value**, or comparing the wrong subject/object, is not a guard. The required check must **actually block the
  operation on a denial branch** for the same subject · object · action (scope: `dominates_op_with_denial` /
  `result_enforced_denial`).

## How to reason

1. Anchor the **protected operation** (request id → object lookup → the disclosure/mutation it feeds).
2. **Resolve dependencies in order** (don't assume): route decorator → middleware (at its registration site) →
   same module → callers, up to 2 levels.
3. If, across that resolved scope, **no** object-level check dominates **and** enforces denial (ownership
   comparison, object permission checked-and-enforced, a queryset already scoped to `request.user`), raise a
   candidate.

## What to cite

`entry_locus`, `protected_op_locus`, and `inspected_scope_proof` — the list of dependencies you actually resolved
plus the evidence that none of them enforced object authorization.

## Grading — absence-based, capped at INFERRED

- `INFERRED` (max, = MEDIUM): you resolved **every** applicable dependency in the inspect scope and deterministically
  confirmed no dominating-and-enforcing object check.
- `AGENT_PROPOSED`: any dependency is **unresolved** (e.g. a middleware you could not read). **Absent ≠ unread.**
- `OBSERVED` is not available for an absence claim, and a candidate is never auto-rejected.

## Common false positives — exclude

Public / global resources (no owner concept); a check that lives in middleware or a base view and **is** present
once resolved; a queryset already scoped to `request.user` (safe for that operation). Cross-domain note: if the
weakness is really "the withdrawing account must belong to the requester," that is money-authorization — report
the cross-over to the business-logic playbook.
