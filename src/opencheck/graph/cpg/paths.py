"""Repository-relative path rules (spec §4.2 FileNodeV1.path, §8 invariant 4). Pure; no I/O."""
from __future__ import annotations

from pathlib import PurePosixPath

MAX_PATH_BYTES = 4096


class PathEscapeError(ValueError):
    """Absolute, parent-escaping, non-canonical or otherwise unsafe path (``PATH_ESCAPE``)."""

    code = "PATH_ESCAPE"


def is_repo_relative(path: object) -> bool:
    if type(path) is not str or not path or len(path.encode("utf-8", "surrogatepass")) > MAX_PATH_BYTES:
        return False
    if path.startswith("/") or "\\" in path or "\0" in path or any(ord(ch) < 0x20 for ch in path):
        return False
    try:
        path.encode("utf-8")
    except UnicodeEncodeError:
        return False
    parts = path.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        return False
    return PurePosixPath(path).as_posix() == path


def require_repo_relative(path: object) -> str:
    if not is_repo_relative(path):
        raise PathEscapeError("path is not a canonical repository-relative POSIX path")
    return path  # type: ignore[return-value]


def is_module_root(root: object) -> bool:
    return root == "." or is_repo_relative(root)


def join_root(module_root: str, relative: str) -> str:
    """Join a module root and a module-relative path into a repository-relative path."""
    require_repo_relative(relative)
    joined = relative if module_root == "." else f"{module_root}/{relative}"
    return require_repo_relative(joined)


def under_root(path: str, module_root: str) -> bool:
    return module_root == "." or path.startswith(module_root + "/")
