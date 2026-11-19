"""Held-out freeze by identity, lineage and one-way partition history: T-B2, T-B15, T-B16 (i)–(iv),
T-B17, T-B18, T-B28 (spec §5.9, §6.6, S-B2). Every refusal leaves the Consolidator uncalled."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from opencheck.memory.contracts import model_digest
from opencheck.memory.errors import SelfEvolutionError
from opencheck.memory.partition import load_partition_state
from opencheck.memory.paths import PARTITION_FILE

from ._support import (
    FakeGit,
    commit_partition,
    h,
    make_world,
    manifest,
    output,
    partition_bytes,
    pitfall,
    record,
    unit,
)


def _refused(world, code):
    report, spy = world.run(output(pitfall()))
    assert report.code == code
    assert spy.calls == [] and report.consolidator_calls == 0 and report.stored == ()


@pytest.fixture
def world(tmp_path):
    return make_world(tmp_path)


def _retarget(world, key, **identity):
    sealed = world.git.commit()
    m = manifest("alpha-run-1", "EXP-0901", key, sealed_at=sealed, **identity)
    archive = replace(world.archive, digests={**world.archive.digests, "results/alpha-app/alpha-run-1/": m.tree_digest})
    return replace(world.with_manifest(m), archive=archive)


@pytest.mark.parametrize("partition", ["heldout_frozen", "heldout_reserved"])
def test_t_b2_heldout_target_is_refused(tmp_path, partition):
    world = make_world(tmp_path, records=[record("alpha-app", [partition])])
    _refused(world, "WIKI:TARGET_NOT_DEV")


def test_t_b2_unregistered_target_is_refused(world):
    _refused(_retarget(world, "gamma-app"), "WIKI:TARGET_UNRESOLVED")


def test_t_b15_dev_slug_relabel_of_heldout_identity(world):
    # manifest says "alpha-app" but carries the held-out origin and tree digest: origin wins.
    _refused(_retarget(world, "beta-app", display_slug="alpha-app"), "WIKI:TARGET_NOT_DEV")


def test_t_b15_alias_with_the_same_tree_digest(world):
    relabelled = _retarget(world, "beta-alias", display_slug="beta-alias",
                           repo="example.org/fork-of-something", rev="other-rev-0001", tree=h("tree:beta-app"))
    _refused(relabelled, "WIKI:TARGET_NOT_DEV")


def test_t_b15_same_origin_different_tree_is_still_heldout(world):
    _refused(_retarget(world, "beta-app", tree=h("tree:beta-app-modified")), "WIKI:TARGET_NOT_DEV")


def _moved_world(tmp_path):
    """``mover`` was held-out, then moved to dev in a later partition commit."""
    world = make_world(tmp_path, records=[record("mover", ["heldout_frozen"])],
                       units=[unit("EXP-0901", "mover", ["mover-run-1"])])
    git = world.git
    before_move = git.commit()
    moved = commit_partition(git, [record("mover", ["heldout_frozen", "dev"])])
    after_move = git.commit()
    world = replace(world, partition=moved)
    return world, before_move, after_move


def _mover_manifest(world, sealed_at, lineage=()):
    m = manifest("mover-run-1", "EXP-0901", "mover", sealed_at=sealed_at, lineage=lineage)
    archive = replace(world.archive, digests={"results/mover/mover-run-1/": m.tree_digest})
    return replace(world.with_manifest(m), archive=archive)


def test_t_b16_i_run_sealed_before_the_move(tmp_path):
    world, before_move, _ = _moved_world(tmp_path)
    _refused(_mover_manifest(world, before_move), "WIKI:TARGET_NOT_DEV")


def test_t_b16_ii_post_move_run_with_pre_move_lineage(tmp_path):
    from opencheck.memory.bundle import HostArtifact
    from opencheck.memory.contracts import OriginV1

    world, before_move, after_move = _moved_world(tmp_path)
    label = HostArtifact("label_manifest", "mover-labels-v1", h("labels"),
                         OriginV1(repo_id="example.org/mover", revision="mover-rev-0001"),
                         h("tree:mover"), before_move)
    world = _mover_manifest(world, after_move, lineage=(
        {"kind": "label_manifest", "ref": "mover-labels-v1", "digest": h("labels")},))
    world = replace(world, request=replace(world.request, artifact_index={("label_manifest", "mover-labels-v1"): label}))
    _refused(world, "WIKI:TARGET_NOT_DEV")


def test_t_b16_iii_post_move_run_with_post_move_lineage_is_admitted(tmp_path):
    world, _, after_move = _moved_world(tmp_path)
    world = _mover_manifest(world, after_move)
    report, spy = world.run(output())
    assert report.code is None and len(spy.calls) == 1


def test_t_b16_iv_reentry_of_a_moved_target_invalidates_the_partition(tmp_path):
    world, _, after_move = _moved_world(tmp_path)
    reentered = commit_partition(world.git, [record("mover", ["heldout_frozen", "dev", "heldout_frozen"])])
    world = replace(_mover_manifest(world, after_move), partition=reentered)
    _refused(world, "WIKI:PARTITION_DEV_REENTRY")


def test_t_b17_heldout_ancestor_run_in_lineage(world):
    beta_sealed = world.git.commit()
    parent = manifest("beta-run-1", "EXP-0902", "beta-app", sealed_at=beta_sealed)
    sealed = world.git.commit()
    child = manifest("alpha-run-1", "EXP-0901", "alpha-app", sealed_at=sealed,
                     lineage=({"kind": "run", "ref": "beta-run-1", "digest": model_digest(parent)},))
    world = world.with_manifest(child)
    world = replace(world, request=replace(world.request, run_index={"beta-run-1": parent}))
    _refused(world, "WIKI:TARGET_NOT_DEV")


def test_t_b17_derived_from_heldout_target(tmp_path):
    world = make_world(tmp_path, records=[
        record("alpha-app", ["dev"], derived=("beta-app",)),
        record("beta-app", ["heldout_frozen"]),
    ])
    _refused(world, "WIKI:TARGET_NOT_DEV")


def test_t_b17_unresolvable_lineage(world):
    sealed = world.git.commit()
    child = manifest("alpha-run-1", "EXP-0901", "alpha-app", sealed_at=sealed,
                     lineage=({"kind": "run", "ref": "ghost-run", "digest": h("ghost")},))
    _refused(world.with_manifest(child), "WIKI:LINEAGE_UNRESOLVED")


def test_t_b17_dev_lineage_run_is_admitted_and_becomes_a_source_run(world):
    parent_sealed = world.git.commit()
    parent = manifest("alpha-run-0", "EXP-0901", "alpha-app", sealed_at=parent_sealed)
    sealed = world.git.commit()
    child = manifest("alpha-run-1", "EXP-0901", "alpha-app", sealed_at=sealed,
                     lineage=({"kind": "run", "ref": "alpha-run-0", "digest": model_digest(parent)},))
    world = world.with_manifest(child)
    world = replace(world, request=replace(world.request, run_index={"alpha-run-0": parent}))
    prepared = world.prepared()
    assert ("alpha-run-0", "EXP-0901") in prepared.admitted.lineage_runs
    assert [e.ref for e in prepared.bundle.lineage] == ["alpha-run-0"]


def test_admission_refuses_missing_unit_digest_and_raw(world):
    _refused(replace(world, request=replace(world.request, registry_units=[])), "WIKI:UNIT_MISSING")
    _refused(replace(world, request=replace(world.request, recorded_manifest_digests={})), "WIKI:LINEAGE_UNRESOLVED")
    _refused(replace(world, archive=replace(world.archive, digests={})), "WIKI:RAW_MISSING")
    tampered = replace(world.archive, digests={"results/alpha-app/alpha-run-1/": h("other tree")})
    _refused(replace(world, archive=tampered), "WIKI:LINEAGE_UNRESOLVED")


def test_t_b18_rewritten_history_row_stops_every_bundle(tmp_path):
    world = make_world(tmp_path)
    rewritten = json.loads(world.partition)
    rewritten["targets"][1]["history"][0]["reason"] = "edited after the fact"
    raw = partition_bytes(rewritten["targets"])
    world.git.commit({PARTITION_FILE: raw})
    _refused(replace(world, partition=raw), "WIKI:PARTITION_HISTORY_REWRITTEN")


def test_t_b18_uncommitted_and_deleted_history(tmp_path):
    world = make_world(tmp_path)
    added = partition_bytes([record("alpha-app", ["dev"]), record("beta-app", ["heldout_frozen"], aliases=("beta-alias",)),
                             record("new-app", ["dev"])])
    _refused(replace(world, partition=added), "WIKI:PARTITION_HISTORY_REWRITTEN")  # not committed
    dropped = partition_bytes([record("alpha-app", ["dev"])])
    world.git.commit({PARTITION_FILE: dropped})
    _refused(replace(world, partition=dropped), "WIKI:PARTITION_HISTORY_REWRITTEN")  # record deleted


def _state(records_versions):
    git = FakeGit()
    raw = b""
    for records in records_versions:
        raw = commit_partition(git, records)
    return raw, git


@pytest.mark.parametrize("newcomer", [
    record("dev-alias", ["heldout_frozen"], tree=h("tree:base-app"), repo="example.org/elsewhere"),  # (i) tree
    record("dev-other-rev", ["heldout_reserved"], repo="example.org/base-app", rev="later-rev-0002",
           tree=h("tree:other")),  # (ii) same origin repository
    record("fork-two", ["heldout_frozen"], derived=("fork-one",)),  # (iii) 2-step derived_from
])
def test_t_b28_ever_dev_cannot_be_registered_heldout(newcomer):
    base = record("base-app", ["dev"])
    fork_one = record("fork-one", ["dev"], derived=("base-app",))
    raw, git = _state([[base, fork_one], [base, fork_one, newcomer]])
    with pytest.raises(SelfEvolutionError) as error:
        load_partition_state(raw, git)
    assert error.value.code == "WIKI:PARTITION_DEV_REENTRY"


def test_t_b28_iv_hand_edited_ever_dev_flag(tmp_path):
    flagged = record("base-app", ["dev"])
    flagged["ever_dev"] = False
    raw, git = _state([[flagged]])
    with pytest.raises(SelfEvolutionError) as error:
        load_partition_state(raw, git)
    assert error.value.code == "WIKI:PARTITION_HISTORY_REWRITTEN"


def test_one_way_move_is_not_reentry():
    raw, git = _state([[record("mover", ["heldout_frozen"])], [record("mover", ["heldout_frozen", "dev"])]])
    state = load_partition_state(raw, git)
    assert state.ever_dev("mover") and state.records["mover"].ever_heldout
