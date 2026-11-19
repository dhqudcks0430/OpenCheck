"""Source inventory and deterministic monorepo module partition (spec §7).

``collect_inventory`` is the only I/O here: it reads bytes (never imports or executes target code),
never follows symbolic links and rejects any link or non-regular entry as ``PATH_ESCAPE`` (§8.4).
``plan_modules`` is a pure function of the inventory paths.

Partition rules (deterministic):
1. Directories holding a manifest (:data:`MANIFESTS`) are module roots; ``"."`` is an implicit root for
   source files under no manifest root (or the only root when there are no manifests).
2. A source file belongs to the deepest root that contains it.
3. A root's language is chosen among its manifest languages (or, without a manifest, among the
   languages of its files) by file count; a tie, or a chosen language with zero files, is
   ``discovery=FAILED`` (never a guessed frontend, never an empty success).
4. Files of another language under a root are not that module's sources; they are counted as a
   ``FOREIGN_LANGUAGE_FILES`` gap so nothing disappears silently.
"""
from __future__ import annotations

import os
import stat
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from opencheck.graph.cpg.paths import (
    PathEscapeError,
    require_repo_relative,
    under_root,
)

LANGUAGE_EXTENSIONS: dict[str, tuple[str, ...]] = {
    "python": (".py",),
    "javascript": (".js", ".mjs", ".cjs", ".jsx"),
    "java": (".java",),
    "go": (".go",),
    "c": (".c", ".h"),
    "cpp": (".cc", ".cpp", ".cxx", ".hh", ".hpp"),
    "csharp": (".cs",),
    "kotlin": (".kt", ".kts"),
    "php": (".php",),
    "ruby": (".rb",),
    "rust": (".rs",),
    "scala": (".scala",),
    "swift": (".swift",),
    "typescript": (".ts", ".tsx"),
}
_EXTENSION_LANGUAGE = {ext: lang for lang, exts in LANGUAGE_EXTENSIONS.items() for ext in exts}

MANIFESTS: dict[str, str] = {
    "package.json": "javascript",
    "pyproject.toml": "python",
    "setup.py": "python",
    "setup.cfg": "python",
    "pom.xml": "java",
    "build.gradle": "java",
    "go.mod": "go",
    "Cargo.toml": "rust",
    "composer.json": "php",
    "Gemfile": "ruby",
    "tsconfig.json": "typescript",
}

# Version-control databases — never repo source text (deterministic constant).
VCS_DIRS: frozenset[str] = frozenset({".git", ".hg", ".svn"})
# Regenerable tool/interpreter caches and installed environments — generated artifacts, not committed repo source
# (universally gitignored). Excluded even from the complete inventory as non-source; point the pipeline at a clean
# snapshot, not a working tree with an installed env.
GENERATED_DIRS: frozenset[str] = frozenset({
    "__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".venv", "venv", ".tox",
})
# Vendored dependency code (detailed-spec §3.4 / amendment cl. 11a): NOT silently excluded — the complete L0
# inventory enumerates it and tags ``provenance="vendor"`` (served per readability, like any other file). The
# default (graph) walk still skips it so Joern never ingests node_modules.
VENDOR_DIRS: frozenset[str] = frozenset({"node_modules", "bower_components"})
# Default walk (graph substrate + back-compat): first-party source/manifest only, vendor and envs skipped.
EXCLUDED_DIRS: frozenset[str] = VCS_DIRS | GENERATED_DIRS | VENDOR_DIRS


def is_vendor_path(path: str) -> bool:
    """True if any path segment is a vendored-dependency directory (cl. 11a: a provenance tag, not an exclusion)."""
    return any(segment in VENDOR_DIRS for segment in path.split("/"))


def file_language(path: str) -> str | None:
    name = path.rsplit("/", 1)[-1]
    dot = name.rfind(".")
    return _EXTENSION_LANGUAGE.get(name[dot:].lower()) if dot > 0 else None


