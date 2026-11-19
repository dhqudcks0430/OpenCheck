"""Held-out pre-registered evaluation manifest, disclosure log and launcher: T-B27 (i)–(vii),
T-B16 (v) and T-B28 manifest refusal (spec §5.10, S-B2, S-B4)."""

from __future__ import annotations

import json

import pytest

from opencheck.contracts.serialization import canonical_json_bytes
from opencheck.memory.contracts import (
    DisclosureEventV1,
    load_model,
    model_digest,
)
from opencheck.memory.errors import SelfEvolutionError
from opencheck.memory.heldout import (
    assess_measurement,
    disclosure_path,
    launch_heldout_access,
    manifest_path,
    parse_manifest,
)
from opencheck.memory.partition import load_partition_state

from ._support import FakeGit, commit_partition, h, manifest, record


def manifest_doc(manifest_id="HM-0001", key="frozen-app"):
    return {
        "schema": "heldout-eval-manifest-v1", "manifest_id": manifest_id,
        "target": {"key": key, "repo_id": f"example.org/{key}", "revision": f"{key}-rev-0001",
                   "tree_digest": h(f"tree:{key}")},
        "labels": {"ref": "frozen-labels-v1", "digest": h("labels")},
        "evaluator": {"path": "evaluation/heldout/score.py", "commit": "1111111", "digest": h("evaluator")},
        "metrics": {"definitions": [{"name": "mapped_recall", "definition": "mapped TP over labels"}],
                    "primary": "mapped_recall"},
        "selection": {"arms": [{"name": "candidate", "impl_revision": "2222222",
                                "model_roles": ["analysis: gpt-5.6-luna@medium"]}],
                      "run_rule": "first complete run; aborted runs excluded", "thresholds": "recall +0.05",
                      "verdict_mapping": "above threshold = PASS"},
        "experiment_unit_id": "EXP-0950", "reuse_policy": "SINGLE_USE",
    }


def mbytes(doc):
    return (json.dumps(doc, indent=2) + "\n").encode()


def event(seq, kind, commit, run_id=None):
    return DisclosureEventV1(seq=seq, event=kind, actor_role="evaluation_launcher", run_id=run_id,
                             commit=commit, purpose="pre-registered held-out measurement")


def log(*events):
    return b"".join(canonical_json_bytes(e.model_dump(mode="json")) + b"\n" for e in events)


class Scenario:
    def __init__(self, tmp_path, records=None):
        self.root = tmp_path / "repo"
        (self.root / "docs/development/analysis-targets/heldout-manifests").mkdir(parents=True)
        self.git = FakeGit(self.root)
        self.partition = commit_partition(self.git, records or [record("frozen-app", ["heldout_frozen"])])
        self.state = load_partition_state(self.partition, self.git)

    def write(self, relative, raw):
        (self.root / relative).write_bytes(raw)

    def commit_file(self, relative, raw):
        """Write the working copy and commit it (a clean record)."""
        self.write(relative, raw)
        return self.git.commit({relative: raw})

    def commit_manifest(self, doc):
        raw = mbytes(doc)
        commit = self.git.commit({manifest_path(doc["manifest_id"]): raw})
        self.write(manifest_path(doc["manifest_id"]), raw)
        return raw, commit

    def run(self, run_id, launch_commit, manifest_raw, manifest_commit, **overrides):
        extra = {"launch_commit": launch_commit, "impl_revision": "2222222", **overrides}
        if manifest_commit:
            parsed = parse_manifest(manifest_raw)
            extra["heldout_manifest_ref"] = {"manifest_id": parsed.manifest_id, "digest": model_digest(parsed),
                                             "commit": manifest_commit}
        unit_id = extra.pop("unit_id", "EXP-0950")
        return manifest(run_id, unit_id, "frozen-app", sealed_at=launch_commit, **extra)

    def assess(self, manifests, disclosures, run, manifest_id="HM-0001", commit=True):
        """Write (and by default commit) the given records; the assessor reads the whole repository set."""
        put = self.commit_file if commit else self.write
        for manifest_id_, raw in manifests.items():
            existing = self.root / manifest_path(manifest_id_)
            if not existing.is_file() or existing.read_bytes() != raw:
                put(manifest_path(manifest_id_), raw)
        for manifest_id_, raw in disclosures.items():
            put(disclosure_path(manifest_id_), raw)
        return assess_measurement(root=self.root, manifest_id=manifest_id, run=run, state=self.state, git=self.git)


@pytest.fixture
def sc(tmp_path):
    return Scenario(tmp_path)


def test_t_b27_vii_manifest_then_access_then_run_is_preregistered(sc):
    raw, mc = sc.commit_manifest(manifest_doc())
    launch = sc.git.commit()
    disclosure = log(event(1, "CORPUS_ACCESSED", launch), event(2, "RUN_STARTED", launch, "frozen-run"))
    status = sc.assess({"HM-0001": raw}, {"HM-0001": disclosure}, sc.run("frozen-run", launch, raw, mc))
    assert status.generalization == "preregistered_heldout" and status.codes == ()


def test_t_b27_i_manifest_committed_after_access(sc):
    accessed = sc.git.commit()  # evaluation ran and results were read before the manifest existed
    early = log(event(1, "CORPUS_ACCESSED", accessed), event(2, "RUN_STARTED", accessed, "frozen-run"))
    raw, mc = sc.commit_manifest(manifest_doc())
    launch = sc.git.commit()
    status = sc.assess({"HM-0001": raw}, {"HM-0001": early}, sc.run("frozen-run", launch, raw, mc))
    assert status.generalization == "exploratory" and "HELDOUT:NOT_PREREGISTERED" in status.codes


def test_t_b27_i_access_recorded_under_another_manifest_counts(sc):
    first_raw, _ = sc.commit_manifest(manifest_doc("HM-0001"))
    accessed = sc.git.commit()
    other_log = log(event(1, "CORPUS_ACCESSED", accessed))
    raw, mc = sc.commit_manifest(manifest_doc("HM-0002"))
    launch = sc.git.commit()
    own = log(event(1, "RUN_STARTED", launch, "frozen-run"))
    status = sc.assess({"HM-0001": first_raw, "HM-0002": raw}, {"HM-0001": other_log, "HM-0002": own},
                       sc.run("frozen-run", launch, raw, mc), manifest_id="HM-0002")
    assert status.generalization == "exploratory" and "HELDOUT:NOT_PREREGISTERED" in status.codes


def test_t_b27_ii_launch_commit_not_descendant_or_missing_ref(sc):
    early_launch = sc.git.commit()
    raw, mc = sc.commit_manifest(manifest_doc())
    disclosure = log(event(1, "RUN_STARTED", mc, "frozen-run"))
    bad_launch = sc.assess({"HM-0001": raw}, {"HM-0001": disclosure}, sc.run("frozen-run", early_launch, raw, mc))
    assert "HELDOUT:NOT_PREREGISTERED" in bad_launch.codes
    no_ref = sc.assess({"HM-0001": raw}, {"HM-0001": disclosure}, sc.run("frozen-run", mc, raw, None))
    assert no_ref.generalization == "exploratory" and "HELDOUT:NOT_PREREGISTERED" in no_ref.codes


def test_t_b27_iii_launcher_without_committed_manifest_gives_no_corpus(sc):
    served = []
    for manifest_raw in (None, mbytes(manifest_doc())):  # absent / present but never committed
        with pytest.raises(SelfEvolutionError) as error:
            launch_heldout_access(root=sc.root, manifest_id="HM-0001", manifest=manifest_raw,
                                  event=event(1, "CORPUS_ACCESSED", sc.git.commit()), state=sc.state,
                                  git=sc.git, committer=sc.git, corpus_provider=lambda: served.append("corpus"))
        assert error.value.code == "HELDOUT:NOT_PREREGISTERED"
    assert served == [] and not (sc.root / disclosure_path("HM-0001")).exists()


def test_t_b27_iii_launcher_records_before_serving(sc):
    raw, _ = sc.commit_manifest(manifest_doc())
    launch = sc.git.commit()

    def provider():
        assert (sc.root / disclosure_path("HM-0001")).read_bytes().count(b"\n") == 1  # recorded first
        return "corpus"

    assert launch_heldout_access(root=sc.root, manifest_id="HM-0001", manifest=raw,
                                 event=event(1, "CORPUS_ACCESSED", launch), state=sc.state, git=sc.git,
                                 committer=sc.git, corpus_provider=provider) == "corpus"


def test_t_b27_iv_manifest_changed_after_commit_is_refused(sc):
    _, mc = sc.commit_manifest(manifest_doc())
    edited = mbytes({**manifest_doc(), "metrics": {"definitions": [{"name": "precision", "definition": "p"}],
                                                    "primary": "precision"}})
    sc.git.commit({manifest_path("HM-0001"): edited})
    launch = sc.git.commit()
    with pytest.raises(SelfEvolutionError) as error:
        launch_heldout_access(root=sc.root, manifest_id="HM-0001", manifest=edited,
                              event=event(1, "CORPUS_ACCESSED", launch), state=sc.state, git=sc.git,
                              committer=sc.git, corpus_provider=lambda: "corpus")
    assert error.value.code == "HELDOUT:NOT_PREREGISTERED"
    status = sc.assess({"HM-0001": edited}, {"HM-0001": b""}, sc.run("frozen-run", launch, edited, mc))
    assert status.generalization == "exploratory"


