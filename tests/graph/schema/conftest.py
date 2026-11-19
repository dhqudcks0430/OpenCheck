from __future__ import annotations

from collections.abc import Iterator
from types import MappingProxyType

import pytest

from opencheck.graph.schema import provenance
from opencheck.graph.schema.provenance import Provenance, ProvenanceIssuer

ORACLE_PAIR = (ProvenanceIssuer.CONFIRMATION_ORACLE, Provenance.CONFIRMED)


@pytest.fixture
def oracle_capability(monkeypatch: pytest.MonkeyPatch) -> Iterator[object]:
    """Isolated fixture: register a test-only (CONFIRMATION_ORACLE, CONFIRMED) sentinel.

    Spec §11-12: with an issuer actually present, forgery must still be rejected by
    identity, not merely by the Phase 1 absence of the oracle sentinel. The
    registry is restored on teardown.
    """
    assert ORACLE_PAIR not in provenance._SENTINEL
    capability = provenance._IssuerCapability(*ORACLE_PAIR)
    monkeypatch.setattr(
        provenance,
        "_SENTINEL",
        MappingProxyType({**provenance._SENTINEL, ORACLE_PAIR: capability}),
    )
    yield capability


def registered_capability(issuer: ProvenanceIssuer, grade: Provenance) -> object:
    return provenance._SENTINEL[(issuer, grade)]
