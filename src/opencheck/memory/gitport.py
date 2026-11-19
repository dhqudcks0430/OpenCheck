"""Git port: ancestry, committed file history and the held-out disclosure commit (spec §5.9, §5.10).

Partition history rewrites, disclosure-log rewrites and pre-registration ordering are judged
against *committed* git history, never against values a file claims about itself.

* ``SubprocessGit`` runs only read-only commands (``merge-base --is-ancestor``, ``log``, ``show``,
  ``status``, ``cat-file --batch``, ``for-each-ref``, ``rev-parse``); it never writes, commits or pushes. ``committed_paths`` and
  ``file_history(..., all_refs=True)`` search **every ref** (``--all --full-history``: other branches,
  tags, stash and diverged histories included), so a held-out record committed anywhere in the
  repository is seen, not only HEAD's ancestry. The partition file is read both ways: HEAD's ancestry
  at its canonical path for the append-only (rewrite) check, and ``content_versions`` for the
  ``ever_dev`` positive existence search. ``content_versions`` is **path-independent**: it lists every
  blob that any commit reachable from any ref or reflog adds or modifies (merges diffed against each
  parent, roots included, renames as delete + add) and keeps the ones whose bytes match the caller's
  predicate, so a partition moved with ``git mv`` (or copied anywhere) and then edited is still found.
  Cost is one ``log --raw`` plus one ``cat-file --batch`` stream: linear in the history's blob bytes.
  ``dirty_paths`` lists worktree/index state that differs from HEAD, so an uncommitted record is never
  taken as the committed one.
* ``SubprocessDisclosureCommitter`` is the single write path: it stages and commits exactly one
  ``heldout-manifests/HM-<id>.disclosure.jsonl`` (``git commit --only``), which the evaluation
  launcher uses to make an access record durable before the corpus is served (§5.10).

Every command (``SubprocessGit`` reads, ``cat-file --batch`` and the committer) runs on the **real**
object graph: ``git --no-replace-objects`` with ``GIT_NO_REPLACE_OBJECTS=1`` (``refs/replace/*`` and
``core.useReplaceRefs`` ignored) and ``GIT_GRAFT_FILE`` pointed at an empty file (``info/grafts``
ignored), with the inherited ``GIT_REPLACE_REF_BASE``/``GIT_NAMESPACE``/``GIT_SHALLOW_FILE`` dropped.
A ``git replace <dev-commit> <clean-parent>`` or a graft that splices a dev commit out of the history
therefore hides nothing: the original commit is read. ``graph_overlays`` additionally reports every
such overlay present (replace refs, a grafts file, a shallow boundary) so callers fail closed on its
mere presence (a shallow boundary cannot be disabled: objects behind it may be absent).

Residual (git-local limit, documented): every *detectable* git-content manipulation fails closed —
a record deleted, forged or altered relative to any ref, an uncommitted record, a dev
classification committed on another ref or under another path (rename/copy), and a history overlay
(replace refs, grafts, shallow) that masks the original commit. What remains is a
force rewrite of the **whole** history (``reset``/``rebase``/``filter-repo`` + reflog expiry + gc)
that removes the dev commit itself from every ref and reflog: no repository-local check can see
content that no longer exists. That is covered by the §5.7 trust boundary ("manifest·disclosure·
partition은 사람 커밋으로만 변경") plus branch protection on the shared remote (§5.8-3, roadmap like
① §8.1).
"""

from __future__ import annotations

import os
import re
import subprocess
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Protocol

from .paths import DISCLOSURE_SUFFIX, HELDOUT_MANIFEST_DIR

__all__ = ["DisclosureCommitter", "GitPort", "SubprocessDisclosureCommitter", "SubprocessGit"]

_NULL_SHA = re.compile(r"0+")
_GITLINK = "160000"  # submodule entry: names a commit, not a blob

_DISCLOSURE_PATH = re.compile(re.escape(HELDOUT_MANIFEST_DIR) + r"/HM-[0-9]{4}" + re.escape(DISCLOSURE_SUFFIX))
# Never read through a history overlay: replacements and grafts off, inherited ref relocations dropped.
_OVERLAY_ENV = ("GIT_REPLACE_REF_BASE", "GIT_NAMESPACE", "GIT_SHALLOW_FILE", "GIT_GRAFT_FILE")
_ENV = {
    **{key: value for key, value in os.environ.items() if key not in _OVERLAY_ENV},
    "GIT_OPTIONAL_LOCKS": "0",  # status must not refresh the index (read-only)
    "GIT_NO_REPLACE_OBJECTS": "1",
    "GIT_GRAFT_FILE": os.devnull,
}
_GIT = ("git", "--no-replace-objects")