def test_t_b27_v_reuse_after_disclosure_is_exploratory(sc):
    raw, mc = sc.commit_manifest(manifest_doc())
    launch = sc.git.commit()
    disclosure = log(event(1, "RUN_STARTED", launch, "first-run"), event(2, "RESULTS_DISCLOSED", launch),
                     event(3, "RUN_STARTED", launch, "frozen-run"))
    status = sc.assess({"HM-0001": raw}, {"HM-0001": disclosure}, sc.run("frozen-run", launch, raw, mc))
    assert status.generalization == "exploratory" and "single_use_reused" in status.reasons


def test_t_b27_vi_rewritten_disclosure_log(sc):
    raw, mc = sc.commit_manifest(manifest_doc())
    launch = sc.git.commit()
    original = log(event(1, "CORPUS_ACCESSED", launch), event(2, "RUN_STARTED", launch, "frozen-run"))
    sc.git.commit({disclosure_path("HM-0001"): original})
    rewritten = log(event(1, "LABELS_ACCESSED", launch), event(2, "RUN_STARTED", launch, "frozen-run"))
    status = sc.assess({"HM-0001": raw}, {"HM-0001": rewritten}, sc.run("frozen-run", launch, raw, mc))
    assert status.generalization == "exploratory" and "HELDOUT:DISCLOSURE_LOG_REWRITTEN" in status.codes


def test_disclosure_append_is_append_only(sc):
    from opencheck.memory.heldout import append_disclosure_event

    launch = sc.git.commit()
    append_disclosure_event(sc.root, "HM-0001", event(1, "CORPUS_ACCESSED", launch))
    with pytest.raises(SelfEvolutionError):
        append_disclosure_event(sc.root, "HM-0001", event(1, "RUN_STARTED", launch, "frozen-run"))
    with pytest.raises(ValueError):
        append_disclosure_event(sc.root, "../../escape", event(2, "RUN_STARTED", launch))


def _ever_dev_scenario(tmp_path):
    """``frozen-app`` was registered held-out first, then a dev alias with the same tree appeared."""
    sc = Scenario(tmp_path, records=[record("frozen-app", ["heldout_frozen"])])
    sc.partition = commit_partition(sc.git, [
        record("frozen-app", ["heldout_frozen"]),
        record("frozen-copy", ["dev"], repo="example.org/copy", rev="copy-rev-0001", tree=h("tree:frozen-app")),
    ])
    sc.state = load_partition_state(sc.partition, sc.git)
    return sc


def test_t_b16_v_and_t_b28_ever_dev_target_gets_no_manifest_and_no_corpus(tmp_path):
    sc = _ever_dev_scenario(tmp_path)
    raw, mc = sc.commit_manifest(manifest_doc())
    served = []
    with pytest.raises(SelfEvolutionError) as error:
        launch_heldout_access(root=sc.root, manifest_id="HM-0001", manifest=raw,
                              event=event(1, "CORPUS_ACCESSED", sc.git.commit()), state=sc.state, git=sc.git,
                              committer=sc.git, corpus_provider=lambda: served.append("corpus"))
    assert error.value.code == "HELDOUT:TARGET_EVER_DEV" and served == []
    with pytest.raises(SelfEvolutionError) as assessed:
        sc.assess({"HM-0001": raw}, {"HM-0001": b""}, sc.run("frozen-run", mc, raw, mc))
    assert assessed.value.code == "HELDOUT:TARGET_EVER_DEV"


def test_manifest_schema_is_strict():
    with pytest.raises(SelfEvolutionError):
        parse_manifest(mbytes({**manifest_doc(), "reuse_policy": "MULTI_USE"}))
    with pytest.raises(SelfEvolutionError):
        parse_manifest(mbytes({**manifest_doc(), "results": {"recall": "0.9"}}))  # no disclosure fields inside
    assert load_model(DisclosureEventV1, canonical_json_bytes(event(1, "RUN_STARTED", "abcdef1", "r").model_dump()))


# --- Codex review High 1: the prior-access set is the repository's, judged on identity closure -------
def _preregistered_run(sc, manifest_id, launch=None):
    """Commit ``manifest_id`` for frozen-app, then record and bind one run of it."""
    raw, mc = sc.commit_manifest(manifest_doc(manifest_id))
    launch = launch or sc.git.commit()
    sc.commit_file(disclosure_path(manifest_id), log(event(1, "RUN_STARTED", launch, "frozen-run")))
    return sc.run("frozen-run", launch, raw, mc)


def test_h1_swapped_manifest_cannot_hide_access_under_another_manifest(sc):
    # A is accessed first; B is committed afterwards and the caller would only present B.
    sc.commit_manifest(manifest_doc("HM-0001"))
    accessed = sc.git.commit()
    sc.commit_file(disclosure_path("HM-0001"), log(event(1, "CORPUS_ACCESSED", accessed)))
    run = _preregistered_run(sc, "HM-0002")
    status = assess_measurement(root=sc.root, manifest_id="HM-0002", run=run, state=sc.state, git=sc.git)
    assert status.generalization == "exploratory" and "HELDOUT:NOT_PREREGISTERED" in status.codes
    assert "access_before_manifest" in status.reasons


def test_h1_deleted_manifest_and_log_are_still_seen_from_git_history(sc):
    raw_a, _ = sc.commit_manifest(manifest_doc("HM-0001"))
    accessed = sc.git.commit()
    sc.git.commit({disclosure_path("HM-0001"): log(event(1, "CORPUS_ACCESSED", accessed))})  # committed once
    run = _preregistered_run(sc, "HM-0002")
    # both A files removed from the working tree (the "omitted manifest" bypass)
    (sc.root / manifest_path("HM-0001")).unlink(missing_ok=True)
    (sc.root / disclosure_path("HM-0001")).unlink(missing_ok=True)
    status = assess_measurement(root=sc.root, manifest_id="HM-0002", run=run, state=sc.state, git=sc.git)
    assert status.generalization == "exploratory"
    assert "HELDOUT:DISCLOSURE_LOG_REWRITTEN" in status.codes  # a deleted log is a rewritten log
    assert raw_a  # A's target is still resolved from its committed bytes


def test_h1_orphan_disclosure_without_any_manifest_fails_closed(sc):
    sc.commit_file(disclosure_path("HM-0007"), log(event(1, "CORPUS_ACCESSED", sc.git.commit())))
    run = _preregistered_run(sc, "HM-0002")
    status = assess_measurement(root=sc.root, manifest_id="HM-0002", run=run, state=sc.state, git=sc.git)
    assert status.generalization == "exploratory" and "heldout_set_unresolved" in status.reasons


def test_h1_stray_record_name_fails_closed(sc):
    run = _preregistered_run(sc, "HM-0002")
    sc.write("docs/development/analysis-targets/heldout-manifests/HM-01.json", b"{}")
    status = assess_measurement(root=sc.root, manifest_id="HM-0002", run=run, state=sc.state, git=sc.git)
    assert status.generalization == "exploratory" and "heldout_set_unresolved" in status.reasons


@pytest.mark.parametrize("other", [
    # alias: a different key/repo with the same tree digest is the same target (§5.9)
    record("frozen-mirror", ["heldout_frozen"], repo="example.org/mirror", rev="mirror-rev-0001",
           tree=h("tree:frozen-app")),
    # same origin repository at another revision/tree
    record("frozen-older", ["heldout_frozen"], repo="example.org/frozen-app", rev="frozen-app-rev-0000",
           tree=h("tree:frozen-older")),
    # registered derivative (fork) of the target
    record("frozen-fork", ["heldout_frozen"], derived=("frozen-app",)),
])
def test_h1_access_under_an_identity_related_target_counts(tmp_path, other):
    sc = Scenario(tmp_path, records=[record("frozen-app", ["heldout_frozen"]), other])
    other_doc = manifest_doc("HM-0001", key=other["key"])
    other_doc["target"].update(repo_id=other["origin"]["repo_id"], revision=other["origin"]["revision"],
                               tree_digest=other["tree_digest"])
    sc.commit_manifest(other_doc)
    accessed = sc.git.commit()
    sc.commit_file(disclosure_path("HM-0001"), log(event(1, "LABELS_ACCESSED", accessed)))
    run = _preregistered_run(sc, "HM-0002")
    status = assess_measurement(root=sc.root, manifest_id="HM-0002", run=run, state=sc.state, git=sc.git)
    assert status.generalization == "exploratory" and "access_before_manifest" in status.reasons


def test_h1_unrelated_target_access_does_not_void(tmp_path):
    sc = Scenario(tmp_path, records=[record("frozen-app", ["heldout_frozen"]),
                                     record("other-app", ["heldout_frozen"])])
    sc.commit_manifest(manifest_doc("HM-0001", key="other-app"))
    accessed = sc.git.commit()
    sc.commit_file(disclosure_path("HM-0001"), log(event(1, "CORPUS_ACCESSED", accessed)))
    run = _preregistered_run(sc, "HM-0002")
    status = assess_measurement(root=sc.root, manifest_id="HM-0002", run=run, state=sc.state, git=sc.git)
    assert status.generalization == "preregistered_heldout" and status.codes == ()