def is_inventory_path(path: str) -> bool:
    return file_language(path) is not None or path.rsplit("/", 1)[-1] in MANIFESTS


SkipReason = Literal["SYMLINK", "GITLINK", "SPECIAL_FILE", "MISSING_TRACKED"]


class SnapshotUnpinnable(RuntimeError):
    """``.git`` is present but ``git ls-files`` failed: the snapshot cannot be pinned (design 01 §7, fail-closed)."""

    code = "SNAPSHOT_UNPINNABLE"


@dataclass(frozen=True)
class CompleteCollection:
    """The complete snapshot read (design 01 §5 steps 1-2, 4): the regular files' bytes, and every other name the
    snapshot holds with the reason it was not read. Nothing is dropped silently. ``revision`` is the git HEAD; ``index_dirty``
    is the object-only part of the dirty state (index vs HEAD, conflict stages, any skipped regular-mode entry) and
    ``index_object_ids`` the index object id of every read file, so the caller compares the pinned bytes' blob ids
    (both ``None`` / empty for a filesystem walk; ``revision``/``index_dirty`` ``None`` without HEAD)."""

    files: dict[str, bytes]
    skipped: tuple[tuple[str, SkipReason], ...]  # (path, reason), path order
    source: Literal["git", "filesystem"]
    revision: str | None = None
    index_dirty: bool | None = None
    index_object_ids: Mapping[str, str] = field(default_factory=dict)


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes] | None:
    # ``core.fsmonitor=false``: a target's ``.git/config`` must never select a hook command that runs during pinning
    # (design 01 §5 step 4). Only object/index-reading subcommands are used, so no clean/smudge filter runs either.
    try:
        return subprocess.run(["git", "-C", str(root), "-c", "core.fsmonitor=false", *args],
                              capture_output=True, check=False, timeout=60)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


_GITLINK_MODE = "160000"
_SYMLINK_MODE = "120000"


@dataclass(frozen=True)
class _IndexEntry:
    mode: str
    object_id: str
    stage: str


def _git_index_entries(root: Path) -> dict[str, list[_IndexEntry]] | None:
    """The index entries git tracks under ``root`` (the committed snapshot), keyed by path relative to ``root``, or
    ``None`` if ``root`` is not inside a git work tree. This is the authoritative snapshot: gitignored installed
    envs/caches are naturally absent (not a silent omission — they are not committed), while a committed ``src/venv/…``
    or vendored file IS present. When ``root`` itself holds ``.git`` a failure is ``SnapshotUnpinnable`` (never a
    silent switch to a filesystem walk)."""
    # ``-- .`` limits to the subtree rooted at ``root`` and yields paths RELATIVE to ``root`` (so ``root / relative``
    # resolves), whether ``root`` is the repo root or a tracked sub-directory fixture.
    proc = _git(root, "ls-files", "-s", "-z", "--cached", "--", ".")
    if proc is None or proc.returncode != 0:
        if os.path.lexists(root / ".git"):
            raise SnapshotUnpinnable("SNAPSHOT_UNPINNABLE: .git is present but git ls-files failed")
        return None
    entries: dict[str, list[_IndexEntry]] = {}
    for record in proc.stdout.decode("utf-8", "surrogateescape").split("\0"):
        if not record:
            continue
        meta, _, path = record.partition("\t")
        mode, object_id, stage = meta.split(" ")
        entries.setdefault(path, []).append(_IndexEntry(mode, object_id, stage))
    return entries


def _git_head(root: Path) -> tuple[str, dict[str, tuple[str, str]]] | None:
    """``(HEAD commit, {path: (mode, object id)})`` for the tree under ``root``, or ``None`` when there is no HEAD."""
    head = _git(root, "rev-parse", "HEAD")
    if head is None or head.returncode != 0:
        return None
    tree = _git(root, "ls-tree", "-r", "-z", "HEAD", "--", ".")
    if tree is None or tree.returncode != 0:
        return None
    entries: dict[str, tuple[str, str]] = {}
    for record in tree.stdout.decode("utf-8", "surrogateescape").split("\0"):
        if not record:
            continue
        meta, _, path = record.partition("\t")
        mode, _kind, object_id = meta.split(" ")
        entries[path] = (mode, object_id)
    return head.stdout.decode("ascii", "replace").strip(), entries


