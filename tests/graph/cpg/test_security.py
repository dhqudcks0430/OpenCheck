"""T8 security: path escape / symlinks rejected, hostile Joern output cannot forge records, queries invariant."""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from opencheck.graph.cpg import (
    CpgSubstrateError,
    build_envelope,
    build_envelope_from_inventory,
)
from opencheck.graph.cpg.queries import (
    parse_structure_output,
    query_set_hash,
    structure_query,
)
from opencheck.threat_models import PolicyError
from tests.graph.cpg.support import FakeExecutor, policies


@pytest.fixture
def workdir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("w")


@pytest.mark.parametrize("bad", ["../evil.py", "/etc/passwd.py", "a/../b.py", "a//b.py", "./a.py", "a\\b.py", "a\x00.py"])
def test_escaping_inventory_paths_are_path_escape(workdir: Path, bad: str) -> None:
    with pytest.raises(CpgSubstrateError) as caught:
        build_envelope_from_inventory({bad: b"x\n"}, policies=policies(), executor=FakeExecutor(), workdir_base=workdir)
    assert caught.value.code == "PATH_ESCAPE"


@pytest.mark.parametrize("kind", ["file", "dir", "outside"])
def test_symlinks_are_rejected(tmp_path: Path, workdir: Path, kind: str) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text("x = 1\n")
    outside = tmp_path / "secret"
    outside.mkdir()
    (outside / "s.py").write_text("secret = 1\n")
    if kind == "file":
        os.symlink(repo / "a.py", repo / "b.py")
    elif kind == "dir":
        os.symlink(outside, repo / "linked")
    else:
        os.symlink(outside / "s.py", repo / "c.py")
    with pytest.raises(CpgSubstrateError) as caught:
        build_envelope(repo, policies=policies(), executor=FakeExecutor(), workdir_base=workdir)
    assert caught.value.code == "PATH_ESCAPE"


def test_hostile_structure_records_cannot_forge_entries(workdir: Path) -> None:
    def hostile(src: Path) -> str:
        return "\n".join([
            "OCFILE|a.py",
            "OCFILE|a.py|OCMETHOD|0|a.py|x|x|1|1|-1|-1",                 # delimiter smuggling → malformed
            "OCMETHOD|0|../../etc/passwd|evil|evil|1|1|-1|-1",           # escaping path → unmapped
            "OCMETHOD|1|/abs/a.py|evil|evil|1|1|-1|-1",                  # absolute outside input root → unmapped
            "OCMETHOD|2|a.py|" + "n" * 300 + "|f|1|2|-1|-1",             # oversize name → skipped, never cut
            "OCMETHOD|3|a.py|ok|a.ok|x|2|-1|-1",                         # non-numeric line → malformed
            "OCMETHOD|4|a.py|nolines|a.nolines|-1|-1|-1|-1",             # no line → no forged span
            "OCMETHOD|5|a.py|good|a.good|1|2|-1|-1",
            "OCCALL|a.py|2|0||5|-1",                                     # expression call target → dynamic gap
            "OCCALL|a.py|2|4|" + "c" * 300 + "|5|-1",                     # oversize callee name → skipped
            "OCDONE|structure",
        ]) + "\n"
    module = build_envelope_from_inventory({"a.py": b"x\ny\n"}, policies=policies(), executor=FakeExecutor(structure=hostile),
                                           workdir_base=workdir).projection.modules[0]
    assert [s.name for s in module.symbols] == ["good"]
    assert {g.kind: g.count for g in module.coverage.gaps} == {
        "DYNAMIC_CALL_TARGET": 1, "MALFORMED_STRUCTURE_RECORD": 2, "OVERSIZE_RECORD": 2, "UNLOCATED_RECORD": 1,
        "UNMAPPED_STRUCTURE_RECORD": 2}
    assert module.calls == ()
    assert module.coverage.parse_ratio == "1/1"


def test_structure_parser_requires_completion_marker() -> None:
    assert not parse_structure_output("OCFILE|a.py\n").complete
    assert parse_structure_output("OCFILE|a.py\nOCDONE|structure\n").complete


def test_queries_never_contain_target_derived_text(workdir: Path) -> None:
    hostile_name = 'x");System.exit(1);.py'
    payload = b'"); System.exit(1); println("pwn\nrequest.args\nexecute()  # SINK\n'
    executor = FakeExecutor()
    build_envelope_from_inventory({hostile_name: payload, "b.py": b"y\n"}, policies=policies(), executor=executor,
                                  workdir_base=workdir)
    other = FakeExecutor()
    build_envelope_from_inventory({"z.py": b"z\n"}, policies=policies(), executor=other, workdir_base=workdir)
    assert executor.scripts and len(executor.scripts) == len(other.scripts)

    def normalized(script: str) -> str:
        return re.sub(r'importCpg\("[^"]*"\)', 'importCpg("<cpg>")', script)

    for mine, theirs in zip(executor.scripts, other.scripts, strict=True):
        assert "System.exit" not in mine and "pwn" not in mine
        assert normalized(mine) == normalized(theirs)  # query text is independent of the target


def test_query_path_is_validated_not_escaped() -> None:
    with pytest.raises(PolicyError):
        structure_query('/tmp/x"); System.exit(1); ("')
    with pytest.raises(PolicyError):
        structure_query("/tmp/../etc/cpg.bin")


def test_query_set_is_a_function_of_code_constants_and_policy_only() -> None:
    assert query_set_hash(policies()) == query_set_hash(policies())
    with pytest.raises(ValueError):
        query_set_hash({"javascript": policies()["python"]})  # a policy cannot be relabelled to another language
