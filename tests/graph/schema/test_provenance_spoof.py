"""Provenance spec §11-12 runtime spoof rejection (cases a–e) and Phase 1 oracle absence.

Every case uses enum members. The isolated ``oracle_capability`` fixture registers
a test-only (CONFIRMATION_ORACLE, CONFIRMED) sentinel first, so rejection is proved
by the identity check ``stamp._cap is _SENTINEL[(issued_by, grade)]`` rather than
by the Phase 1 absence of that sentinel.
"""

from __future__ import annotations

import copy
import os
import pickle
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from opencheck.graph.schema import (
    Provenance,
    ProvenanceIssuer,
    ProvenanceStampV1,
    ProvenanceViolation,
    issue_stamp,
    provenance,
    verify_stamp,
)

from .conftest import ORACLE_PAIR, registered_capability

CONFIRMED = Provenance.CONFIRMED
ORACLE = ProvenanceIssuer.CONFIRMATION_ORACLE
REJECTED = {"PROVENANCE:FORGED_STAMP", "PROVENANCE:UNAUTHORIZED_ISSUER"}
SRC = Path(__file__).resolve().parents[3] / "src"


def _observed_stamp() -> ProvenanceStampV1:
    return issue_stamp(
        registered_capability(ProvenanceIssuer.JOERN_ADAPTER, Provenance.OBSERVED),
        Provenance.OBSERVED,
    )


def _assert_forged(excinfo: pytest.ExceptionInfo[ProvenanceViolation]) -> None:
    assert excinfo.value.code == "PROVENANCE:FORGED_STAMP"


# Positive control: the fixture really makes an oracle issuer exist. -------------
def test_fixture_oracle_capability_issues_a_verifiable_confirmed_stamp(
    oracle_capability: object,
) -> None:
    stamp = issue_stamp(oracle_capability, CONFIRMED)  # type: ignore[arg-type]
    assert (stamp.grade, stamp.issued_by) == (CONFIRMED, ORACLE)
    assert verify_stamp(stamp) is stamp


