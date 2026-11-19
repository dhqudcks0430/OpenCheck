"""08 (step ③ minimal piece) — the evidence ledger's charge and exposure record (design 08 §4.2). No caps, no
reservations: those arrive with the ledger-integration phase after step ④."""
from __future__ import annotations

from opencheck.core.ledger import EvidenceLedger, cost, line_key, path_key


def test_cost_is_ceil_utf8_bytes_over_four() -> None:
    assert (cost(""), cost("abcd"), cost("abcde"), cost("가")) == (0, 1, 2, 1)


def test_a_key_is_charged_once_and_recorded_as_exposed() -> None:
    ledger = EvidenceLedger()
    assert ledger.charge(line_key(3, "a.py"), "3: x = 1\n") == 3
    assert ledger.charge(line_key(3, "a.py"), "3: x = 1\n") == 0  # same key again: no second charge
    assert ledger.exposed("line:3:a.py") and not ledger.exposed("line:4:a.py")
    assert ledger.evidence_unique_spent == 3 and ledger.keys() == {"line:3:a.py"}


def test_line_keys_put_the_number_first_so_a_colon_path_is_unambiguous() -> None:
    assert line_key(12, "dir:with:colons/f.py") == "line:12:dir:with:colons/f.py"
    assert path_key("a/b.py") == "path:a/b.py"
