"""Evidence ledger core — the minimal piece the metered view needs (design 08 §4.2, step ③).

Every repository-derived fragment shown to a model is charged ONCE per evidence key over the run (``path:<path>``,
``line:<n>:<path>`` with ``n`` the absolute line number). Cost is ``⌈UTF-8 bytes / 4⌉``. At step ③ the ledger is a
charge and exposure record only: it enforces no cap and reserves no model tokens. The reservation / round / cancel /
release API and the caps (``BudgetCapsV1``) arrive with the ledger-integration phase after step ④ (08 T1 rest, T4, T5).
The ledger never reads candidate content, grades or verdicts — keys and numbers only.
"""
from __future__ import annotations


def cost(text: str) -> int:
    """``⌈len(UTF-8 bytes) / 4⌉`` (design 08 §4.2)."""
    return -(-len(text.encode("utf-8")) // 4)


def line_key(n: int, path: str) -> str:
    """The evidence key of absolute line ``n`` of ``path``. The number precedes the path, so a ``:`` in the path is
    unambiguous."""
    return f"line:{n}:{path}"


def path_key(path: str) -> str:
    return f"path:{path}"


class EvidenceLedger:
    """Charge record: which evidence keys were exposed, and the unique evidence cost spent."""

    def __init__(self) -> None:
        self._charged: dict[str, int] = {}

    def charge(self, key: str, text: str) -> int:
        """Charge ``key`` for rendering ``text``; returns the cost charged now (0 when the key was charged before)."""
        if key in self._charged:
            return 0
        self._charged[key] = cost(text)
        return self._charged[key]

    def exposed(self, key: str) -> bool:
        return key in self._charged

    def keys(self) -> frozenset[str]:
        return frozenset(self._charged)

    @property
    def evidence_unique_spent(self) -> int:
        return sum(self._charged.values())
