"""01-T1 — snapshot pin, complete inventory, skip records and the one decode rule (design 01 §4.1-§4.5, §9)."""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from opencheck.core.repo_map import (
    InventoryEntryV1,
    build_repo_inventory,
    decode_served,
    pin_snapshot,
)
from opencheck.graph.cpg.discovery import SnapshotUnpinnable
from opencheck.graph.cpg.paths import PathEscapeError


def _repo(tmp_path: Path) -> Path:
    (tmp_path / "app.py").write_text("import os\n")
    (tmp_path / "big.py").write_text("x = '" + "a" * 200 + "'\n")
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    (tmp_path / "README.md").write_text("# docs\n")
    (tmp_path / "logo.png").write_bytes(b"\x89PNG\x00\x00binary\x00data\n")  # binary (NUL byte)
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "mod.py").write_text("y = 1\n")
    vendor = tmp_path / "node_modules"; vendor.mkdir()
    (vendor / "junk.py").write_text("z = 2\n")
    return tmp_path


def _by_path(inv) -> dict:
    return {e.path: e for e in inv.entries}


def test_classification(tmp_path: Path) -> None:
    # Amendment cl. 11a: served (readable + within size) and provenance (origin) are SEPARATE axes; served=false
    # only for a concrete reason (binary / oversize), never for vendor/manifest/non-source.
    inv = build_repo_inventory(_repo(tmp_path), repo_label="t", max_served_bytes=100)
    e = _by_path(inv)
    assert e["app.py"].served is True and e["app.py"].excluded_reason is None and e["app.py"].lang == "python"
    assert e["app.py"].provenance == "first_party"
    assert e["big.py"].served is False and e["big.py"].excluded_reason == "OVERSIZE"
    assert e["pyproject.toml"].served is True and e["pyproject.toml"].lang is None  # manifest readable, not source
    assert e["README.md"].served is True and e["README.md"].lang is None  # readable non-source, searchable
    assert e["logo.png"].served is False and e["logo.png"].excluded_reason == "BINARY"
    assert e["pkg/mod.py"].served is True


def test_vendor_enumerated_and_served_with_tag(tmp_path: Path) -> None:
    # Vendored code is NOT silently excluded: it is enumerated, served (readable), and tagged provenance=vendor —
    # so it stays floor-obligated, exactly as cl. 11a requires. README (non-source) is also present now.
    inv = build_repo_inventory(_repo(tmp_path), repo_label="t", max_served_bytes=100)
    e = _by_path(inv)
    assert "node_modules/junk.py" in e
    assert e["node_modules/junk.py"].served is True and e["node_modules/junk.py"].provenance == "vendor"
    assert "README.md" in e


def test_counts_and_totals(tmp_path: Path) -> None:
    inv = build_repo_inventory(_repo(tmp_path), repo_label="t", max_served_bytes=100)
    # served: app.py, pyproject.toml, README.md, pkg/mod.py, node_modules/junk.py (5). not served: big.py
    # (OVERSIZE), logo.png (BINARY).
    assert inv.served_count == 5
    assert inv.excluded_count == len(inv.entries) - inv.served_count
    assert inv.bytes_total == sum(e.bytes for e in inv.entries)


def test_entries_sorted(tmp_path: Path) -> None:
    inv = build_repo_inventory(_repo(tmp_path), repo_label="t")
    paths = [e.path for e in inv.entries]
    assert paths == sorted(paths)


def test_deterministic_digest(tmp_path: Path) -> None:
    a = build_repo_inventory(_repo(tmp_path), repo_label="t")
    b = build_repo_inventory(tmp_path, repo_label="t")
    assert a.snapshot.tree_digest == b.snapshot.tree_digest


def test_digest_changes_with_content(tmp_path: Path) -> None:
    before = build_repo_inventory(_repo(tmp_path), repo_label="t").snapshot.tree_digest
    (tmp_path / "app.py").write_text("import sys\n")
    after = build_repo_inventory(tmp_path, repo_label="t").snapshot.tree_digest
    assert before != after