class GitPort(Protocol):
    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        """True when ``ancestor`` is ``descendant`` or one of its ancestors."""

    def file_history(self, path: str, *, all_refs: bool = False) -> tuple[tuple[str, bytes], ...]:
        """Committed versions of ``path`` (repository-relative), parents first: ``(commit, bytes)``.

        ``all_refs=False`` follows HEAD's ancestry only; ``all_refs=True`` covers every ref (diverged
        branches included). A version whose file is deleted is reported with empty bytes.
        """

    def content_versions(
        self, wanted: Callable[[bytes], bool], *, paths: tuple[str, ...] = ()
    ) -> tuple[tuple[str, str, bytes], ...]:
        """Path-independent search: ``(commit, path, bytes)`` for every blob that a commit on any ref or
        reflog adds or modifies at any path, kept when ``wanted(bytes)`` or its path is in ``paths``.
        Deletions are not reported (they classify nothing)."""

    def committed_paths(self, directory: str) -> tuple[str, ...]:
        """Every repository-relative path ever committed under ``directory`` on any ref (deleted too)."""

    def dirty_paths(self, directory: str) -> tuple[str, ...]:
        """Paths under ``directory`` whose index or worktree differs from HEAD (untracked/ignored too)."""

    def graph_overlays(self) -> tuple[str, ...]:
        """History overlays present in the repository (``refs/replace/*``, ``info/grafts``, ``shallow``).

        Reads already ignore replacements and grafts; a non-empty answer still means someone masked the
        object graph (or it is incomplete), so callers fail closed on it."""


class DisclosureCommitter(Protocol):
    def commit_disclosure(self, path: str, message: str) -> str:
        """Commit only the disclosure log at ``path`` (its worktree bytes); return the new commit."""


def _git(root: Path, args: tuple[str, ...], *, check: bool) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        (*_GIT, "-C", str(root), *args), capture_output=True, check=check, timeout=60, env=_ENV
    )


