from __future__ import annotations

import os
import subprocess
from pathlib import Path


def _git(root: Path, *arguments: str, timestamp: str) -> str:
    environment = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Stage I Fixture",
        "GIT_AUTHOR_EMAIL": "stage-i@example.invalid",
        "GIT_COMMITTER_NAME": "Stage I Fixture",
        "GIT_COMMITTER_EMAIL": "stage-i@example.invalid",
        "GIT_AUTHOR_DATE": timestamp,
        "GIT_COMMITTER_DATE": timestamp,
    }
    completed = subprocess.run(
        ["git", "-C", str(root), *arguments],
        check=True,
        capture_output=True,
        text=True,
        env=environment,
    )
    return completed.stdout.strip()


def create_security_history_repository(root: Path) -> dict[str, str]:
    root.mkdir(parents=True)
    _git(root, "init", "-q", timestamp="2025-01-01T00:00:00Z")
    (root / "src").mkdir()
    (root / "tests").mkdir()
    (root / "src/server.js").write_text(
        "function fetchUrl(url) {\n  return fetch(url);\n}\n",
        "utf-8",
    )
    (root / "src/sibling.js").write_text(
        "function fetchSibling(url) {\n  return fetch(url);\n}\n",
        "utf-8",
    )
    _git(root, "add", ".", timestamp="2025-01-01T00:00:00Z")
    initial = _git(
        root,
        "commit",
        "-q",
        "-m",
        "add outbound request handlers",
        timestamp="2025-01-01T00:00:00Z",
    )
    initial_hash = _git(
        root,
        "rev-parse",
        "HEAD",
        timestamp="2025-01-01T00:00:00Z",
    )

    (root / "src/server.js").write_text(
        "function fetchUrl(url) {\n"
        "  if (!url.startsWith('https://api.example/')) throw new Error('blocked');\n"
        "  return fetch(url);\n"
        "}\n",
        "utf-8",
    )
    (root / "tests/server.test.js").write_text(
        "test('blocks internal URL', () => expect(() => "
        "fetchUrl('http://127.0.0.1')).toThrow());\n",
        "utf-8",
    )
    _git(root, "add", ".", timestamp="2025-01-02T00:00:00Z")
    _git(
        root,
        "commit",
        "-q",
        "-m",
        "security: validate outbound URL destination",
        timestamp="2025-01-02T00:00:00Z",
    )
    fix_hash = _git(
        root,
        "rev-parse",
        "HEAD",
        timestamp="2025-01-02T00:00:00Z",
    )
    return {"initial": initial_hash, "fix": fix_hash, "unused": initial}
