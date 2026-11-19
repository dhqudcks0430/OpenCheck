"""Static-domain agents (ARCHITECTURE.md §4): Analysis, Critique, Orchestrator.

Agents PROPOSE and JUDGE; deterministic code around them only assembles prompts, parses output into typed
contracts, grounds citations (``evidence_verifier``) and enforces transitions (``state_policy``). The LLM is
always an injected seam so tests never call a provider.
"""