def _classify_tracked(root: Path, relative: str, mode: str) -> tuple[SkipReason | None, Path]:
    """Classify one tracked path by its index mode before touching the worktree entry: a gitlink or a symlink is never
    read; a regular entry keeps the component-wise ``lstat`` walk."""
    if mode == _GITLINK_MODE:
        return "GITLINK", root / relative
    if mode == _SYMLINK_MODE:
        return "SYMLINK", root / relative
    # Reject a symlink in ANY path component, not just the leaf: a parent directory replaced by a symlink pointing
    # outside the repo would otherwise let read_bytes() import external bytes.
    cur = root
    for part in relative.split("/"):
        cur = cur / part
        try:
            st_mode = os.lstat(cur).st_mode
        except (FileNotFoundError, NotADirectoryError):
            return "MISSING_TRACKED", cur
        if stat.S_ISLNK(st_mode):
            return "SYMLINK", cur
    if not stat.S_ISREG(st_mode):
        return "SPECIAL_FILE", cur
    return None, cur


def collect_complete(repo_root: Path) -> CompleteCollection:
    """Read the complete snapshot once (design 01 §5 steps 1-2, 4). In a git work tree the file set is the index
    (``git ls-files -s``); otherwise a filesystem walk skipping only the VCS databases. A gitlink (submodule) or symlink
    index entry is recorded in ``skipped`` and never read; a regular entry is read only when every path component is a
    real directory and the leaf a regular file (else ``SYMLINK`` / ``MISSING_TRACKED`` / ``SPECIAL_FILE``)."""
    root = Path(repo_root)
    root_stat = os.lstat(root)
    if not stat.S_ISDIR(root_stat.st_mode):
        raise PathEscapeError("repository root must be a real directory")
    index = _git_index_entries(root)
    files: dict[str, bytes] = {}
    skipped: list[tuple[str, SkipReason]] = []
    if index is not None:
        dirty = False
        for relative in sorted(index):
            require_repo_relative(relative)
            entry = index[relative][0]
            if any(e.stage != "0" for e in index[relative]):
                dirty = True
            reason, cur = _classify_tracked(root, relative, entry.mode)
            if reason is not None:
                skipped.append((relative, reason))
                if entry.mode not in (_GITLINK_MODE, _SYMLINK_MODE):  # a regular entry the worktree no longer holds
                    dirty = True
                continue
            files[relative] = cur.read_bytes()
        object_ids = {path: index[path][0].object_id for path in sorted(files)}
        head = _git_head(root)
        if head is None:
            return CompleteCollection(dict(sorted(files.items())), tuple(skipped), "git", index_object_ids=object_ids)
        revision, head_entries = head
        if set(index) != set(head_entries) or any(
                (index[path][0].mode, index[path][0].object_id) != head_entries[path] for path in index):
            dirty = True
        return CompleteCollection(dict(sorted(files.items())), tuple(skipped), "git", revision, dirty, object_ids)
    stack = [""]
    while stack:
        relative_dir = stack.pop()
        directory = root / relative_dir if relative_dir else root
        with os.scandir(directory) as entries:
            names = sorted(entry.name for entry in entries)
        for name in names:
            relative = f"{relative_dir}/{name}" if relative_dir else name
            mode = os.lstat(root / relative).st_mode
            if name in VCS_DIRS:
                continue
            require_repo_relative(relative)
            if stat.S_ISLNK(mode):
                skipped.append((relative, "SYMLINK"))
            elif stat.S_ISDIR(mode):
                stack.append(relative)
            elif not stat.S_ISREG(mode):
                skipped.append((relative, "SPECIAL_FILE"))
            else:
                files[relative] = (root / relative).read_bytes()
    return CompleteCollection(dict(sorted(files.items())), tuple(skipped), "filesystem")


