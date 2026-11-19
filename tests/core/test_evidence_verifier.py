"""Evidence Verifier — cited-reference-match grounding (결정사항 §3.5; detailed-spec amendment clause 6).

Deterministic, LLM-free. Checks ONLY that an agent's cited locations (file·line·content_hash·snippet) match
the exact snapshot — that each cited fact is real, not fabricated. It does NOT judge reachability, grade, or
vulnerability; a mismatch is EVIDENCE_REFERENCE_INVALID (a typed evidence gap, never REJECTED), and the
candidate is preserved for the REFINE loop.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from opencheck.core.evidence_verifier import (
    CitationV1,
    GroundingResultV1,
    SnapshotFileV1,
    verify_citations,
)

_H = "a" * 64
_H2 = "b" * 64


def _snap() -> dict[str, SnapshotFileV1]:
    return {
        "app.py": SnapshotFileV1(path="app.py", content_hash=_H,
                                 lines=("import os", "def run(x):", "    os.system(x)")),
    }


def _cite(**over) -> CitationV1:
    kw = {"file": "app.py", "line": 3, "content_hash": _H, "snippet": "os.system(x)", "role": "sink_locus"}
    kw.update(over)
    return CitationV1(**kw)


# ---- grounded ----

def test_matching_citation_is_grounded() -> None:
    r = verify_citations((_cite(),), _snap())
    assert isinstance(r, GroundingResultV1)
    assert r.status == "GROUNDED"
    assert r.failures == ()


def test_snippet_substring_of_line_ok() -> None:
    # the cited snippet need only actually appear (verbatim) in the line, allowing partial citation.
    r = verify_citations((_cite(snippet="system"),), _snap())
    assert r.status == "GROUNDED"


def test_indented_line_grounds_trimmed_snippet() -> None:
    # the snapshot line "    os.system(x)" is indented; the trimmed snippet is a literal substring.
    r = verify_citations((_cite(snippet="  os.system(x)  "),), _snap())
    assert r.status == "GROUNDED"


def test_internal_whitespace_must_match_verbatim() -> None:
    # literal matching: a snippet with different internal spacing does NOT ground (sol r1 High).
    r = verify_citations((_cite(line=2, snippet="def  run( x )"),), _snap())
    assert r.status == "EVIDENCE_REFERENCE_INVALID"


def test_fabricated_snippet_removing_space_rejected() -> None:
    # "superuser" must not ground against a line containing "super user"; "returnx" not against "return x".
    snap = {"r.py": SnapshotFileV1(path="r.py", content_hash=_H,
                                   lines=('if role == "super user": grant()', "return x"))}
    r1 = verify_citations((_cite(file="r.py", line=1, snippet='role == "superuser"'),), snap)
    assert r1.status == "EVIDENCE_REFERENCE_INVALID"
    r2 = verify_citations((_cite(file="r.py", line=2, snippet="returnx"),), snap)
    assert r2.status == "EVIDENCE_REFERENCE_INVALID"


def test_blank_snippet_rejected() -> None:
    with pytest.raises(ValidationError):
        _cite(snippet="  \t ")


def test_multiline_snippet_rejected() -> None:
    with pytest.raises(ValidationError):
        _cite(snippet="a\nb")


# ---- invalid references (never REJECTED, just a gap) ----

def test_unknown_file_is_invalid() -> None:
    r = verify_citations((_cite(file="ghost.py"),), _snap())
    assert r.status == "EVIDENCE_REFERENCE_INVALID"
    assert r.failures[0].reason == "file_not_in_snapshot"


def test_content_hash_mismatch_invalid() -> None:
    r = verify_citations((_cite(content_hash=_H2),), _snap())
    assert r.status == "EVIDENCE_REFERENCE_INVALID"
    assert r.failures[0].reason == "content_hash_mismatch"


def test_line_out_of_range_invalid() -> None:
    r = verify_citations((_cite(line=99),), _snap())
    assert r.status == "EVIDENCE_REFERENCE_INVALID"
    assert r.failures[0].reason == "line_out_of_range"


def test_snippet_not_in_line_invalid() -> None:
    # a fabricated snippet that does not appear in the cited line.
    r = verify_citations((_cite(snippet="eval(danger)"),), _snap())
    assert r.status == "EVIDENCE_REFERENCE_INVALID"
    assert r.failures[0].reason == "snippet_mismatch"


def test_multiple_citations_all_must_ground() -> None:
    good = _cite()
    bad = _cite(line=99)
    r = verify_citations((good, bad), _snap())
    assert r.status == "EVIDENCE_REFERENCE_INVALID"
    # exactly the bad one is reported, by its index.
    assert len(r.failures) == 1 and r.failures[0].index == 1


def test_empty_citations_is_invalid_not_grounded() -> None:
    # a claim with no cited evidence is not grounded (cannot be OBSERVED-honest); it is a gap, not a pass.
    r = verify_citations((), _snap())
    assert r.status == "EVIDENCE_REFERENCE_INVALID"
    assert r.failures[0].reason == "no_citations"


# ---- it never "rejects" — the result is a gap the caller feeds to REFINE ----

def test_result_has_no_reject_or_grade_semantics() -> None:
    # the model exposes only grounding status + failures; no verdict/grade/kill fields exist.
    assert verify_citations((_cite(),), _snap()).status == "GROUNDED"
    assert set(GroundingResultV1.model_fields) == {"status", "failures"}


# ---- model validation ----

def test_citation_line_positive() -> None:
    with pytest.raises(ValidationError):
        _cite(line=0)


def test_citation_bad_hash_rejected() -> None:
    with pytest.raises(ValidationError):
        _cite(content_hash="xyz")