def test_h1_results_disclosed_under_another_manifest_before_the_run(sc):
    sc.commit_manifest(manifest_doc("HM-0001"))
    raw, mc = sc.commit_manifest(manifest_doc("HM-0002"))
    other_run = sc.git.commit()  # A runs and discloses after B was committed (rule 1 alone passes)
    sc.commit_file(disclosure_path("HM-0001"), log(event(1, "RUN_STARTED", other_run, "other-run"),
                                             event(2, "RESULTS_DISCLOSED", other_run)))
    launch = sc.git.commit()
    sc.commit_file(disclosure_path("HM-0002"), log(event(1, "RUN_STARTED", launch, "frozen-run")))
    status = assess_measurement(root=sc.root, manifest_id="HM-0002", run=sc.run("frozen-run", launch, raw, mc),
                                state=sc.state, git=sc.git)
    assert status.generalization == "exploratory" and "target_results_disclosed" in status.reasons


# --- Codex review High 2: the run must be the pre-registered measurement ----------------------------
@pytest.mark.parametrize("overrides, reason", [
    ({"impl_revision": "9999999"}, "run_impl_revision_unbound"),
    ({"unit_id": "EXP-0951"}, "run_unit_mismatch"),
    ({"tree": h("tree:another-app")}, "run_target_mismatch"),
    ({"rev": "frozen-app-rev-0002"}, "run_target_mismatch"),
])
def test_h2_run_not_matching_the_manifest_is_not_preregistered(sc, overrides, reason):
    raw, mc = sc.commit_manifest(manifest_doc())
    launch = sc.git.commit()
    disclosure = log(event(1, "RUN_STARTED", launch, "frozen-run"))
    status = sc.assess({"HM-0001": raw}, {"HM-0001": disclosure}, sc.run("frozen-run", launch, raw, mc, **overrides))
    assert status.generalization == "exploratory"
    assert "HELDOUT:NOT_PREREGISTERED" in status.codes and reason in status.reasons


def test_h1_manifest_missing_from_the_working_tree_is_resolved_from_git(sc):
    sc.commit_manifest(manifest_doc("HM-0001"))
    accessed = sc.git.commit()
    sc.commit_file(disclosure_path("HM-0001"), log(event(1, "CORPUS_ACCESSED", accessed)))
    (sc.root / manifest_path("HM-0001")).unlink()  # only the manifest is withheld
    run = _preregistered_run(sc, "HM-0002")
    status = assess_measurement(root=sc.root, manifest_id="HM-0002", run=run, state=sc.state, git=sc.git)
    assert status.generalization == "exploratory" and "access_before_manifest" in status.reasons


