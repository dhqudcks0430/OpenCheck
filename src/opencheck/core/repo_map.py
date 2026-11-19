"""L0 snapshot pin and inventory (design 01 §4.1-§4.2, §4.5): the complete, deterministic record of one snapshot.

``pin_snapshot`` reads the snapshot ONCE (:func:`opencheck.graph.cpg.discovery.collect_complete`, the only I/O; never
follows a symlink) and classifies every file so nothing disappears silently: each name is an inventory entry or a
recorded skip, and a file is unserved only for a concrete reason (BINARY / OVERSIZE / UNDECODABLE). Downstream modules
use the pinned bytes (``PinnedSnapshot.contents``) and never re-read the disk. ``decode_served`` is the ONE rule that
turns served bytes into text and absolute line numbers; a file's ``content_hash`` is always the hash of its raw bytes.
"""
from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Literal

from pydantic import Field, model_validator

from opencheck.contracts.models import FrozenStrictModel
from opencheck.graph.cpg.discovery import (
    SkipReason,
    collect_complete,
    file_language,
    is_vendor_path,
)

DEFAULT_MAX_SERVED_BYTES = 120_000

# ``served`` (serving eligibility) and ``provenance`` (origin) are SEPARATE axes. A file is NOT served only for a
# concrete reason; vendor/generated origin is a provenance tag, NOT a serving exclusion.
ExcludedReason = Literal["BINARY", "OVERSIZE", "UNDECODABLE"]
Provenance = Literal["first_party", "vendor", "generated"]
Encoding = Literal["utf-8", "utf-8-sig", "utf-16", "utf-32"]


class InventoryEntryV1(FrozenStrictModel):
    """One file of the snapshot. ``served`` ⇔ ``excluded_reason is None``. ``provenance`` is the independent origin tag."""

    path: str = Field(min_length=1)
    lang: str | None
    bytes: int = Field(ge=0)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    served: bool
    excluded_reason: ExcludedReason | None
    provenance: Provenance

    @model_validator(mode="after")
    def _served_iff_no_reason(self) -> InventoryEntryV1:
        if self.served != (self.excluded_reason is None):
            raise ValueError("served must equal (excluded_reason is None)")
        return self


class InventorySkipV1(FrozenStrictModel):
    """A name the snapshot holds that is not a regular file: recorded, never read."""

    path: str = Field(min_length=1)
    reason: SkipReason


class SnapshotV1(FrozenStrictModel):
    repo: str = Field(min_length=1)
    revision: str | None
    source: Literal["git", "filesystem"] = "filesystem"
    worktree_dirty: bool | None = None
    tree_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class RepoInventoryV1(FrozenStrictModel):
    """The complete inventory of a snapshot: every regular file as an entry (path order), every other name as a skip.
    ``pin_contents`` is the one constructor that fills it; counts match the entries by construction."""

    snapshot: SnapshotV1
    entries: tuple[InventoryEntryV1, ...]
    skipped: tuple[InventorySkipV1, ...] = ()
    served_count: int = Field(ge=0)
    excluded_count: int = Field(ge=0)
    bytes_total: int = Field(ge=0)


# --------------------------------------------------------------------------------------- decode rule (§4.5)

