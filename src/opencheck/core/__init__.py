"""Deterministic core of the Static Domain Analysis pipeline (code that grounds, never judges).

L0 inventory (``repo_map``), L1a coverage floor (``dispatch``), L1 host reconciliation (``reconcile``),
the L2 candidate contract (``discovery``), Evidence Verifier (``evidence_verifier``), State Policy
(``state_policy``) and the View-1003 CWE helper (``cwe_view1003``). ``legacy/`` holds the superseded
deterministic grade/kill units that the agents replace. Contract:
``docs/design/README.md``.
"""