def test_fixture_stamp_stops_verifying_once_the_sentinel_is_unregistered(
    oracle_capability: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    stamp = issue_stamp(oracle_capability, CONFIRMED)  # type: ignore[arg-type]
    monkeypatch.undo()
    assert ORACLE_PAIR not in provenance._SENTINEL
    with pytest.raises(ProvenanceViolation) as excinfo:
        verify_stamp(stamp)
    _assert_forged(excinfo)


# (a) direct construction ------------------------------------------------------
def test_a_direct_construction_is_forged(oracle_capability: object) -> None:
    with pytest.raises(ProvenanceViolation) as excinfo:
        ProvenanceStampV1(grade=CONFIRMED, issued_by=ORACLE)
    _assert_forged(excinfo)
    with pytest.raises(ProvenanceViolation) as excinfo:
        ProvenanceStampV1(
            grade=Provenance.OBSERVED, issued_by=ProvenanceIssuer.JOERN_ADAPTER
        )
    _assert_forged(excinfo)


def test_a_direct_construction_with_unauthorized_pair_is_rejected(
    oracle_capability: object,
) -> None:
    with pytest.raises(ProvenanceViolation) as excinfo:
        ProvenanceStampV1(grade=CONFIRMED, issued_by=ProvenanceIssuer.ANALYSIS_AGENT)
    assert excinfo.value.code == "PROVENANCE:UNAUTHORIZED_ISSUER"


# (b) model_validate / model_construct / dict deserialization -----------------
def test_b_model_validate_is_forged(oracle_capability: object) -> None:
    for payload in (
        {"grade": CONFIRMED, "issued_by": ORACLE},
        {"grade": "confirmed", "issued_by": "confirmation_oracle"},
        _observed_stamp().model_dump(),
    ):
        with pytest.raises(ProvenanceViolation) as excinfo:
            ProvenanceStampV1.model_validate(payload)
        _assert_forged(excinfo)


def test_b_model_validate_with_a_guessed_context_is_forged(
    oracle_capability: object,
) -> None:
    for context in ({"_cap": oracle_capability}, {"capability": oracle_capability}, {}):
        with pytest.raises(ProvenanceViolation) as excinfo:
            ProvenanceStampV1.model_validate(
                {"grade": CONFIRMED, "issued_by": ORACLE}, context=context
            )
        _assert_forged(excinfo)


def test_b_model_construct_is_forged(oracle_capability: object) -> None:
    with pytest.raises(ProvenanceViolation) as excinfo:
        ProvenanceStampV1.model_construct(grade=CONFIRMED, issued_by=ORACLE)
    _assert_forged(excinfo)
    with pytest.raises(ProvenanceViolation) as excinfo:
        ProvenanceStampV1.model_construct()
    _assert_forged(excinfo)


def test_b_round_trip_deserialization_is_forged(oracle_capability: object) -> None:
    legit = issue_stamp(oracle_capability, CONFIRMED)  # type: ignore[arg-type]
    with pytest.raises(ProvenanceViolation) as excinfo:
        ProvenanceStampV1.model_validate_json(legit.model_dump_json())
    _assert_forged(excinfo)
    with pytest.raises(TypeError):
        pickle.dumps(legit)


def test_b_imposter_capability_with_equal_values_is_forged(
    oracle_capability: object,
) -> None:
    imposter = provenance._IssuerCapability(ORACLE, CONFIRMED)
    assert imposter is not oracle_capability
    with pytest.raises(ProvenanceViolation) as excinfo:
        issue_stamp(imposter, CONFIRMED)
    _assert_forged(excinfo)
    for not_a_capability in (
        None,
        object(),
        "confirmation_oracle",
        ORACLE,
        ORACLE_PAIR,
    ):
        with pytest.raises(ProvenanceViolation) as excinfo:
            issue_stamp(not_a_capability, CONFIRMED)  # type: ignore[arg-type]
        _assert_forged(excinfo)


# (c) non-oracle capability requesting CONFIRMED --------------------------------
@pytest.mark.parametrize(
    "pair",
    [pair for pair in provenance._SENTINEL if pair != ORACLE_PAIR],
)
def test_c_non_oracle_capability_cannot_issue_confirmed(
    oracle_capability: object, pair: tuple[ProvenanceIssuer, Provenance]
) -> None:
    with pytest.raises(ProvenanceViolation) as excinfo:
        issue_stamp(registered_capability(*pair), CONFIRMED)
    assert excinfo.value.code == "PROVENANCE:UNAUTHORIZED_ISSUER"


# (d) agent JSON injection -----------------------------------------------------
class _HostCarrier(BaseModel):
    """A host model that embeds a stamp, fed agent-controlled JSON."""

    claim: str
    stamp: ProvenanceStampV1


def test_d_agent_json_injection_is_rejected(oracle_capability: object) -> None:
    agent_json = (
        '{"claim":"x","stamp":{"grade":"confirmed","issued_by":"confirmation_oracle"}}'
    )
    with pytest.raises(ProvenanceViolation) as excinfo:
        _HostCarrier.model_validate_json(agent_json)
    _assert_forged(excinfo)
    with pytest.raises(ProvenanceViolation) as excinfo:
        ProvenanceStampV1.model_validate_json(
            '{"grade":"confirmed","issued_by":"confirmation_oracle"}'
        )
    _assert_forged(excinfo)
    with pytest.raises(ValidationError):
        ProvenanceStampV1.model_validate_json(
            '{"grade":"confirmed","issued_by":"confirmation_oracle","_cap":"x"}'
        )


# (e) model_copy promotion -----------------------------------------------------
def test_e_model_copy_promotion_of_a_legit_observed_stamp_is_forged(
    oracle_capability: object,
) -> None:
    observed = _observed_stamp()
    with pytest.raises(ProvenanceViolation) as excinfo:
        observed.model_copy(update={"grade": CONFIRMED, "issued_by": ORACLE})
    _assert_forged(excinfo)
    with pytest.raises(ProvenanceViolation) as excinfo:
        observed.model_copy(update={"grade": CONFIRMED, "issued_by": ORACLE}, deep=True)
    _assert_forged(excinfo)
    with pytest.raises(ProvenanceViolation) as excinfo:
        observed.model_copy(
            update={"issued_by": ProvenanceIssuer.DETERMINISTIC_ANALYZER}
        )
    _assert_forged(excinfo)
    # The source stamp is untouched by the failed promotion.
    assert (observed.grade, observed.issued_by) == (
        Provenance.OBSERVED,
        ProvenanceIssuer.JOERN_ADAPTER,
    )
    assert verify_stamp(observed) is observed


def test_e_promotion_bypassing_model_copy_is_rejected_at_verify(
    oracle_capability: object,
) -> None:
    observed = _observed_stamp()
    promoted = BaseModel.model_copy(
        observed, update={"grade": CONFIRMED, "issued_by": ORACLE}
    )
    assert promoted.__pydantic_private__["_cap"] is not oracle_capability
    with pytest.raises(ProvenanceViolation) as excinfo:
        verify_stamp(promoted)
    _assert_forged(excinfo)


def test_unmodified_copies_still_verify() -> None:
    observed = _observed_stamp()
    duplicates = (
        observed.model_copy(),
        observed.model_copy(deep=True),
        copy.copy(observed),
        copy.deepcopy(observed),
    )
    for duplicate in duplicates:
        assert verify_stamp(duplicate) is duplicate


def test_verify_rejects_non_stamps() -> None:
    for value in (None, {"grade": "observed", "issued_by": "joern_adapter"}, object()):
        with pytest.raises(ProvenanceViolation) as excinfo:
            verify_stamp(value)
        _assert_forged(excinfo)


# Phase 1: no oracle sentinel anywhere ------------------------------------------
def test_phase1_confirmed_is_unconstructible_on_every_path() -> None:
    assert ORACLE_PAIR not in provenance._SENTINEL
    assert all(grade is not CONFIRMED for _issuer, grade in provenance._SENTINEL)
    observed = _observed_stamp()
    attempts = (
        lambda: ProvenanceStampV1(grade=CONFIRMED, issued_by=ORACLE),
        lambda: ProvenanceStampV1.model_validate(
            {"grade": CONFIRMED, "issued_by": ORACLE}
        ),
        lambda: ProvenanceStampV1.model_construct(grade=CONFIRMED, issued_by=ORACLE),
        lambda: observed.model_copy(update={"grade": CONFIRMED, "issued_by": ORACLE}),
        lambda: issue_stamp(provenance._IssuerCapability(ORACLE, CONFIRMED), CONFIRMED),
    )
    for attempt in attempts:
        with pytest.raises(ProvenanceViolation) as excinfo:
            attempt()
        assert excinfo.value.code in REJECTED


def test_phase1_no_oracle_capability_object_exists_after_import() -> None:
    probe = (
        "import gc\n"
        "from opencheck.graph.schema import provenance as p\n"
        "caps = [o for o in gc.get_objects() if isinstance(o, p._IssuerCapability)]\n"
        "assert caps and all(p._SENTINEL[(c.issuer, c.grade)] is c for c in caps)\n"
        "assert not [c for c in caps if c.grade is p.Provenance.CONFIRMED]\n"
        "print(len(caps))\n"
    )
    env = {**os.environ, "PYTHONPATH": str(SRC)}
    result = subprocess.run(
        [sys.executable, "-c", probe],
        capture_output=True,
        text=True,
        env=env,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert int(result.stdout.strip()) == len(provenance._SENTINEL) == 4
