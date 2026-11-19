"""08-T2 — the metered snapshot view, the only renderer of snapshot text to an agent (design 08 §4.3, §9 "뷰")."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from opencheck.core.ledger import EvidenceLedger
from opencheck.core.metered_view import MeteredSnapshotView, _visible
from opencheck.core.repo_map import pin_contents, pin_snapshot

AGENTS = Path(__file__).resolve().parents[2] / "src/opencheck/agents"


def _old_render(path: str, text: str) -> str:
    """The former ``prompt_common._render_file`` (step ①②), kept here as the byte-compatibility reference."""
    lines = [line.removesuffix("\r") for line in text.split("\n")]
    if lines and lines[-1] == "" and text.endswith("\n"):
        lines.pop()
    width = max(len(str(len(lines))), 1)
    body = "\n".join(f"{n:>{width}}| {_visible(line)}" for n, line in enumerate(lines, start=1))
    h = hashlib.sha256(text.encode("utf-8")).hexdigest()
    header = f"<<<BEGIN FILE path={json.dumps(path, ensure_ascii=False)} content_hash={h} lines={len(lines)}>>>"
    return f"{header}\n{body}\n<<<END FILE>>>" if body else f"{header}\n<<<END FILE>>>"


TEXTS = {"a.py": "x = 1\r\ny = 2\n", "b.py": "only\u2028line", "e.py": "", "c/d é.py": "z = '\x1b'\n"}


def _view(files=None) -> MeteredSnapshotView:
    files = files if files is not None else {p: t.encode() for p, t in TEXTS.items()}
    return MeteredSnapshotView(pin_contents(files, repo_label="t"), EvidenceLedger())


def test_batch_render_is_byte_identical_to_the_old_renderer_for_bom_less_utf8() -> None:
    view = _view()
    assert view.render_files(TEXTS) == "\n\n".join(_old_render(p, TEXTS[p]) for p in sorted(TEXTS))


def test_bom_file_header_carries_the_raw_bytes_hash() -> None:
    raw = b"\xef\xbb\xbfx = 1\n"
    view = _view({"bom.py": raw})
    header = view.render_file("bom.py").split("\n", 1)[0]
    assert f"content_hash={hashlib.sha256(raw).hexdigest()}" in header and "1| x = 1" in view.render_file("bom.py")


def test_window_has_absolute_numbers_the_file_hash_and_charges_its_lines() -> None:
    raw = "".join(f"l{n}\n" for n in range(1, 101)).encode()
    view = _view({"w.py": raw})
    win = view.render_window("w.py", 41, 43)
    assert win.text.split("\n", 1)[0] == (
        f'<<<BEGIN FILE path="w.py" lines=41-43 content_hash={hashlib.sha256(raw).hexdigest()}>>>')
    assert "41| l41" in win.text and "40| l40" not in win.text
    assert win.keys == ("path:w.py", "line:41:w.py", "line:42:w.py", "line:43:w.py")
    assert view.exposed("line:42:w.py") and not view.exposed("line:44:w.py")
    assert view.render_window("w.py", 99, 500).end == 100  # clamped to the file


def test_unserved_unknown_and_unsafe_paths_are_never_rendered() -> None:
    view = _view({"ok.py": b"x\n", "bin.dat": b"\x00", "a<<<b.py": b"y\n"})
    for path in ("bin.dat", "missing.py", "../ok.py", "/etc/passwd"):
        with pytest.raises(ValueError):
            view.render_window(path, 1, 1)
        with pytest.raises(ValueError):
            view.render_files([path])
    with pytest.raises(ValueError, match="invalid read-scope path"):
        view.render_file("a<<<b.py")
    # 08 §4.3: an inventory-served name no header can carry is not in the view's served set, so the host reads agree.
    assert view.served_paths == {"ok.py"} and not view.is_served("a<<<b.py") and "a<<<b.py" not in view.line_counts()


def test_leading_space_path_is_served_and_renders() -> None:
    view = _view({" extra.py": b"x = 1\n", "a<<<b.py": b"y\n", "c\u2028d.py": b"z\n"})
    assert view.served_paths == {" extra.py"}
    win = view.render_window(" extra.py", 1, 1)
    assert win.text.split("\n", 1)[0].startswith('<<<BEGIN FILE path=" extra.py" lines=1-1')
    assert win.keys == ("path: extra.py", "line:1: extra.py")


def test_charge_paths_charges_served_paths_only_once() -> None:
    ledger = EvidenceLedger()
    view = MeteredSnapshotView(pin_contents({"a.py": b"x\n", "bin.dat": b"\x00"}, repo_label="t"), ledger)
    assert view.charge_paths(["a.py", "bin.dat", "missing.py", "a.py"]) == ("path:a.py",)
    spent = ledger.evidence_unique_spent
    assert view.charge_paths(["a.py"]) == ("path:a.py",) and ledger.evidence_unique_spent == spent
    assert ledger.keys() == {"path:a.py"}


def test_a_disk_change_after_the_pin_is_invisible(tmp_path: Path) -> None:
    (tmp_path / "f.py").write_text("before\n")
    view = MeteredSnapshotView(pin_snapshot(tmp_path, repo_label="t"), EvidenceLedger())
    (tmp_path / "f.py").write_text("after\n")
    assert "1| before" in view.render_file("f.py")


def test_defs_find_python_definitions_by_qualname_or_last_segment() -> None:
    src = b"@dec\ndef f():\n    pass\n\nclass C:\n    def f(self):\n        return 1\n"
    view = _view({"m.py": src, "n.txt": b"def f():\n"})
    assert view.defs("m.py", "f") == (("f", 1, 3), ("C.f", 6, 7))
    assert view.defs("m.py", "C.f") == (("C.f", 6, 7),) and view.defs("m.py", "g") == ()
    assert view.defs("n.txt", "f") == ()  # not Python: no definitions


def test_no_agent_renders_snapshot_text_itself() -> None:
    # 08-T2 acceptance: outside the view, no agent module renders files (no ``_render_file(`` call, no BEGIN marker).
    for path in sorted(AGENTS.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"_render_file\(", text), path.name
        assert "<<<BEGIN FILE" not in text, path.name