def test_revision_and_labels(tmp_path: Path) -> None:
    inv = build_repo_inventory(_repo(tmp_path), repo_label="repo-x", revision="deadbeef")
    assert inv.snapshot.repo == "repo-x" and inv.snapshot.revision == "deadbeef"
    assert len(inv.snapshot.tree_digest) == 64


def test_filesystem_symlink_is_a_recorded_skip(tmp_path: Path) -> None:
    # design 01 §9 "누락 없음": a filesystem fixture's symlink gets the same reason as a git one, never read.
    _repo(tmp_path)
    (tmp_path / "link.py").symlink_to(tmp_path / "app.py")
    inv = build_repo_inventory(tmp_path, repo_label="t")
    assert [(s.path, s.reason) for s in inv.skipped] == [("link.py", "SYMLINK")]
    assert "link.py" not in _by_path(inv)


def test_root_must_be_a_directory(tmp_path: Path) -> None:
    (tmp_path / "f").write_text("x")
    with pytest.raises(PathEscapeError):
        pin_snapshot(tmp_path / "f", repo_label="t")


def test_setup_py_is_served_as_source(tmp_path: Path) -> None:
    # setup.py is a manifest AND executable Python: source classification wins (served within limit).
    (tmp_path / "app.py").write_text("x = 1\n")
    (tmp_path / "setup.py").write_text("from setuptools import setup\nsetup()\n")
    inv = build_repo_inventory(tmp_path, repo_label="t")
    e = _by_path(inv)
    assert e["setup.py"].served is True and e["setup.py"].lang == "python" and e["setup.py"].excluded_reason is None