_UTF32_BOMS = (b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")
_UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")
_UTF8_BOM = b"\xef\xbb\xbf"
_TEXT_BOMS = (_UTF8_BOM, *_UTF32_BOMS, *_UTF16_BOMS)


class DecodedTextV1(FrozenStrictModel):
    text: str
    encoding: Encoding
    lines: tuple[str, ...]


def decode_served(raw: bytes) -> DecodedTextV1:
    """The one bytes→text→lines rule (design 01 §4.5). UTF-32 BOM → ``utf-32``, UTF-16 BOM → ``utf-16``, UTF-8 BOM →
    ``utf-8-sig`` (BOM removed), otherwise strict ``utf-8``. Lines split on ``\\n`` only, one trailing ``\\r`` removed,
    a final empty piece after a trailing ``\\n`` is not a line; numbers are absolute and start at 1. Raises
    ``UnicodeDecodeError`` on bytes no rule decodes (such a file is ``UNDECODABLE`` and never served)."""
    encoding: Encoding
    if raw.startswith(_UTF32_BOMS):
        encoding = "utf-32"
    elif raw.startswith(_UTF16_BOMS):
        encoding = "utf-16"
    elif raw.startswith(_UTF8_BOM):
        encoding = "utf-8-sig"
    else:
        encoding = "utf-8"
    text = raw.decode(encoding)
    lines = [line.removesuffix("\r") for line in text.split("\n")]
    if lines and lines[-1] == "" and text.endswith("\n"):
        lines.pop()
    return DecodedTextV1(text=text, encoding=encoding, lines=tuple(lines))


def _is_binary(content: bytes) -> bool:
    """A NUL byte in the first 8 KiB marks a binary file; a UTF-16/32 (or UTF-8) BOM is text, not binary."""
    if content.startswith(_TEXT_BOMS):
        return False
    return b"\x00" in content[:8192]


def _classify(
    path: str, content: bytes, max_served_bytes: int
) -> tuple[str | None, ExcludedReason | None, Provenance]:
    # ``lang`` is the SOURCE language, from the file extension only; a pure manifest is lang=None.
    lang = file_language(path)
    provenance: Provenance = "vendor" if is_vendor_path(path) else "first_party"
    if _is_binary(content):
        return lang, "BINARY", provenance
    if len(content) > max_served_bytes:
        return lang, "OVERSIZE", provenance
    try:
        decode_served(content)
    except UnicodeDecodeError:
        return lang, "UNDECODABLE", provenance
    return lang, None, provenance


# ------------------------------------------------------------------------------------------------ the pin


@dataclass(frozen=True)
class PinnedSnapshot:
    """The pinned snapshot (design 01 §4.1): its inventory and the served files' bytes (read-only, read once)."""

    inventory: RepoInventoryV1
    contents: Mapping[str, bytes]


def pin_contents(
    files: Mapping[str, bytes],
    *,
    repo_label: str,
    source: Literal["git", "filesystem"] = "filesystem",
    revision: str | None = None,
    worktree_dirty: bool | None = None,
    skipped: Sequence[tuple[str, SkipReason]] = (),
    max_served_bytes: int = DEFAULT_MAX_SERVED_BYTES,
) -> PinnedSnapshot:
    """Classify already-read snapshot bytes into a ``PinnedSnapshot`` (design 01 §5 steps 3-4). Deterministic."""
    entries: list[InventoryEntryV1] = []
    digest = hashlib.sha256()
    served: dict[str, bytes] = {}
    for path in sorted(files):
        content = files[path]
        content_hash = hashlib.sha256(content).hexdigest()
        lang, reason, provenance = _classify(path, content, max_served_bytes)
        entries.append(InventoryEntryV1(
            path=path, lang=lang, bytes=len(content), content_hash=content_hash,
            served=reason is None, excluded_reason=reason, provenance=provenance))
        digest.update(f"{path}:{len(content)}:{content_hash}\n".encode())
        if reason is None:
            served[path] = content
    n_served = len(served)
    inventory = RepoInventoryV1(
        snapshot=SnapshotV1(repo=repo_label, revision=revision, source=source, worktree_dirty=worktree_dirty,
                            tree_digest=digest.hexdigest()),
        entries=tuple(entries), skipped=tuple(InventorySkipV1(path=p, reason=r) for p, r in skipped),
        served_count=n_served, excluded_count=len(entries) - n_served,
        bytes_total=sum(e.bytes for e in entries))
    return PinnedSnapshot(inventory=inventory, contents=MappingProxyType(served))


def _blob_id(content: bytes, object_id: str) -> str:
    """The git blob id of ``content`` in the hash of ``object_id`` (40 hex → SHA-1, 64 hex → SHA-256)."""
    algorithm = hashlib.sha256 if len(object_id) == 64 else hashlib.sha1
    return algorithm(b"blob %d\0" % len(content) + content).hexdigest()


def pin_snapshot(
    repo_root: Path, *, repo_label: str, max_served_bytes: int = DEFAULT_MAX_SERVED_BYTES
) -> PinnedSnapshot:
    """Pin the snapshot under ``repo_root`` (design 01 T1): one read, every name an entry or a skip, the git revision
    and dirty state recorded (never a failure). ``.git`` present + ``git ls-files`` failing → ``SnapshotUnpinnable``."""
    collected = collect_complete(repo_root)
    dirty = collected.index_dirty
    if dirty is False:  # object-only: no filter runs, so autocrlf/filtered bytes read as dirty (01 §5 step 4)
        dirty = any(_blob_id(collected.files[p], oid) != oid for p, oid in collected.index_object_ids.items())
    return pin_contents(collected.files, repo_label=repo_label, source=collected.source, revision=collected.revision,
                        worktree_dirty=dirty, skipped=collected.skipped, max_served_bytes=max_served_bytes)


def build_repo_inventory(
    repo_root: Path,
    *,
    repo_label: str,
    revision: str | None = None,
    max_served_bytes: int = DEFAULT_MAX_SERVED_BYTES,
) -> RepoInventoryV1:
    """The inventory of :func:`pin_snapshot`. A caller-given ``revision`` replaces the detected one (graph callers)."""
    inventory = pin_snapshot(repo_root, repo_label=repo_label, max_served_bytes=max_served_bytes).inventory
    if revision is None:
        return inventory
    return inventory.model_copy(update={"snapshot": inventory.snapshot.model_copy(update={"revision": revision})})