def test_subprocess_git_committed_paths_include_deleted_and_renamed(tmp_path):
    import subprocess

    from opencheck.memory.gitport import SubprocessGit

    repo = tmp_path / "git-repo"
    folder = repo / "docs/development/analysis-targets/heldout-manifests"
    folder.mkdir(parents=True)

    def git(*args):
        subprocess.run(("git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                        "-c", "commit.gpgsign=false", *args), check=True, capture_output=True)

    git("init", "-q")
    (folder / "HM-0001.json").write_bytes(b"{}")
    (folder / "HM-0001.disclosure.jsonl").write_bytes(b"")
    git("add", "-A")
    git("commit", "-q", "-m", "add")
    git("mv", str(folder / "HM-0001.json"), str(folder / "HM-0009.json"))
    git("rm", "-q", str(folder / "HM-0001.disclosure.jsonl"))
    git("commit", "-q", "-m", "hide")
    prefix = "docs/development/analysis-targets/heldout-manifests/"
    assert set(SubprocessGit(repo).committed_paths(prefix.rstrip("/"))) == {
        prefix + "HM-0001.json", prefix + "HM-0001.disclosure.jsonl", prefix + "HM-0009.json"}


# --- Re-review High 1: a launcher-recorded access cannot be hidden (append-only integrity) ---------
def _launch(sc, manifest_id, raw, kind, at, run_id=None, committer=None):
    existing = sc.root / disclosure_path(manifest_id)
    seq = existing.read_bytes().count(b"\n") + 1 if existing.is_file() else 1
    return launch_heldout_access(root=sc.root, manifest_id=manifest_id, manifest=raw,
                                 event=event(seq, kind, at, run_id), state=sc.state, git=sc.git,
                                 committer=committer or sc.git, corpus_provider=lambda: "corpus")


def _a_accessed_then_b_run(sc):
    """A (same target) is accessed through the launcher before B exists; B then runs via the launcher."""
    raw_a, _ = sc.commit_manifest(manifest_doc("HM-0001"))
    _launch(sc, "HM-0001", raw_a, "CORPUS_ACCESSED", sc.git.commit())
    raw_b, mc_b = sc.commit_manifest(manifest_doc("HM-0002"))
    launch = sc.git.commit()
    _launch(sc, "HM-0002", raw_b, "RUN_STARTED", launch, "frozen-run")
    return sc.run("frozen-run", launch, raw_b, mc_b), launch


def _assess_b(sc, run):
    return assess_measurement(root=sc.root, manifest_id="HM-0002", run=run, state=sc.state, git=sc.git)


def test_h1r_launcher_commits_the_record_before_serving(sc):
    raw, _ = sc.commit_manifest(manifest_doc())
    launch = sc.git.commit()
    seen = []

    def provider():
        current = (sc.root / disclosure_path("HM-0001")).read_bytes()
        seen.append((sc.git.file_history(disclosure_path("HM-0001"))[-1][1] == current,
                     sc.git.dirty_paths("docs/development/analysis-targets/heldout-manifests")))
        return "corpus"

    assert launch_heldout_access(root=sc.root, manifest_id="HM-0001", manifest=raw,
                                 event=event(1, "CORPUS_ACCESSED", launch), state=sc.state, git=sc.git,
                                 committer=sc.git, corpus_provider=provider) == "corpus"
    assert seen == [(True, ())]  # durable and clean before the first byte of corpus


def test_h1r_preserved_launcher_records_are_preregistered(sc):
    raw, mc = sc.commit_manifest(manifest_doc("HM-0002"))
    launch = sc.git.commit()
    _launch(sc, "HM-0002", raw, "CORPUS_ACCESSED", launch)
    _launch(sc, "HM-0002", raw, "RUN_STARTED", launch, "frozen-run")
    status = _assess_b(sc, sc.run("frozen-run", launch, raw, mc))
    assert status.generalization == "preregistered_heldout" and status.codes == () and status.reasons == ()


def test_h1r_control_untampered_prior_access_is_exploratory(sc):
    run, _ = _a_accessed_then_b_run(sc)
    status = _assess_b(sc, run)
    assert status.generalization == "exploratory" and "access_before_manifest" in status.reasons


def _tamper(sc, launch, how):
    a_log = sc.root / disclosure_path("HM-0001")
    original = load_model(DisclosureEventV1, a_log.read_bytes().splitlines()[0])
    if how == "delete_rows":
        return b""
    if how == "forge_commit":  # same row, commit field moved after B's manifest
        return log(original.model_copy(update={"commit": launch}))
    return log(event(1, "RUN_STARTED", launch, "other-run"))  # "overwrite": a different row 1


@pytest.mark.parametrize("how", ["delete_rows", "forge_commit", "overwrite"])
@pytest.mark.parametrize("committed", [False, True], ids=["uncommitted", "committed"])
def test_h1r_hiding_a_launcher_recorded_access_fails_closed(sc, how, committed):
    run, launch = _a_accessed_then_b_run(sc)
    tampered = _tamper(sc, launch, how)
    (sc.commit_file if committed else sc.write)(disclosure_path("HM-0001"), tampered)
    status = _assess_b(sc, run)
    assert status.generalization == "exploratory" and status.codes
    assert "HELDOUT:DISCLOSURE_LOG_REWRITTEN" in status.codes  # the committed row is not preserved
    if not committed:
        assert "heldout_record_uncommitted" in status.reasons


def test_h1r_deleting_the_log_file_fails_closed(sc):
    run, _ = _a_accessed_then_b_run(sc)
    (sc.root / disclosure_path("HM-0001")).unlink()
    status = _assess_b(sc, run)
    assert "HELDOUT:DISCLOSURE_LOG_REWRITTEN" in status.codes and "heldout_record_uncommitted" in status.reasons


@pytest.mark.parametrize("whose", ["HM-0001", "HM-0002"])
def test_h1r_worktree_only_record_is_never_accepted(sc, whose):
    raw_a, _ = sc.commit_manifest(manifest_doc("HM-0001"))
    raw, mc = sc.commit_manifest(manifest_doc("HM-0002"))
    launch = sc.git.commit()
    sc.commit_file(disclosure_path("HM-0002"), log(event(1, "RUN_STARTED", launch, "frozen-run")))
    extra = log(event(1, "RUN_STARTED", launch, "x")) if whose == "HM-0001" else \
        log(event(1, "RUN_STARTED", launch, "frozen-run"), event(2, "RESULTS_DISCLOSED", launch))
    sc.write(disclosure_path(whose), extra)  # appended in the worktree, never committed
    status = _assess_b(sc, sc.run("frozen-run", launch, raw, mc))
    assert status.generalization == "exploratory" and "heldout_record_uncommitted" in status.reasons
    assert raw_a


def test_h1r_uncommitted_related_manifest_fails_closed(sc):
    run = _preregistered_run(sc, "HM-0002")
    sc.write(manifest_path("HM-0001"), mbytes(manifest_doc("HM-0001")))  # drafted, never committed
    status = _assess_b(sc, run)
    assert status.generalization == "exploratory" and "heldout_record_uncommitted" in status.reasons


def test_h1r_launcher_refuses_a_dirty_record_and_serves_nothing(sc):
    raw, _ = sc.commit_manifest(manifest_doc())
    launch = sc.git.commit()
    _launch(sc, "HM-0001", raw, "CORPUS_ACCESSED", launch)
    sc.write(disclosure_path("HM-0001"), b"")  # a committed row removed in the worktree
    served = []
    with pytest.raises(SelfEvolutionError) as error:
        launch_heldout_access(root=sc.root, manifest_id="HM-0001", manifest=raw,
                              event=event(1, "RUN_STARTED", launch, "r"), state=sc.state, git=sc.git,
                              committer=sc.git, corpus_provider=lambda: served.append("corpus"))
    assert error.value.code == "HELDOUT:NOT_PREREGISTERED" and served == []


def test_h1r_launcher_commit_failure_serves_nothing_and_stays_fail_closed(sc):
    raw, mc = sc.commit_manifest(manifest_doc())
    launch = sc.git.commit()
    sc.git.fail_commit = True
    served = []
    with pytest.raises(SelfEvolutionError) as error:
        launch_heldout_access(root=sc.root, manifest_id="HM-0001", manifest=raw,
                              event=event(1, "RUN_STARTED", launch, "frozen-run"), state=sc.state, git=sc.git,
                              committer=sc.git, corpus_provider=lambda: served.append("corpus"))
    assert error.value.code == "HELDOUT:NOT_PREREGISTERED" and served == []
    status = assess_measurement(root=sc.root, manifest_id="HM-0001", run=sc.run("frozen-run", launch, raw, mc),
                                state=sc.state, git=sc.git)
    assert status.generalization == "exploratory" and "heldout_record_uncommitted" in status.reasons


# --- Re-review High 2: records committed on any ref (other branches, diverged history) count -----------
def test_h2r_disclosure_only_on_another_ref_fails_closed(sc):
    sc.commit_manifest(manifest_doc("HM-0001"))
    accessed = sc.git.commit()
    sc.git.side_commit({disclosure_path("HM-0001"): log(event(1, "CORPUS_ACCESSED", accessed))})
    run = _preregistered_run(sc, "HM-0002")
    status = _assess_b(sc, run)
    assert status.generalization == "exploratory" and "HELDOUT:DISCLOSURE_LOG_REWRITTEN" in status.codes


def test_h2r_manifest_and_log_only_on_another_ref_are_seen(sc):
    side = sc.git.side_commit({manifest_path("HM-0001"): mbytes(manifest_doc("HM-0001"))})
    sc.git.side_commit({disclosure_path("HM-0001"): log(event(1, "CORPUS_ACCESSED", side))})
    run = _preregistered_run(sc, "HM-0002")
    status = _assess_b(sc, run)
    assert status.generalization == "exploratory" and "HELDOUT:DISCLOSURE_LOG_REWRITTEN" in status.codes


def test_h2r_launcher_refuses_to_extend_a_log_another_ref_disagrees_with(sc):
    raw, _ = sc.commit_manifest(manifest_doc())
    launch = sc.git.commit()
    sc.git.side_commit({disclosure_path("HM-0001"): log(event(1, "CORPUS_ACCESSED", launch))})
    served = []
    with pytest.raises(SelfEvolutionError) as error:
        launch_heldout_access(root=sc.root, manifest_id="HM-0001", manifest=raw,
                              event=event(1, "RUN_STARTED", launch, "r"), state=sc.state, git=sc.git,
                              committer=sc.git, corpus_provider=lambda: served.append("corpus"))
    assert error.value.code == "HELDOUT:DISCLOSURE_LOG_REWRITTEN" and served == []


# --- Real git: SubprocessGit / SubprocessDisclosureCommitter ------------------------------------------
_HM_DIR = "docs/development/analysis-targets/heldout-manifests"


class RealRepo:
    def __init__(self, tmp_path):
        import subprocess

        self._subprocess = subprocess
        self.root = tmp_path / "real-repo"
        (self.root / _HM_DIR).mkdir(parents=True)
        hooks = tmp_path / "no-hooks"
        hooks.mkdir()
        self.git("init", "-q", "-b", "main")
        for key, value in (("user.name", "t"), ("user.email", "t@example.invalid"), ("commit.gpgsign", "false"),
                           ("core.hooksPath", str(hooks))):
            self.git("config", key, value)

    def git(self, *args):
        result = self._subprocess.run(("git", "-C", str(self.root), *args), check=True, capture_output=True)
        return result.stdout.decode().strip()

    def commit(self, files=None, message="c"):
        for relative, raw in (files or {}).items():
            (self.root / relative).parent.mkdir(parents=True, exist_ok=True)
            (self.root / relative).write_bytes(raw)
            self.git("add", "--", relative)
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD")


def test_h2r_subprocess_git_searches_every_ref(tmp_path):
    from opencheck.memory.gitport import SubprocessGit

    repo = RealRepo(tmp_path)
    repo.commit()
    log_path, man_path = disclosure_path("HM-0001"), manifest_path("HM-0001")
    repo.git("checkout", "-q", "-b", "other")
    on_branch = repo.commit({man_path: b"{}", log_path: b"row\n"})
    repo.git("checkout", "-q", "--orphan", "diverged")  # history sharing no commit with main
    repo.git("rm", "-rq", "--cached", ".")
    disjoint = repo.commit({disclosure_path("HM-0003"): b"x\n"})
    repo.git("tag", "keep", "diverged")
    repo.git("checkout", "-q", "-f", "main")
    repo.git("branch", "-D", "diverged")  # only the tag still holds that history
    git = SubprocessGit(repo.root)
    assert set(git.committed_paths(_HM_DIR)) == {man_path, log_path, disclosure_path("HM-0003")}
    assert git.file_history(log_path) == ()  # HEAD ancestry alone misses it
    assert git.file_history(log_path, all_refs=True) == ((on_branch, b"row\n"),)
    assert git.file_history(disclosure_path("HM-0003"), all_refs=True) == ((disjoint, b"x\n"),)


def test_subprocess_git_dirty_paths_and_single_path_commit(tmp_path):
    from opencheck.memory.gitport import (
        SubprocessDisclosureCommitter,
        SubprocessGit,
    )

    repo = RealRepo(tmp_path)
    log_path, man_path = disclosure_path("HM-0001"), manifest_path("HM-0001")
    repo.commit({man_path: b"{}", log_path: b"a\n", manifest_path("HM-0002"): b"{}"})
    git = SubprocessGit(repo.root)
    assert git.dirty_paths(_HM_DIR) == ()
    (repo.root / log_path).write_bytes(b"a\nb\n")  # modified
    (repo.root / manifest_path("HM-0002")).unlink()  # deleted
    (repo.root / disclosure_path("HM-0004")).write_bytes(b"u\n")  # untracked
    (repo.root / manifest_path("HM-0005")).write_bytes(b"{}")
    repo.git("add", "--", manifest_path("HM-0005"))  # staged only
    assert set(git.dirty_paths(_HM_DIR)) == {log_path, manifest_path("HM-0002"), disclosure_path("HM-0004"),
                                             manifest_path("HM-0005")}
    commit = SubprocessDisclosureCommitter(repo.root).commit_disclosure(log_path, "record")
    assert commit == repo.git("rev-parse", "HEAD")
    assert repo.git("show", "--name-only", "--format=", commit).split() == [log_path]  # nothing else rode along
    assert log_path not in git.dirty_paths(_HM_DIR) and manifest_path("HM-0005") in git.dirty_paths(_HM_DIR)


def test_h1r_h2r_end_to_end_on_real_git(tmp_path):
    """Real repository: preserved records are preregistered; a reset that hides A's committed access
    while another ref still holds it, a committed deletion, or an uncommitted deletion all fail closed."""
    from opencheck.memory.gitport import (
        SubprocessDisclosureCommitter,
        SubprocessGit,
    )
    from opencheck.memory.paths import PARTITION_FILE

    from ._support import partition_bytes

    repo = RealRepo(tmp_path)
    partition = partition_bytes([record("frozen-app", ["heldout_frozen"])])
    repo.commit({PARTITION_FILE: partition})
    git, committer = SubprocessGit(repo.root), SubprocessDisclosureCommitter(repo.root)
    state = load_partition_state(partition, git)

    def launch(manifest_id, raw, seq, kind, at, run_id=None):
        return launch_heldout_access(root=repo.root, manifest_id=manifest_id, manifest=raw,
                                     event=event(seq, kind, at, run_id), state=state, git=git,
                                     committer=committer, corpus_provider=lambda: "corpus")

    def b_run_status():
        raw_b = mbytes(manifest_doc("HM-0002"))
        mc_b = repo.commit({manifest_path("HM-0002"): raw_b})
        at = repo.commit()
        assert launch("HM-0002", raw_b, 1, "RUN_STARTED", at, "frozen-run") == "corpus"
        parsed = parse_manifest(raw_b)
        run = manifest("frozen-run", "EXP-0950", "frozen-app", sealed_at=at, launch_commit=at,
                       impl_revision="2222222", heldout_manifest_ref={
                           "manifest_id": "HM-0002", "digest": model_digest(parsed), "commit": mc_b})
        return assess_measurement(root=repo.root, manifest_id="HM-0002", run=run, state=state, git=git)

    clean = b_run_status()  # nothing else on the target: pre-registered
    assert clean.generalization == "preregistered_heldout" and clean.codes == ()

    before_a = repo.git("rev-parse", "HEAD")
    raw_a = mbytes(manifest_doc("HM-0001"))
    repo.commit({manifest_path("HM-0001"): raw_a})
    assert launch("HM-0001", raw_a, 1, "CORPUS_ACCESSED", repo.git("rev-parse", "HEAD")) == "corpus"
    repo.git("branch", "kept")  # some ref still holds A's committed access
    repo.git("reset", "-q", "--hard", before_a)  # HEAD no longer has A at all
    hidden = assess_measurement(root=repo.root, manifest_id="HM-0002", run=None, state=state, git=git)
    assert hidden.generalization == "exploratory" and "HELDOUT:DISCLOSURE_LOG_REWRITTEN" in hidden.codes

    repo.git("reset", "-q", "--hard", "kept")
    repo.git("branch", "-D", "kept")
    (repo.root / disclosure_path("HM-0001")).write_bytes(b"")  # uncommitted deletion of the row
    dirty = assess_measurement(root=repo.root, manifest_id="HM-0002", run=None, state=state, git=git)
    assert "heldout_record_uncommitted" in dirty.reasons and "HELDOUT:DISCLOSURE_LOG_REWRITTEN" in dirty.codes
    repo.commit({disclosure_path("HM-0001"): b""})  # ... and committed
    committed = assess_measurement(root=repo.root, manifest_id="HM-0002", run=None, state=state, git=git)
    assert committed.generalization == "exploratory" and "HELDOUT:DISCLOSURE_LOG_REWRITTEN" in committed.codes


# --- Real git: ever_dev is a positive existence search over every ref (§5.9 S-B2, re-review 3) ------

_FROZEN = parse_manifest(mbytes(manifest_doc()))


def _diverged(tmp_path, exposure, heldout, base=()):
    """Common base → branch ``exposure`` commits ``exposure`` (records or raw bytes); ``main`` commits
    ``heldout``. Returns ``(current partition bytes on main, SubprocessGit)``."""
    from opencheck.memory.gitport import SubprocessGit
    from opencheck.memory.paths import PARTITION_FILE

    from ._support import partition_bytes

    repo = RealRepo(tmp_path)
    repo.commit({PARTITION_FILE: partition_bytes(list(base))})
    repo.git("checkout", "-q", "-b", "exposure")
    repo.commit({PARTITION_FILE: exposure if isinstance(exposure, bytes) else partition_bytes(list(exposure))})
    repo.git("checkout", "-q", "main")
    current = partition_bytes(list(heldout))
    repo.commit({PARTITION_FILE: current})
    git = SubprocessGit(repo.root)
    assert all(b"dev-exposure-marker" not in raw for _, raw in git.file_history(PARTITION_FILE))  # HEAD misses it
    return current, git


_ANCHOR = record("anchor-app", ["dev"])
_HELD = record("frozen-app", ["heldout_frozen"])


def _marked(rec):
    rec["history"][-1]["reason"] = "dev-exposure-marker"
    return rec


@pytest.mark.parametrize("exposed, heldout", [
    ([_marked(record("frozen-app", ["dev"]))], [_HELD]),  # same key
    ([_marked(record("frozen-copy", ["dev"], repo="example.org/copy", rev="copy-rev-0001", tree=h("tree:copy"),
                     aliases=("frozen-app",)))], [_HELD]),  # alias
    ([_marked(record("frozen-copy", ["dev"], repo="example.org/copy", rev="copy-rev-0001",
                     tree=h("tree:frozen-app")))], [_HELD]),  # same tree digest
    ([_marked(record("frozen-rev2", ["dev"], repo="example.org/frozen-app", rev="frozen-app-rev-0002",
                     tree=h("tree:rev2")))], [_HELD]),  # same origin repository
    ([_marked(record("upstream-app", ["dev"]))],  # derived_from ancestor exposed on the other ref
     [record("upstream-app", ["heldout_frozen"]), record("frozen-app", ["heldout_frozen"], derived=("upstream-app",))]),
    ([record("bridge-app", ["heldout_reserved"], repo="example.org/bridge", rev="b-rev-0001", tree=h("tree:mid"),
             aliases=("frozen-app",)),  # transitive: alias → shared tree → dev
      _marked(record("mid-app", ["dev"], repo="example.org/mid", rev="m-rev-0001", tree=h("tree:mid")))], [_HELD]),
], ids=["key", "alias", "tree", "origin", "derived_from", "transitive"])
def test_r3_dev_on_a_diverged_branch_blocks_heldout_registration(tmp_path, exposed, heldout):
    current, git = _diverged(tmp_path, [_ANCHOR, *exposed], [_ANCHOR, *heldout], base=[_ANCHOR])
    with pytest.raises(SelfEvolutionError) as error:
        load_partition_state(current, git)
    assert (error.value.code, error.value.detail) == ("WIKI:PARTITION_DEV_REENTRY", "any_ref")


def test_r3_move_to_dev_on_another_ref_makes_the_target_ever_dev(tmp_path):
    """Held-out first (common base), then a held-out → dev move on another ref: not a re-entry, but the
    target is ``ever_dev`` everywhere, so no held-out manifest/evaluation is accepted on ``main``."""
    from opencheck.memory.heldout import validate_manifest_target

    moved = _marked(record("frozen-app", ["heldout_frozen", "dev"]))
    current, git = _diverged(tmp_path, [_ANCHOR, moved], [_ANCHOR, _HELD, record("other-app", ["dev"])],
                             base=[_ANCHOR, _HELD])
    state = load_partition_state(current, git)
    assert state.records["frozen-app"].ever_dev is False  # own (HEAD) history has no dev row
    assert state.ever_dev("frozen-app") and state.ref_dev_exposures("frozen-app")
    with pytest.raises(SelfEvolutionError) as error:
        validate_manifest_target(_FROZEN, state)
    assert error.value.code == "HELDOUT:TARGET_EVER_DEV"


def test_r3_unparsable_blob_on_another_ref_is_no_classification(tmp_path):
    """r6 rule: a blob the production loader rejects never classified anything (no reader honours it), so
    it is ignored — not unresolved — and an unrelated held-out target is accepted."""
    from opencheck.memory.heldout import validate_manifest_target

    current, git = _diverged(tmp_path, b'{"schema": "target-partition-v1", "targets": [{"key": "frozen-app"',
                             [_ANCHOR, _HELD], base=[_ANCHOR])
    state = load_partition_state(current, git)
    assert not state.refs_unresolved and state.ref_dev_exposures("frozen-app") == ()
    assert not state.ever_dev("frozen-app")
    validate_manifest_target(_FROZEN, state)  # passes


def test_r3_unrelated_rows_on_a_diverged_branch_are_neither_ever_dev_nor_rewrite(tmp_path):
    """A normal branch adding *other* targets (dev or held-out) is no dev exposure and no rewrite."""
    from opencheck.memory.heldout import validate_manifest_target

    branch = [_ANCHOR, _HELD, _marked(record("other-app", ["dev"])), record("spare-app", ["heldout_reserved"])]
    current, git = _diverged(tmp_path, branch, [_ANCHOR, _HELD, record("late-app", ["heldout_frozen"])],
                             base=[_ANCHOR, _HELD])
    state = load_partition_state(current, git)
    assert not state.refs_unresolved and state.ref_dev_exposures("frozen-app") == ()
    assert not state.ever_dev("frozen-app") and not state.ever_dev("late-app")
    validate_manifest_target(_FROZEN, state)  # passes


# --- Real git: ever_dev search is path-independent (§5.9 S-B2, re-review 4: rename bypass) ----------

_MOVED = "docs/archive/partition-old.json"


def _renamed(tmp_path, exposure, heldout, base=(), moved=_MOVED, *, same_commit=False):
    """Common base → branch ``exposure`` moves the partition with ``git mv`` to ``moved`` and commits
    ``exposure`` there (in the move commit itself when ``same_commit``); ``main`` commits ``heldout`` at
    the canonical path. Returns ``(current partition bytes on main, SubprocessGit, RealRepo)``."""
    from opencheck.memory.gitport import SubprocessGit
    from opencheck.memory.paths import PARTITION_FILE

    from ._support import partition_bytes

    repo = RealRepo(tmp_path)
    repo.commit({PARTITION_FILE: partition_bytes(list(base))})
    repo.git("checkout", "-q", "-b", "exposure")
    (repo.root / moved).parent.mkdir(parents=True, exist_ok=True)
    repo.git("mv", PARTITION_FILE, moved)
    raw = exposure if isinstance(exposure, bytes) else partition_bytes(list(exposure))
    if not same_commit:
        repo.commit(message="move")
    repo.commit({moved: raw}, message="dev on the moved path")
    repo.git("checkout", "-q", "main")
    current = partition_bytes(list(heldout))
    repo.commit({PARTITION_FILE: current})
    git = SubprocessGit(repo.root)
    # The fixed canonical path on every ref misses the exposure: only the path-independent search sees it.
    assert all(b"dev-exposure-marker" not in raw for _, raw in git.file_history(PARTITION_FILE, all_refs=True))
    return current, git, repo


@pytest.mark.parametrize("exposed, heldout", [
    ([_marked(record("frozen-app", ["dev"]))], [_HELD]),  # same key
    ([_marked(record("frozen-copy", ["dev"], repo="example.org/copy", rev="copy-rev-0001", tree=h("tree:copy"),
                     aliases=("frozen-app",)))], [_HELD]),  # alias
    ([_marked(record("frozen-copy", ["dev"], repo="example.org/copy", rev="copy-rev-0001",
                     tree=h("tree:frozen-app")))], [_HELD]),  # same tree digest
    ([_marked(record("frozen-rev2", ["dev"], repo="example.org/frozen-app", rev="frozen-app-rev-0002",
                     tree=h("tree:rev2")))], [_HELD]),  # same origin repository
    ([_marked(record("upstream-app", ["dev"]))],  # derived_from ancestor exposed on the moved path
     [record("upstream-app", ["heldout_frozen"]), record("frozen-app", ["heldout_frozen"], derived=("upstream-app",))]),
    ([record("bridge-app", ["heldout_reserved"], repo="example.org/bridge", rev="b-rev-0001", tree=h("tree:mid"),
             aliases=("frozen-app",)),  # transitive: alias → shared tree → dev
      _marked(record("mid-app", ["dev"], repo="example.org/mid", rev="m-rev-0001", tree=h("tree:mid")))], [_HELD]),
], ids=["key", "alias", "tree", "origin", "derived_from", "transitive"])
def test_r4_dev_under_a_renamed_partition_on_another_ref_blocks_heldout(tmp_path, exposed, heldout):
    current, git, _ = _renamed(tmp_path, [_ANCHOR, *exposed], [_ANCHOR, *heldout], base=[_ANCHOR])
    with pytest.raises(SelfEvolutionError) as error:
        load_partition_state(current, git)
    assert (error.value.code, error.value.detail) == ("WIKI:PARTITION_DEV_REENTRY", "any_ref")


@pytest.mark.parametrize("moved, same_commit", [
    (_MOVED, False),
    ("notes/anything.txt", True),  # move + edit in one commit, non-JSON name: no rename detection relied on
], ids=["mv-then-edit", "mv-and-edit-one-commit"])
def test_r4_move_to_dev_under_a_rename_makes_the_target_ever_dev(tmp_path, moved, same_commit):
    """Held-out first (common base); another ref ``git mv``s the partition and moves the target to dev
    there. ``main``'s own history is clean, yet the target is ``ever_dev``: no held-out manifest."""
    from opencheck.memory.heldout import validate_manifest_target

    moved_rec = _marked(record("frozen-app", ["heldout_frozen", "dev"]))
    current, git, _ = _renamed(tmp_path, [_ANCHOR, moved_rec], [_ANCHOR, _HELD, record("other-app", ["dev"])],
                               base=[_ANCHOR, _HELD], moved=moved, same_commit=same_commit)
    state = load_partition_state(current, git)
    assert state.records["frozen-app"].ever_dev is False and not state.refs_unresolved
    assert state.ever_dev("frozen-app") and state.ref_dev_exposures("frozen-app")
    with pytest.raises(SelfEvolutionError) as error:
        validate_manifest_target(_FROZEN, state)
    assert error.value.code == "HELDOUT:TARGET_EVER_DEV"


def test_r4_escaped_marker_spelling_is_still_partition_shaped(tmp_path):
    """Every JSON spelling of the schema marker is found: ``\\u0031`` decodes to ``1``."""
    from ._support import partition_bytes

    raw = partition_bytes([_ANCHOR, _marked(record("frozen-app", ["dev"]))]).replace(
        b'"target-partition-v1"', b'"target-partition-v\\u0031"')
    assert b"target-partition-v1" not in raw
    current, git, _ = _renamed(tmp_path, raw, [_ANCHOR, _HELD], base=[_ANCHOR])
    with pytest.raises(SelfEvolutionError) as error:
        load_partition_state(current, git)
    assert (error.value.code, error.value.detail) == ("WIKI:PARTITION_DEV_REENTRY", "any_ref")


@pytest.mark.parametrize("raw", [
    b'{"schema": "target-partition-v1", "targets": [{"key": "frozen-app"',  # truncated
    b'{"schema": "target-partition-v1", "targets": [{"key": "frozen-app", "partition": "dev"}]}',  # invalid
], ids=["truncated", "schema-invalid"])
def test_r4_unparsable_blob_under_a_rename_is_ignored(tmp_path, raw):
    """r6 rule: an unparsable blob under a moved path is no partition (ignored, not unresolved)."""
    from opencheck.memory.heldout import validate_manifest_target

    current, git, _ = _renamed(tmp_path, raw, [_ANCHOR, _HELD], base=[_ANCHOR])
    state = load_partition_state(current, git)
    assert not state.refs_unresolved and not state.ever_dev("frozen-app")
    validate_manifest_target(_FROZEN, state)  # passes


@pytest.mark.parametrize("raw", [
    b'{"schema": "target-partition-v1", "targets": [{"key": "frozen-app"',  # truncated
    b'{"note": "\\q"}\n{"schema": "target-partition-v1", "targets": [',  # broken escape, then truncated
], ids=["truncated", "broken-escape"])
def test_r6_damaging_a_valid_dev_commit_afterwards_hides_nothing(tmp_path, raw):
    """The attack rebuilt on the valid-parse rule: a valid dev classification committed under a moved path
    and then overwritten by a damaged blob is still found from the valid commit — the target is
    ``ever_dev`` (here a re-entry: dev not provably after the held-out row) and the partition is rejected."""
    current, git, repo = _renamed(tmp_path, [_ANCHOR, _marked(record("frozen-app", ["dev"]))],
                                  [_ANCHOR, _HELD], base=[_ANCHOR])
    repo.git("checkout", "-q", "exposure")
    repo.commit({_MOVED: raw}, message="damage the dev version")
    repo.git("checkout", "-q", "main")
    with pytest.raises(SelfEvolutionError) as error:
        load_partition_state(current, git)
    assert (error.value.code, error.value.detail) == ("WIKI:PARTITION_DEV_REENTRY", "any_ref")


def test_r4_dev_commit_kept_only_by_the_reflog_is_still_an_exposure(tmp_path):
    """A moved-path dev commit whose branch was deleted is still in the reflog: still ``ever_dev``."""
    moved_rec = _marked(record("frozen-app", ["heldout_frozen", "dev"]))
    current, git, repo = _renamed(tmp_path, [_ANCHOR, moved_rec], [_ANCHOR, _HELD], base=[_ANCHOR, _HELD])
    repo.git("branch", "-D", "exposure")
    assert repo.git("branch", "--list") == "* main"
    state = load_partition_state(current, git)
    assert state.ever_dev("frozen-app")


def test_r4_normal_rename_and_marker_mentions_are_not_ever_dev(tmp_path):
    """A rename with no dev classification of the target, other targets' dev rows under the new path, and
    files that only mention the marker (source, Markdown, JSON Schema, another JSON object) are no exposure."""
    from opencheck.memory.heldout import validate_manifest_target

    branch = [_ANCHOR, _HELD, _marked(record("other-app", ["dev"])), record("spare-app", ["heldout_reserved"])]
    current, git, repo = _renamed(tmp_path, branch, [_ANCHOR, _HELD, record("late-app", ["heldout_frozen"])],
                                  base=[_ANCHOR, _HELD])
    repo.git("checkout", "-q", "-b", "mentions")
    repo.commit({
        "src/contracts.py": b'SCHEMA = "target-partition-v1"  # frozen-app dev\n',
        "docs/partition.md": b"`target-partition-v1`: frozen-app is dev in this example\n",
        "schemas/target-partition-v1.schema.json": json.dumps(
            {"properties": {"schema": {"const": "target-partition-v1"}}, "title": "frozen-app dev"}).encode(),
        "notes/events.jsonl": b'{"note": "target-partition-v1"}\n',
    })
    repo.git("checkout", "-q", "main")
    state = load_partition_state(current, git)
    assert not state.refs_unresolved and state.ref_dev_exposures("frozen-app") == ()
    assert not state.ever_dev("frozen-app") and not state.ever_dev("late-app")
    validate_manifest_target(_FROZEN, state)  # passes


def test_r4_dev_blob_introduced_only_by_a_merge_commit_is_found(tmp_path):
    """An evil merge that moves the partition and writes the dev classification in the merge commit
    itself (in neither parent) is still an exposure: merges are diffed against each parent."""
    from opencheck.memory.gitport import SubprocessGit
    from opencheck.memory.paths import PARTITION_FILE

    from ._support import partition_bytes

    repo = RealRepo(tmp_path)
    repo.commit({PARTITION_FILE: partition_bytes([_ANCHOR])})
    repo.git("checkout", "-q", "-b", "side")
    repo.commit({"README": b"side\n"})
    repo.git("checkout", "-q", "-b", "merged", "main")
    repo.commit({"NOTES": b"merged\n"})
    repo.git("merge", "-q", "--no-ff", "--no-commit", "side")
    (repo.root / _MOVED).parent.mkdir(parents=True, exist_ok=True)
    repo.git("mv", PARTITION_FILE, _MOVED)
    merge = repo.commit({_MOVED: partition_bytes([_ANCHOR, _marked(record("frozen-app", ["dev"]))])}, message="m")
    assert len(repo.git("rev-list", "--parents", "-n", "1", merge).split()) == 3  # a real merge commit
    repo.git("checkout", "-q", "main")
    current = partition_bytes([_ANCHOR, _HELD])
    repo.commit({PARTITION_FILE: current})
    with pytest.raises(SelfEvolutionError) as error:
        load_partition_state(current, SubprocessGit(repo.root))
    assert (error.value.code, error.value.detail) == ("WIKI:PARTITION_DEV_REENTRY", "any_ref")


# --- Real git: history overlays never mask a dev commit (§5.9 S-B2, re-review 5 High 1: git replace) --

def _replaced_dev_commit(tmp_path):
    """Held-out first (common base); another ref ``git mv``s the partition and moves the target to dev,
    then ``git replace <dev-commit> <clean-parent>`` masks that commit. Returns ``(current, git, repo,
    dev_commit)``; ordinary (replacement-honouring) git no longer shows the dev classification."""
    moved_rec = _marked(record("frozen-app", ["heldout_frozen", "dev"]))
    current, git, repo = _renamed(tmp_path, [_ANCHOR, moved_rec], [_ANCHOR, _HELD], base=[_ANCHOR, _HELD])
    dev_commit = repo.git("rev-parse", "exposure")
    repo.git("replace", dev_commit, f"{dev_commit}^")
    assert b"dev-exposure-marker" not in repo.git("log", "--all", "--reflog", "-p").encode()  # masked
    return current, git, repo, dev_commit


def test_r5_git_replace_of_the_dev_commit_is_read_through(tmp_path):
    """The original dev commit is read (``--no-replace-objects``): the exposure itself is found, and the
    replace ref is reported as an overlay, so the target is ``ever_dev`` and no manifest is accepted."""
    from opencheck.memory.heldout import validate_manifest_target
    from opencheck.memory.partition import _spells_marker

    current, git, _, dev_commit = _replaced_dev_commit(tmp_path)
    assert any(commit == dev_commit and b"dev-exposure-marker" in raw
               for commit, _, raw in git.content_versions(_spells_marker))
    assert git.graph_overlays() == (f"refs/replace/{dev_commit}",)
    state = load_partition_state(current, git)
    assert (dev_commit, "frozen-app") in state.ref_dev_exposures("frozen-app")  # found, not only flagged
    assert state.refs_unresolved and state.ever_dev("frozen-app")
    with pytest.raises(SelfEvolutionError) as error:
        validate_manifest_target(_FROZEN, state)
    assert error.value.code == "HELDOUT:TARGET_EVER_DEV"


def test_r5_replace_config_and_inherited_env_cannot_re_enable_the_overlay(tmp_path, monkeypatch):
    """``core.useReplaceRefs=true`` in the repository and a relocated ``GIT_REPLACE_REF_BASE`` are ignored."""
    import importlib

    from opencheck.memory import gitport
    from opencheck.memory.partition import _spells_marker

    current, _, repo, dev_commit = _replaced_dev_commit(tmp_path)
    repo.git("config", "core.useReplaceRefs", "true")
    monkeypatch.setenv("GIT_REPLACE_REF_BASE", "refs/replace/")
    monkeypatch.setenv("GIT_NAMESPACE", "elsewhere")
    reloaded = importlib.reload(gitport)
    try:
        git = reloaded.SubprocessGit(repo.root)
        assert dev_commit in {commit for commit, _, _ in git.content_versions(_spells_marker)}
        assert load_partition_state(current, git).ref_dev_exposures("frozen-app")
    finally:
        monkeypatch.delenv("GIT_REPLACE_REF_BASE")
        monkeypatch.delenv("GIT_NAMESPACE")
        importlib.reload(gitport)


def test_r5_graft_that_splices_out_the_dev_commit_is_ignored(tmp_path):
    """A later clean commit grafted onto the base (reflog expired, nothing gc'd) hides the dev commit from
    graft-honouring git; grafts are disabled for every read and the grafts file is an overlay."""
    moved_rec = _marked(record("frozen-app", ["heldout_frozen", "dev"]))
    current, git, repo = _renamed(tmp_path, [_ANCHOR, moved_rec], [_ANCHOR, _HELD], base=[_ANCHOR, _HELD])
    repo.git("checkout", "-q", "exposure")
    dev_commit = repo.git("rev-parse", "HEAD")
    clean = repo.commit({_MOVED: repo.git("show", f"{dev_commit}^:{_MOVED}").encode() + b"\n"}, message="clean")
    base = repo.git("rev-parse", "main~1")
    repo.git("checkout", "-q", "main")
    (repo.root / ".git" / "info").mkdir(exist_ok=True)
    (repo.root / ".git" / "info" / "grafts").write_text(f"{clean} {base}\n")
    repo.git("reflog", "expire", "--expire=now", "--all")
    masked = repo.git("-c", "advice.graftFileDeprecated=false", "log", "--all", "--reflog", "-p")
    assert "dev-exposure-marker" not in masked  # graft-honouring git no longer reaches the dev commit
    assert git.graph_overlays() == ("info/grafts",)
    state = load_partition_state(current, git)
    assert (dev_commit, "frozen-app") in state.ref_dev_exposures("frozen-app")
    assert state.refs_unresolved and state.ever_dev("frozen-app")


def test_r5_shallow_boundary_is_an_overlay_that_fails_closed(tmp_path):
    """A shallow boundary (history behind it possibly absent) cannot be read through: unresolved."""
    current, git, repo = _renamed(tmp_path, [_ANCHOR, record("other-app", ["dev"])], [_ANCHOR, _HELD],
                                  base=[_ANCHOR])
    assert git.graph_overlays() == ()
    assert not load_partition_state(current, git).refs_unresolved
    (repo.root / ".git" / "shallow").write_text(repo.git("rev-parse", "main~1") + "\n")
    assert git.graph_overlays() == ("shallow",)
    state = load_partition_state(current, git)
    assert state.refs_unresolved and state.ever_dev("frozen-app")


def test_r5_fake_overlay_makes_every_target_ever_dev():
    from ._support import partition_bytes

    git = FakeGit()
    current = partition_bytes([_ANCHOR, _HELD])
    git.commit({"docs/development/analysis-targets/target-partition.json": current})
    assert not load_partition_state(current, git).ever_dev("frozen-app")
    git.overlays = ("refs/replace/" + "a" * 40,)
    assert load_partition_state(current, git).ever_dev("frozen-app")


def test_r5_every_git_process_runs_without_replacements_or_grafts(tmp_path, monkeypatch):
    """Reads, the ``cat-file --batch`` stream and the committer all use ``--no-replace-objects`` and the
    overlay-free environment."""
    import os
    import subprocess

    from opencheck.memory import gitport

    seen = []
    real_run, real_popen = subprocess.run, subprocess.Popen

    def run(argv, **kwargs):
        seen.append((tuple(argv), kwargs["env"]))
        return real_run(argv, **kwargs)

    def popen(argv, **kwargs):
        seen.append((tuple(argv), kwargs["env"]))
        return real_popen(argv, **kwargs)

    repo = RealRepo(tmp_path)
    repo.commit({"a.json": b'{"schema": "target-partition-v1"}'})
    monkeypatch.setattr(gitport.subprocess, "run", run)
    monkeypatch.setattr(gitport.subprocess, "Popen", popen)
    git = gitport.SubprocessGit(repo.root)
    git.content_versions(lambda raw: True)
    git.file_history("a.json", all_refs=True)
    git.is_ancestor("HEAD", "HEAD")
    git.graph_overlays()
    (repo.root / disclosure_path("HM-0001")).write_bytes(b"row\n")
    gitport.SubprocessDisclosureCommitter(repo.root).commit_disclosure(disclosure_path("HM-0001"), "m")
    assert {argv[4] for argv, _ in seen} >= {"log", "cat-file", "show", "merge-base", "for-each-ref", "add", "commit"}
    for argv, env in seen:
        assert argv[:2] == ("git", "--no-replace-objects"), argv
        assert env["GIT_NO_REPLACE_OBJECTS"] == "1" and env["GIT_GRAFT_FILE"] == os.devnull


# --- Partition shape is the target-partition structure, not a marker mention (re-review 5 High 2) ------

_JSONL_MENTION = b'{"note": "target-partition-v1"}\n{"note": "ordinary event"}\n'


@pytest.mark.parametrize("raw", [
    _JSONL_MENTION,  # marker mention + an ordinary line: not one JSON document, still no partition
    b'{"note": "ordinary event"}\n{"event": "x", "schema_ref": "target-partition-v1"}\n',  # accidental 2 lines
    b'{"note": "target-partition-v1"} trailing words\n',
    b'{"wrapper": {"schema": "target-partition-v1", "targets": []}}\n{"x": 1}\n',  # nested: not top level
    b'{"schema": "other-v1", "targets": [], "note": "target-partition-v1"',  # truncated, another schema
    b'{"title": "x", "examples": ["target-partition-v1"]',  # truncated, marker only as an array item
    b'# Partition\n\n```json\n{"schema": "target-partition-v1", "targets": []}\n```\n',  # Markdown example
    b'[{"schema": "target-partition-v1", "targets": []}]',  # top-level array: no reader's partition
    b'{"schema": {"const": "target-partition-v1"}}',  # JSON Schema shape
    b'{"key": "schema", "value": "target-partition-v1"}\n',  # value-as-key confusion
], ids=["jsonl-mention", "jsonl-accidental", "trailing-text", "nested", "truncated-other-schema",
        "truncated-array-item", "markdown", "array", "json-schema", "key-value-confusion"])
def test_r5_marker_mentions_are_not_partitions(raw):
    from opencheck.memory.partition import _partitions_in

    assert _partitions_in(raw) == ()


@pytest.mark.parametrize("raw", [
    b'{"schema": "target-partition-v1", "targets": [{"key": "frozen-app"',  # truncated
    b'{\n  "schema": "target-partition-v1",\n  "targets": [\n    {\n      "key": "frozen-app",\n      "par',
    b'{"schema": "target-partition-v1", "targets": [{"key": "frozen-app", "partition": "dev"}]}',  # invalid
    b'{"targets": [{"key": "a"}], "sch\\u0065ma": "target-partition-v\\u0031"}',  # escaped, invalid
    b'{"schema": "x", "schema": "target-partition-v1", "targets": [1]}',  # invalid targets
    b'# Example\n{"schema": "target-partition-v1", "targets": []}\n',  # a JSON line inside Markdown
    b'\xef\xbb\xbf {"schema": "target-partition-v1", "targets": []}',  # BOM: the loader rejects it
    b'{"a": {"b": "}"}, "c": "{", "schema": "target-partition-v1"',  # brackets inside strings, truncated
    b'{"note": "\\q"}\n{"schema": "target-partition-v1", "targets": [',  # broken escape (r6 H1 shape)
], ids=["truncated", "pretty-truncated", "schema-invalid", "escaped", "duplicate-key", "markdown-line",
        "bom", "brackets-in-strings", "broken-escape"])
def test_r6_damaged_partitions_are_no_partition(raw):
    """r6 rule: a blob the production loader rejects (whole and per line) is no partition — ignored."""
    from opencheck.memory.partition import _partitions_in

    assert _partitions_in(raw) == ()


@pytest.mark.parametrize("raw", [
    b'{"note": "ordinary"}\n{"schema": "target-partition-v1", "targets": []}\n',  # a JSONL line
    b'{"note": "\\q"}\n{"schema": "target-partition-v1", "targets": []}\n',  # after a broken escape (H1)
    b'{"schema": "target-partition-v1", "targets": []}\n{"x": 1}\n',  # valid partition + trailing line
    b'{"schema": "target-partition-v\\u0031", "targets": []}',  # escaped marker: the loader decodes it
    b'{"schema": "x", "schema": "target-partition-v1", "targets": []}',  # duplicate key: loader keeps last
], ids=["jsonl-line", "after-broken-escape", "trailing-line", "escaped", "duplicate-key"])
def test_r6_valid_partitions_are_found_whole_or_per_line(raw):
    """Whatever the loader accepts is a partition: the whole blob or any one JSONL line of it, regardless
    of a damaged neighbour line (the r5 lexical walk stopped at the broken escape: H1)."""
    from opencheck.memory.partition import _partitions_in

    assert [document.schema_ for document in _partitions_in(raw)] == ["target-partition-v1"]


def test_r5_marker_jsonl_on_another_ref_does_not_block_heldout(tmp_path):
    """The re-review 5 false positive: ordinary JSONL that mentions the marker, committed anywhere, is not
    a partition: refs stay resolved and an unrelated held-out target is accepted."""
    from opencheck.memory.heldout import validate_manifest_target

    current, git, repo = _renamed(tmp_path, [_ANCHOR, record("other-app", ["dev"])],
                                  [_ANCHOR, _HELD], base=[_ANCHOR])
    repo.git("checkout", "-q", "-b", "events")
    repo.commit({"notes/events.jsonl": _JSONL_MENTION,
                 "notes/more.jsonl": b'{"a": 1}\n{"b": "target-partition-v1"}\n'})
    repo.git("checkout", "-q", "main")
    repo.commit({"logs/run.jsonl": _JSONL_MENTION})
    state = load_partition_state(current, git)
    assert not state.refs_unresolved and state.ref_dev_exposures("frozen-app") == ()
    assert not state.ever_dev("frozen-app")
    validate_manifest_target(_FROZEN, state)  # passes


@pytest.mark.parametrize("first", [b'{"note": "x"}', b'{"note": "\\q"}', b'{"note": "open'],
                         ids=["ordinary", "broken-escape", "open-string"])
def test_r6_dev_partition_jsonl_line_after_a_damaged_line_is_found(tmp_path, first):
    """The r6 H1 scenario: a damaged first line (bad escape, open string) no longer hides a valid dev
    partition on a later JSONL line under a moved path on another ref — it is read and rejected."""
    dev_doc = json.dumps({"schema": "target-partition-v1",
                          "targets": [_ANCHOR, _marked(record("frozen-app", ["dev"]))]}).encode()
    current, git, _ = _renamed(tmp_path, first + b"\n" + dev_doc + b"\n", [_ANCHOR, _HELD], base=[_ANCHOR])
    with pytest.raises(SelfEvolutionError) as error:
        load_partition_state(current, git)
    assert (error.value.code, error.value.detail) == ("WIKI:PARTITION_DEV_REENTRY", "any_ref")


def _same_bytes_at_two_paths(tmp_path, raw):
    """Held-out first (common base); branch ``exposure`` commits ``raw`` at ``a.json`` and then the same
    bytes at the canonical path; ``main`` stays held-out. Returns ``(current, git, (a_commit, canon_commit))``."""
    from opencheck.memory.gitport import SubprocessGit
    from opencheck.memory.paths import PARTITION_FILE

    from ._support import partition_bytes

    repo = RealRepo(tmp_path)
    repo.commit({PARTITION_FILE: partition_bytes([_ANCHOR, _HELD])})
    repo.git("checkout", "-q", "-b", "exposure")
    first = repo.commit({"a.json": raw}, message="a.json first")
    second = repo.commit({PARTITION_FILE: raw}, message="same bytes at the canonical path")
    repo.git("checkout", "-q", "main")
    current = partition_bytes([_ANCHOR, _HELD, record("other-app", ["dev"])])
    repo.commit({PARTITION_FILE: current})
    return current, SubprocessGit(repo.root), (first, second)


def test_r6_classification_is_by_bytes_only_valid_dev_found_at_both_paths(tmp_path):
    """The r6 H2 class is gone: classification is keyed by bytes alone (no path, no canonical flag). The
    same valid dev bytes at ``a.json`` and then at the canonical path are an exposure in both commits."""
    from opencheck.memory.heldout import validate_manifest_target

    from ._support import partition_bytes

    moved = partition_bytes([_ANCHOR, _marked(record("frozen-app", ["heldout_frozen", "dev"]))])
    current, git, commits = _same_bytes_at_two_paths(tmp_path, moved)
    state = load_partition_state(current, git)
    assert {(commit, "frozen-app") for commit in commits} <= set(state.ref_dev_exposures("frozen-app"))
    assert state.ever_dev("frozen-app")
    with pytest.raises(SelfEvolutionError) as error:
        validate_manifest_target(_FROZEN, state)
    assert error.value.code == "HELDOUT:TARGET_EVER_DEV"


def test_r6_same_damaged_bytes_at_both_paths_classify_alike(tmp_path):
    """Damaged bytes at ``a.json`` and then at the canonical path (another ref) are no partition at either
    path: no unresolved state, no exposure, held-out accepted — no first-path-wins cache outcome."""
    from opencheck.memory.heldout import validate_manifest_target

    damaged = b'{"note": "\\q"}\n{"schema": "target-partition-v1", "targets": [{"key": "frozen-app"'
    current, git, _ = _same_bytes_at_two_paths(tmp_path, damaged)
    state = load_partition_state(current, git)
    assert not state.refs_unresolved and state.ref_dev_exposures("frozen-app") == ()
    assert not state.ever_dev("frozen-app")
    validate_manifest_target(_FROZEN, state)  # passes


def test_r6_mentions_jsonl_and_damaged_files_anywhere_do_not_block_heldout(tmp_path):
    """Zero false positives: marker mentions, accidental JSONL and damaged partition files committed on
    another ref and on ``main`` are not partitions; refs stay resolved and the held-out target passes."""
    from opencheck.memory.heldout import validate_manifest_target

    current, git, repo = _renamed(tmp_path, [_ANCHOR, record("other-app", ["dev"])],
                                  [_ANCHOR, _HELD], base=[_ANCHOR])
    noise = {
        "src/contracts.py": b'SCHEMA = "target-partition-v1"  # frozen-app dev\n',
        "docs/partition.md": b'```json\n{"schema": "target-partition-v1", "targets": []}\n```\n',
        "notes/events.jsonl": b'{"note": "\\q"}\n{"b": "target-partition-v1", "frozen-app": "dev"}\n',
        "notes/damaged.json": b'{"schema": "target-partition-v1", "targets": [{"key": "frozen-app", "partition": "dev"',
        "notes/invalid.json": b'{"schema": "target-partition-v1", "targets": [{"key": "frozen-app", "partition": "dev"}]}',
    }
    repo.git("checkout", "-q", "-b", "noise")
    repo.commit(noise)
    repo.git("checkout", "-q", "main")
    repo.commit({f"main-{path.replace('/', '-')}": raw for path, raw in noise.items()})
    state = load_partition_state(current, git)
    assert not state.refs_unresolved and state.ref_dev_exposures("frozen-app") == ()
    assert not state.ever_dev("frozen-app")
    validate_manifest_target(_FROZEN, state)  # passes