def test_oversized_setup_py_is_oversize_not_manifest(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("x = 1\n")
    (tmp_path / "setup.py").write_text("y = '" + "a" * 500 + "'\n")
    inv = build_repo_inventory(tmp_path, repo_label="t", max_served_bytes=100)
    e = _by_path(inv)
    assert e["setup.py"].served is False and e["setup.py"].excluded_reason == "OVERSIZE"


# ------------------------------------------------------------------------------------------- 01-T1 (design 01 §9)

GIT = shutil.which("git")
needs_git = pytest.mark.skipif(GIT is None, reason="git not installed")


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"})


def test_each_unserved_file_has_its_concrete_reason(tmp_path: Path) -> None:
    (tmp_path / "ok.py").write_text("x = 1\n")
    (tmp_path / "bin.dat").write_bytes(b"ab\x00cd")
    (tmp_path / "u16.txt").write_bytes("hi\n".encode("utf-16"))  # BOM + NULs: text, not binary
    (tmp_path / "bad.py").write_bytes(b"x = '\xff\xfe\xfa'\n")  # no BOM, not UTF-8
    (tmp_path / "big.py").write_text("y" * 50)
    e = _by_path(pin_snapshot(tmp_path, repo_label="t", max_served_bytes=40).inventory)
    assert {p: e[p].excluded_reason for p in e} == {
        "ok.py": None, "bin.dat": "BINARY", "u16.txt": None, "bad.py": "UNDECODABLE", "big.py": "OVERSIZE"}
    assert all(x.served == (x.excluded_reason is None) for x in e.values())
    with pytest.raises(ValueError):
        InventoryEntryV1(path="a", lang=None, bytes=0, content_hash="0" * 64, served=True,
                         excluded_reason="BINARY", provenance="first_party")


def test_pinned_contents_hold_only_served_bytes_and_are_read_once(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n")
    (tmp_path / "b.dat").write_bytes(b"\x00")
    pinned = pin_snapshot(tmp_path, repo_label="t")
    assert dict(pinned.contents) == {"a.py": b"x = 1\n"}
    (tmp_path / "a.py").write_text("changed\n")  # a later disk change is invisible to the pin
    assert pinned.contents["a.py"] == b"x = 1\n"
    with pytest.raises(TypeError):
        pinned.contents["a.py"] = b""  # type: ignore[index]
    assert pinned.inventory.snapshot.source == "filesystem"
    assert (pinned.inventory.snapshot.revision, pinned.inventory.snapshot.worktree_dirty) == (None, None)


@pytest.mark.parametrize(("raw", "encoding", "lines"), [
    (b"a\nb\n", "utf-8", ("a", "b")),
    (b"\xef\xbb\xbfa\r\nb", "utf-8-sig", ("a", "b")),
    ("a\nb\n".encode("utf-16-le").join([b"\xff\xfe", b""]), "utf-16", ("a", "b")),
    ("a\r\nb".encode("utf-32"), "utf-32", ("a", "b")),
    (b"a\r\nb\r\n", "utf-8", ("a", "b")),
    (b"one\xe2\x80\xa8two", "utf-8", ("one\u2028two",)),  # U+2028 is not a line break
    (b"", "utf-8", ("",)),  # as the old _lines: an empty file is one empty line
])
def test_decode_rule(raw: bytes, encoding: str, lines: tuple[str, ...]) -> None:
    decoded = decode_served(raw)
    assert (decoded.encoding, decoded.lines) == (encoding, lines)


def test_content_hash_is_the_raw_bytes_hash(tmp_path: Path) -> None:
    raw = b"\xef\xbb\xbfx = 1\n"
    (tmp_path / "bom.py").write_bytes(raw)
    entry = _by_path(pin_snapshot(tmp_path, repo_label="t").inventory)["bom.py"]
    assert entry.served and entry.content_hash == hashlib.sha256(raw).hexdigest()


@needs_git
def test_git_snapshot_records_every_skip_and_the_revision(tmp_path: Path) -> None:
    root = tmp_path / "r"
    root.mkdir()
    _git(root, "init", "-q")
    (root / "a.py").write_text("x = 1\n")
    (root / "gone.py").write_text("y\n")
    (root / "link.py").symlink_to(root / "a.py")
    sub = tmp_path / "sub"
    sub.mkdir()
    _git(sub, "init", "-q")
    (sub / "s.py").write_text("s\n")
    _git(sub, "add", "s.py")
    _git(sub, "commit", "-q", "-m", "s")
    _git(root, "add", "a.py", "gone.py", "link.py")
    _git(root, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub), "vendored")
    _git(root, "commit", "-q", "-m", "init")
    (root / "gone.py").unlink()  # tracked, deleted in the work tree
    pinned = pin_snapshot(root, repo_label="t")
    snap = pinned.inventory.snapshot
    assert snap.source == "git" and snap.revision is not None and len(snap.revision) == 40
    assert snap.worktree_dirty is True  # the deletion is an uncommitted change
    assert {s.path: s.reason for s in pinned.inventory.skipped} == {
        "gone.py": "MISSING_TRACKED", "link.py": "SYMLINK", "vendored": "GITLINK"}
    assert set(_by_path(pinned.inventory)) == {".gitmodules", "a.py"}


@needs_git
def test_git_failure_with_dot_git_is_unpinnable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "r"
    root.mkdir()
    _git(root, "init", "-q")
    (root / "a.py").write_text("x\n")
    monkeypatch.setenv("PATH", str(tmp_path / "no-bin"))  # git is no longer runnable
    with pytest.raises(SnapshotUnpinnable):
        pin_snapshot(root, repo_label="t")


@needs_git
def test_same_bytes_different_commit_changes_only_the_revision(tmp_path: Path) -> None:
    root = tmp_path / "r"
    root.mkdir()
    _git(root, "init", "-q")
    (root / "a.py").write_text("x\n")
    _git(root, "add", "a.py")
    _git(root, "commit", "-q", "-m", "one")
    first = pin_snapshot(root, repo_label="t").inventory
    _git(root, "commit", "-q", "--allow-empty", "-m", "two")
    second = pin_snapshot(root, repo_label="t").inventory
    assert first.snapshot.tree_digest == second.snapshot.tree_digest
    assert first.snapshot.revision != second.snapshot.revision
    assert first.snapshot.worktree_dirty is False
    assert first.entries == second.entries


def _committed(tmp_path: Path) -> Path:
    root = tmp_path / "r"
    root.mkdir()
    _git(root, "init", "-q")
    (root / "a.py").write_text("x = 1\n")
    (root / "b.py").write_text("y = 2\n")
    _git(root, "add", "a.py", "b.py")
    _git(root, "commit", "-q", "-m", "init")
    return root


@needs_git
def test_pinning_never_runs_target_configured_commands(tmp_path: Path) -> None:
    # design 01 §5 step 4: a target's .git/config may select an fsmonitor hook and clean filter commands; pinning
    # (inventory + revision + dirty state) must run none of them.
    root = _committed(tmp_path)
    marker = tmp_path / "marker"
    hook = tmp_path / "hook.sh"
    hook.write_text(f"#!/bin/sh\ntouch {marker}\ncat\n")
    hook.chmod(0o755)
    (root / ".gitattributes").write_text("* filter=x\n")
    _git(root, "config", "filter.x.clean", str(hook))
    _git(root, "config", "core.fsmonitor", str(hook))
    marker.unlink(missing_ok=True)
    (root / "a.py").write_text("x = 3\n")  # stale stat info: `git status` would run the clean filter
    pinned = pin_snapshot(root, repo_label="t")
    assert not marker.exists()
    assert pinned.inventory.snapshot.revision is not None and pinned.inventory.snapshot.worktree_dirty is True
    subprocess.run(["git", "-C", str(root), "status", "--porcelain"], capture_output=True, check=False)
    assert marker.exists()  # the fixture is live: plain `git status` does run the target's command


@needs_git
def test_dirty_state_from_index_head_and_pinned_bytes(tmp_path: Path) -> None:
    root = _committed(tmp_path)
    assert pin_snapshot(root, repo_label="t").inventory.snapshot.worktree_dirty is False
    (root / "a.py").write_text("x = 9\n")  # unstaged edit
    assert pin_snapshot(root, repo_label="t").inventory.snapshot.worktree_dirty is True
    _git(root, "add", "a.py")  # staged-only: work tree == index, index != HEAD
    assert pin_snapshot(root, repo_label="t").inventory.snapshot.worktree_dirty is True
    _git(root, "reset", "-q", "--hard")
    assert pin_snapshot(root, repo_label="t").inventory.snapshot.worktree_dirty is False
    (root / "b.py").unlink()  # deleted tracked file
    pinned = pin_snapshot(root, repo_label="t")
    assert pinned.inventory.snapshot.worktree_dirty is True
    assert [(s.path, s.reason) for s in pinned.inventory.skipped] == [("b.py", "MISSING_TRACKED")]


@needs_git
def test_gitlink_is_classified_by_index_mode(tmp_path: Path) -> None:
    root = _committed(tmp_path)
    sha = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, check=True,
                         text=True).stdout.strip()
    _git(root, "update-index", "--add", "--cacheinfo", f"160000,{sha},sub")
    skipped = {s.path: s.reason for s in pin_snapshot(root, repo_label="t").inventory.skipped}
    assert skipped == {"sub": "GITLINK"}  # checkout absent: still a gitlink, not MISSING_TRACKED
    (root / "sub").write_text("secret = 1\n")  # a regular file occupying the gitlink path is never read
    pinned = pin_snapshot(root, repo_label="t")
    assert {s.path: s.reason for s in pinned.inventory.skipped} == {"sub": "GITLINK"}
    assert "sub" not in pinned.contents and "sub" not in _by_path(pinned.inventory)


@needs_git
def test_tracked_file_replaced_by_directory_is_special_file(tmp_path: Path) -> None:
    root = _committed(tmp_path)
    (root / "b.py").unlink()
    (root / "b.py").mkdir()
    pinned = pin_snapshot(root, repo_label="t")
    assert {s.path: s.reason for s in pinned.inventory.skipped} == {"b.py": "SPECIAL_FILE"}
    assert pinned.inventory.snapshot.worktree_dirty is True


@needs_git
def test_tracked_regular_file_replaced_by_a_symlink_is_dirty(tmp_path: Path) -> None:
    root = _committed(tmp_path)
    (root / "b.py").unlink()
    (root / "b.py").symlink_to("a.py")  # a regular index entry whose worktree leaf is now a symlink
    pinned = pin_snapshot(root, repo_label="t")
    assert {s.path: s.reason for s in pinned.inventory.skipped} == {"b.py": "SYMLINK"}
    assert "b.py" not in pinned.contents
    assert pinned.inventory.snapshot.worktree_dirty is True
