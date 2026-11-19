"""EXP-0020 input preparation: a shallow checkout is rebuilt with an identical tree and is no longer shallow."""

from __future__ import annotations

import os
import subprocess

from evaluation.harnesses.crossfile.flatten_snapshot import _git, flatten


def test_flatten_preserves_tree_and_is_not_shallow(tmp_path):
    upstream = tmp_path / "up"
    upstream.mkdir()
    _git(upstream, "init", "-q", "-b", "main")
    (upstream / "a.py").write_text("x = 1\n")
    (upstream / "pkg").mkdir()
    (upstream / "pkg" / "run.sh").write_text("#!/bin/sh\n")
    os.chmod(upstream / "pkg" / "run.sh", 0o755)
    _git(upstream, "add", "-A")
    _git(upstream, "commit", "-q", "-m", "one")
    (upstream / "a.py").write_text("x = 2\n")
    _git(upstream, "commit", "-qam", "two")
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{upstream}", str(shallow)], check=True)
    assert _git(shallow, "rev-parse", "--is-shallow-repository").strip() == b"true"
    info = flatten(shallow, tmp_path / "flat")
    assert info["tree_ok"] and info["src_tree"] == _git(upstream, "rev-parse", "HEAD^{tree}").decode().strip()
    assert _git(tmp_path / "flat", "rev-parse", "--is-shallow-repository").strip() == b"false"