def collect_inventory(repo_root: Path, *, complete: bool = False) -> dict[str, bytes]:
    """Read bytes under ``repo_root``.

    Default (``complete=False``): only first-party source and manifest files, skipping VCS, generated and vendor
    directories — the graph substrate's view, unchanged; a symlink or special file is ``PATH_ESCAPE``.
    ``complete=True``: the regular files of :func:`collect_complete` (every file of the snapshot; the names it did not
    read are in ``collect_complete(...).skipped``).
    """
    if complete:
        return collect_complete(repo_root).files
    root = Path(repo_root)
    root_stat = os.lstat(root)
    if not stat.S_ISDIR(root_stat.st_mode):
        raise PathEscapeError("repository root must be a real directory")
    inventory: dict[str, bytes] = {}
    stack = [""]
    while stack:
        relative_dir = stack.pop()
        directory = root / relative_dir if relative_dir else root
        with os.scandir(directory) as entries:
            names = sorted(entry.name for entry in entries)
        for name in names:
            relative = f"{relative_dir}/{name}" if relative_dir else name
            mode = os.lstat(root / relative).st_mode
            if stat.S_ISLNK(mode):
                if name in EXCLUDED_DIRS:
                    continue
                raise PathEscapeError("symbolic links are rejected in the source inventory")
            if stat.S_ISDIR(mode):
                if name not in EXCLUDED_DIRS:
                    require_repo_relative(relative)
                    stack.append(relative)
                continue
            if not is_inventory_path(relative):
                continue
            if not stat.S_ISREG(mode):
                raise PathEscapeError("non-regular inventory entry rejected")
            require_repo_relative(relative)
            inventory[relative] = (root / relative).read_bytes()
    return dict(sorted(inventory.items()))


@dataclass(frozen=True)
class ModulePlan:
    module_root: str
    discovered: bool
    detected_language: str | None
    files: tuple[str, ...]          # the module's source files (all assigned sources when discovery failed)
    foreign_files: int              # other-language sources under this root (FOREIGN_LANGUAGE_FILES gap)


def _parent(path: str) -> str:
    return path.rsplit("/", 1)[0] if "/" in path else "."


def plan_modules(paths: list[str] | tuple[str, ...]) -> tuple[ModulePlan, ...]:
    for path in paths:
        require_repo_relative(path)
    manifest_langs: dict[str, set[str]] = {}
    for path in paths:
        name = path.rsplit("/", 1)[-1]
        if name in MANIFESTS:
            manifest_langs.setdefault(_parent(path), set()).add(MANIFESTS[name])
    sources = sorted(path for path in paths if file_language(path) is not None)
    roots = sorted(manifest_langs, key=lambda root: (root.count("/") + (root != "."), root), reverse=True)
    assigned: dict[str, list[str]] = {root: [] for root in manifest_langs}
    for path in sources:
        owner = next((root for root in roots if under_root(path, root)), ".")
        assigned.setdefault(owner, []).append(path)
    if not assigned:
        assigned["."] = []
    plans: list[ModulePlan] = []
    for root in sorted(assigned):
        files = assigned[root]
        counts: dict[str, int] = {}
        for path in files:
            lang = file_language(path)
            counts[lang] = counts.get(lang, 0) + 1  # type: ignore[index]
        candidates = sorted(manifest_langs.get(root) or counts)
        best = max((counts.get(lang, 0) for lang in candidates), default=0)
        winners = [lang for lang in candidates if counts.get(lang, 0) == best]
        if best == 0 or len(winners) != 1:
            plans.append(ModulePlan(root, False, None, tuple(files), 0))
            continue
        language = winners[0]
        own = tuple(path for path in files if file_language(path) == language)
        plans.append(ModulePlan(root, True, language, own, len(files) - len(own)))
    return tuple(plans)
