# Business-logic invariant (financial) — playbook

> Reasoning guidance for the **logic** domain, sent to the Analysis agent after the harness and threat model.
> Class-general; names no target. Claim kind: `invariant_violation` — an **absence** claim, honest only up to
> `INFERRED`, and the design's **lowest-confidence** class: static analysis proposes, it does not confirm.

## The class

A **financial state change** (balance, transaction) that can break a domain invariant (CWE-840 / CWE-682 /
CWE-841). The catalog of invariants this class covers:

- **Non-negative balance**: a `amount <= balance` check must dominate the debit.
- **Money conservation**: a transfer must pair debit and credit **atomically** (no create/destroy of money when
  only one side succeeds).
- **Transaction / amount limits**: per-operation and daily limits enforced.
- **Idempotency / double-spend**: payment/transfer endpoints need an idempotency key / duplicate guard.
- **Amount authorization**: the debited account belongs to the requester (crosses the authz domain — report it).
- **Rounding / integer overflow**: money is `Decimal`; no float arithmetic, no overflow.
- **Negative-amount input**: `amount < 0` abused for a reverse transfer / refund.

## How to reason

Anchor the **state-change locus** (the balance/transaction mutation), then structurally check whether an invariant
check that **dominates** that change (sufficiency, sign, limit, idempotency) exists **within the inspect scope**
(function → service → db constraint → callers, 2 levels).

## What to cite

`state_locus`, `violation_locus`, and `invariant_ref` (which catalog invariant is at risk).

## Grading — absence-based, capped at INFERRED, recall-oriented

- `INFERRED` (max = MEDIUM): you resolved **every** applicable dependency in the inspect scope and deterministically
  confirmed no dominating check.
- `AGENT_PROPOSED`: a scope token is **unresolved or undefined**; or whether an overdraft / a limit is allowed is
  **app policy** and unclear (do not declare a universal vulnerability); or the defect is **stateful / cross-
  transaction / concurrency** (a balance TOCTOU race, state across calls, a DB isolation level) — these are **not
  statically decidable**. Static analysis raises candidates and leaves confirmation to the out-of-core dynamic
  oracle (§12). Report with low confidence, recall-oriented.
- `OBSERVED` is not available for an absence claim, and a candidate is never auto-rejected.

## Common false positives — exclude (but not an automatic safe conclusion)

A check that lives in a DB constraint (CHECK), the service layer, or a decorator — resolve it in the inspect scope
and only raise a candidate when it is genuinely absent. A compensating transaction / saga **existing does not by
itself guarantee** atomicity or the invariant — use it as an inspect signal, not as proof of safety. Integer
minor-unit (cents) arithmetic is not float — do not mistake it for money-as-float.