class SubprocessGit:
    """``GitPort`` over a local repository (read-only commands only)."""

    def __init__(self, root: Path) -> None:
        self._root = Path(root)

    def _run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[bytes]:
        return _git(self._root, args, check=check)

    def is_ancestor(self, ancestor: str, descendant: str) -> bool:
        result = self._run("merge-base", "--is-ancestor", ancestor, descendant, check=False)
        return result.returncode == 0

    def file_history(self, path: str, *, all_refs: bool = False) -> tuple[tuple[str, bytes], ...]:
        if all_refs:
            log = self._run("log", "--all", "--full-history", "--topo-order", "--reverse", "--format=%H",
                            "--", path, check=False)
            if log.returncode != 0:
                raise RuntimeError("git log failed")  # fail closed: every ref must be searchable
        else:
            log = self._run("log", "--format=%H", "--reverse", "--", path, check=False)
            if log.returncode != 0:
                return ()
        versions: list[tuple[str, bytes]] = []
        for commit in log.stdout.decode().split():
            shown = self._run("show", f"{commit}:{path}", check=False)
            versions.append((commit, shown.stdout if shown.returncode == 0 else b""))
        return tuple(versions)

    def content_versions(
        self, wanted: Callable[[bytes], bool], *, paths: tuple[str, ...] = ()
    ) -> tuple[tuple[str, str, bytes], ...]:
        log = self._run("log", "--all", "--reflog", "--full-history", "-m", "--root", "--no-renames",
                        "--no-show-signature", "--raw", "-z", "--no-abbrev", "--format=%x01%H", check=False)
        if log.returncode != 0:
            raise RuntimeError("git log failed")  # fail closed: every committed blob must be enumerable
        changes = _raw_changes(log.stdout)
        listed = set(paths)
        always = {blob for _, path, blob in changes if path in listed}
        kept = {blob: raw for blob, raw in self._blobs(sorted({blob for _, _, blob in changes}))
                if blob in always or wanted(raw)}
        unique = dict.fromkeys((commit, path, blob) for commit, path, blob in changes if blob in kept)
        return tuple((commit, path, kept[blob]) for commit, path, blob in unique)

    def _blobs(self, shas: list[str]) -> Iterator[tuple[str, bytes]]:
        """Stream blob bytes through one ``cat-file --batch`` (read-only); fail closed on a missing blob."""
        if not shas:
            return
        process = subprocess.Popen((*_GIT, "-C", str(self._root), "cat-file", "--batch"), env=_ENV,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        assert process.stdin is not None and process.stdout is not None

        def feed() -> None:
            try:
                process.stdin.write("".join(f"{sha}\n" for sha in shas).encode())
                process.stdin.close()
            except OSError:  # reader stopped early (it then fails closed itself)
                pass

        feeder = threading.Thread(target=feed, daemon=True)
        feeder.start()
        try:
            for sha in shas:
                header = process.stdout.readline().split()
                if len(header) != 3 or header[0].decode() != sha or header[1] != b"blob":
                    raise RuntimeError("git cat-file failed")  # missing/unexpected object: fail closed
                size = int(header[2])
                raw = process.stdout.read(size)
                if len(raw) != size or process.stdout.read(1) != b"\n":
                    raise RuntimeError("git cat-file failed")
                yield sha, raw
        finally:
            process.stdout.close()
            if process.poll() is None:
                process.kill()
            process.wait(timeout=60)
            feeder.join(timeout=60)

    def committed_paths(self, directory: str) -> tuple[str, ...]:
        log = self._run("log", "--all", "--full-history", "--format=", "--name-only", "--no-renames", "-z",
                        "--", directory, check=False)
        if log.returncode != 0:
            raise RuntimeError("git log failed")  # fail closed: the full set must be enumerable
        return tuple(sorted({name.strip("\n") for name in log.stdout.decode().split("\0") if name.strip()}))

    def dirty_paths(self, directory: str) -> tuple[str, ...]:
        status = self._run("status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignored=matching",
                           "--no-renames", "--", directory, check=False)
        if status.returncode != 0:
            raise RuntimeError("git status failed")  # fail closed: cleanliness must be provable
        entries = [entry for entry in status.stdout.decode().split("\0") if entry]
        return tuple(sorted({entry[3:] for entry in entries}))

    def graph_overlays(self) -> tuple[str, ...]:
        refs = self._run("for-each-ref", "--format=%(refname)", "refs/replace/", check=False)
        common = self._run("rev-parse", "--path-format=absolute", "--git-common-dir", check=False)
        shallow = self._run("rev-parse", "--is-shallow-repository", check=False)
        if refs.returncode or common.returncode or shallow.returncode:
            raise RuntimeError("git overlay check failed")  # fail closed: overlays must be provably absent
        overlays = [name for name in refs.stdout.decode().splitlines() if name]
        if (Path(common.stdout.decode().strip()) / "info" / "grafts").exists():
            overlays.append("info/grafts")
        if shallow.stdout.decode().strip() != "false":
            overlays.append("shallow")
        return tuple(overlays)

    def head_commit(self) -> str:
        log = self._run("log", "-1", "--format=%H")
        return log.stdout.decode().strip()


def _raw_changes(stdout: bytes) -> list[tuple[str, str, str]]:
    """``(commit, path, blob)`` per added/modified blob in ``log --raw -z --format=%x01%H`` output."""
    changes: list[tuple[str, str, str]] = []
    commit: str | None = None
    tokens = stdout.split(b"\0")
    index = 0
    while index < len(tokens):
        token = tokens[index].lstrip(b"\n")
        index += 1
        if not token:
            continue
        if token.startswith(b"\x01"):
            commit = token[1:].decode()
            continue
        fields = token.decode().split(" ")
        if commit is None or not token.startswith(b":") or len(fields) != 5 or index >= len(tokens):
            raise RuntimeError("git log output unparsable")  # fail closed: never skip an entry silently
        path = tokens[index].decode("utf-8", "surrogateescape")
        index += 1
        _, new_mode, _, new_blob, _ = fields
        if new_mode == _GITLINK or _NULL_SHA.fullmatch(new_blob):
            continue  # submodule pointer or deletion: no blob content
        changes.append((commit, path, new_blob))
    return changes


class SubprocessDisclosureCommitter:
    """The only git write in this package: commit one held-out disclosure log, nothing else."""

    def __init__(self, root: Path) -> None:
        self._root = Path(root)

    def _write(self, *args: str) -> None:
        result = _git(self._root, args, check=False)
        if result.returncode != 0:
            raise RuntimeError("git write failed")

    def commit_disclosure(self, path: str, message: str) -> str:
        if not _DISCLOSURE_PATH.fullmatch(path):
            raise ValueError("only a held-out disclosure log may be committed")
        self._write("add", "--", path)
        # --only: commit this path's worktree bytes and nothing else that may be staged.
        self._write("commit", "--quiet", "--only", "--message", message, "--", path)
        return SubprocessGit(self._root).head_commit()
