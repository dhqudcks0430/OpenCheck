"""L2 discovery candidate contract (static-domain-analysis spec §5 L2 발굴).

The typed candidate the Analysis agent emits. It is the pipeline's canonical candidate (the L4 scorer's prediction
type is a *separate* projection, not this). The contract pins the structural invariants; it does NOT grade:
``claimed_grade`` is the agent's own judgment (no deterministic grader exists). Enforced here:

* ``claim_kind`` is one of the four facet kinds and ``cwe`` matches the pattern;
* every role in ``CLAIM_MUST_CITE[claim_kind]`` appears among ``cited_loci`` (the claim_contract), and each
  locus carries a non-empty ``ledger_key`` (proof its bytes passed the budget ledger, §8);
* ``depends_on_inferred`` equals whether any ``witness_edge`` is ``llm_inferred`` (a structural fact, so it
  must match);
* ``claimed_grade`` is witness-free (design 04 §4.1): ``INFERRED`` or ``AGENT_PROPOSED`` — never ``OBSERVED`` (no
  deterministic witness) nor ``CONFIRMED`` (the oracle is out of core).
"""
from __future__ import annotations

from typing import Annotated, Literal, get_args

from pydantic import ConfigDict, Field, model_validator

from opencheck.contracts.models import FrozenStrictModel
from opencheck.threat_models.models import CWE_PATTERN
from opencheck.threat_models.models_v2 import (
    CLAIM_MUST_CITE,
    DOMAIN_FACET,
    FACET_CLAIM,
    ClaimKind,
    Domain,
)

# Witness-free grades (design 04 §4.1, 04-T2). OBSERVED needed a deterministic witness that the pipeline does not
# have; CONFIRMED is reserved for the oracle (out of core).
ClaimedGrade = Literal["INFERRED", "AGENT_PROPOSED"]
# The vocabulary keeps ``deterministic`` (stored legacy values, reserved for optional tools); an Analysis candidate's
# edges may only be ``llm_inferred`` — the single-shot item parser rejects any other value (design 04 §4.6).
EdgeProvenance = Literal["deterministic", "llm_inferred"]
_Cwe = Annotated[str, Field(pattern=CWE_PATTERN)]

# The claim kind each domain must carry (spec §4): injection->taint_flow, authz->missing_control,
# config->insecure_config, logic->invariant_violation. A candidate whose claim_kind contradicts its domain
# is an authoring error, not a valid candidate.
DOMAIN_CLAIM: dict[str, str] = {d: FACET_CLAIM[DOMAIN_FACET[d]] for d in get_args(Domain)}


class EntryRef(FrozenStrictModel):
    """The flow entry point: the function that receives untrusted input. ``func`` may be null (module scope)."""

    file: str = Field(min_length=1)
    func: str | None


class FocusRef(FrozenStrictModel):
    """The claim focus: the sink / protected-op / setting / violation location (file + 1-based line)."""

    file: str = Field(min_length=1)
    line: int = Field(ge=1)


class LocusV1(FrozenStrictModel):
    """A cited code location. ``ledger_key`` proves the bytes were read through the budget ledger (§8)."""

    file: str = Field(min_length=1)
    line: int = Field(ge=1)
    role: str = Field(min_length=1)
    ledger_key: str = Field(min_length=1)


class WitnessEdgeV1(FrozenStrictModel):
    """One edge of the candidate's flow witness. ``llm_inferred`` edges live only in G+ (never G_det).

    The spec names the endpoints ``from``/``to``; ``from`` is a Python keyword, so the fields are
    ``from_node``/``to_node`` aliased to the spec names. Construction accepts either, and ``model_dump
    (by_alias=True)`` / ``model_dump_json(by_alias=True)`` emit the spec's ``{"from","to"}`` JSON.
    """

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, populate_by_name=True)

    from_node: str = Field(min_length=1, alias="from")
    to_node: str = Field(min_length=1, alias="to")
    provenance: EdgeProvenance


class CandidateV1(FrozenStrictModel):
    """A domain Analyst's typed candidate. See the module docstring for the enforced invariants."""

    id: str = Field(min_length=1)
    domain: Domain
    claim_kind: ClaimKind
    cwe: _Cwe
    entry: EntryRef
    focus: FocusRef
    claim: str = Field(min_length=1)
    cited_loci: tuple[LocusV1, ...] = Field(min_length=1)
    unresolved: tuple[str, ...]
    witness_edges: tuple[WitnessEdgeV1, ...]
    depends_on_inferred: bool
    claimed_grade: ClaimedGrade

    @model_validator(mode="after")
    def _contract(self) -> CandidateV1:
        if self.claim_kind != DOMAIN_CLAIM[self.domain]:
            raise ValueError(
                f"claim_kind {self.claim_kind!r} does not match domain {self.domain!r} "
                f"(expected {DOMAIN_CLAIM[self.domain]!r})"
            )
        required = set(CLAIM_MUST_CITE[self.claim_kind])
        cited = {locus.role for locus in self.cited_loci}
        missing = required - cited
        if missing:
            raise ValueError(f"cited_loci missing required role(s) for {self.claim_kind}: {sorted(missing)}")
        has_inferred = any(e.provenance == "llm_inferred" for e in self.witness_edges)
        if self.depends_on_inferred != has_inferred:
            raise ValueError(
                "depends_on_inferred must equal whether any witness_edge is llm_inferred "
                f"(got {self.depends_on_inferred}, edges imply {has_inferred})"
            )
        return self
