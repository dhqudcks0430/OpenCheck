"""Rebuild a shallow checkout as a single-commit, non-shallow repository with an identical tree (EXP-0020 input preparation).

Product intake refuses shallow repositories (PITFALLS#측정-10). The rebuilt repository contains exactly ``git archive HEAD``
of the source checkout, committed once; it is accepted only when its tree id equals the source HEAD tree id, i.e. the
content (paths, modes, bytes) is identical. Usage:

    python3 -m evaluation.harnesses.crossfile.flatten_snapshot <pairs_in.json> <pairs_out.json> <dest_root>
"""

from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path

_IDENTITY = {"GIT_AUTHOR_NAME": "snapshot", "GIT_AUTHOR_EMAIL": "snapshot@invalid", "GIT_COMMITTER_NAME": "snapshot",
             "GIT_COMMITTER_EMAIL": "snapshot@invalid", "GIT_AUTHOR_DATE": "2000-01-01T00:00:00Z",
             "GIT_COMMITTER_DATE": "2000-01-01T00:00:00Z", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}


def _git(repo: Path, *args: str, data: bytes | None = None) -> bytes:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | _IDENTITY
    return subprocess.run(["git", "-C", str(repo), *args], input=data, capture_output=True, env=env, check=True, timeout=1800).stdout


def flatten(src: Path, dest: Path) -> dict:
    src_tree = _git(src, "rev-parse", "HEAD^{tree}").decode().strip()
    if dest.exists():
        raise FileExistsError(dest)
    dest.mkdir(parents=True)
    _git(dest, "init", "-q", "-b", "main")
    archive = _git(src, "archive", "--format=tar", "HEAD")
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(dest, filter="tar")
    _git(dest, "add", "-A", "-f")
    _git(dest, "commit", "-q", "--no-verify", "-m", "snapshot")
    dest_tree = _git(dest, "rev-parse", "HEAD^{tree}").decode().strip()
    return {"src_tree": src_tree, "dest_tree": dest_tree, "tree_ok": src_tree == dest_tree,
            "commit": _git(dest, "rev-parse", "HEAD").decode().strip()}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pairs_in", type=Path)
    ap.add_argument("pairs_out", type=Path)
    ap.add_argument("dest_root", type=Path)
    a = ap.parse_args(argv)
    pairs = json.loads(a.pairs_in.read_text())
    for p in pairs:
        info = flatten(Path(p["snapshot"]), a.dest_root / Path(p["snapshot"]).name)
        p.update({"source_snapshot": p["snapshot"], "snapshot": str(a.dest_root / Path(p["snapshot"]).name), "flatten": info})
        print(p["id"], p["project"], "tree_ok" if info["tree_ok"] else "TREE_MISMATCH", flush=True)
    a.pairs_out.write_text(json.dumps(pairs, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
