"""The generated structure documentation stays current, self-contained and linked to real spec sections."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/build_structure_docs.py"
STRUCTURE = ROOT / "docs/structure"
_SPEC = importlib.util.spec_from_file_location("build_structure_docs_under_test", SCRIPT)
builder = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = builder
_SPEC.loader.exec_module(builder)

MODULES = json.loads((STRUCTURE / "src/modules.json").read_text(encoding="utf-8"))
PAGES = [STRUCTURE / "index.html", *(STRUCTURE / "modules" / f"{module['id']}.html" for module in MODULES)]
RESOURCE_TAGS = {"script", "link", "img", "iframe", "source", "embed", "object", "image", "use"}
EXTERNAL = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//)", re.IGNORECASE)


class Page(HTMLParser):
    def __init__(self, path: Path) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict[str, str | None]]] = []
        self.styles: list[str] = []
        self._in_style = False
        self.feed(path.read_text(encoding="utf-8"))

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        self._in_style = tag == "style"

    def handle_startendtag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_endtag(self, tag):
        self._in_style = False if tag == "style" else self._in_style

    def handle_data(self, data):
        if self._in_style:
            self.styles.append(data)


def _run(root: Path, *arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        (sys.executable, str(SCRIPT), "--root", str(root), *arguments),
        capture_output=True, text=True, timeout=60, check=False)


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """A private copy of the structure sources; everything else is shared read-only through symlinks."""
    docs = tmp_path / "docs"
    docs.mkdir()
    shutil.copytree(STRUCTURE, docs / "structure")
    for entry in (ROOT / "docs").iterdir():
        if entry.name != "structure":
            (docs / entry.name).symlink_to(entry)
    for entry in ROOT.iterdir():  # fragments may link any repository file (src, evaluation, PITFALLS.md, ...)
        if entry.name not in ("docs", ".git"):
            (tmp_path / entry.name).symlink_to(entry)
    return tmp_path


def test_repository_output_is_current() -> None:
    completed = subprocess.run(
        (sys.executable, str(SCRIPT), "--check"), capture_output=True, text=True, timeout=60, check=False)
    assert completed.returncode == 0, completed.stderr


def test_modules_each_have_fragment_and_generated_page() -> None:
    assert [module["id"][:2] for module in MODULES] == [f"{number:02d}" for number in range(1, len(MODULES) + 1)]
    for module in MODULES:
        fragment = (STRUCTURE / "src" / f"{module['id']}.html").read_text(encoding="utf-8")
        assert not re.search(r"<(?:html|head|body)\b", fragment, re.IGNORECASE)
        assert (STRUCTURE / "modules" / f"{module['id']}.html").is_file()
    index = (STRUCTURE / "index.html").read_text(encoding="utf-8")
    assert all(f'id="m{module["id"]}"' in index for module in MODULES)


@pytest.mark.parametrize("path", PAGES, ids=lambda path: path.name)
def test_page_is_self_contained(path: Path) -> None:
    page = Page(path)
    for tag, attributes in page.tags:
        assert tag != "script", f"{path.name}: script element"
        assert tag != "link", f"{path.name}: link element"
        if tag in RESOURCE_TAGS:
            for name in ("src", "href", "xlink:href", "data"):
                assert not EXTERNAL.match(attributes.get(name) or ""), f"{path.name}: {tag} {attributes}"
    css = "\n".join(page.styles)
    assert css
    assert "@import" not in css
    assert "@font-face" not in css
    assert all(reference.startswith("#") for reference in re.findall(r"url\(\s*[\"']?([^\"')]+)", css))


@pytest.mark.parametrize("path", PAGES, ids=lambda path: path.name)
def test_local_links_resolve(path: Path) -> None:
    page = Page(path)
    ids = {attributes["id"] for _, attributes in page.tags if attributes.get("id")}
    for tag, attributes in page.tags:
        href = attributes.get("href")
        if tag != "a" or href is None:
            continue
        assert not re.match(r"(?:spec|repo|module):", href), f"{path.name}: unresolved {href}"
        if EXTERNAL.match(href):
            continue
        location, _, fragment = href.partition("#")
        if not location:
            assert fragment in ids, f"{path.name}: {href}"
            continue
        target = (path.parent / unquote(location)).resolve()
        assert target.is_file(), f"{path.name}: {href}"
        if fragment and target.suffix == ".md":
            assert unquote(fragment) in builder.heading_slugs(target.read_text(encoding="utf-8")), href


def test_every_spec_anchor_appears_on_its_module_page() -> None:
    for module in MODULES:
        path = STRUCTURE / "modules" / f"{module['id']}.html"
        targets = set()
        for tag, attributes in Page(path).tags:
            href = attributes.get("href")
            if tag == "a" and href and not href.startswith("#") and not EXTERNAL.match(href):
                location, _, fragment = unquote(href).partition("#")
                targets.add(((path.parent / location).resolve(), fragment or None))
        for anchor in module["spec_anchors"]:
            assert ((ROOT / anchor["path"]).resolve(), anchor["anchor"]) in targets, anchor["id"]


@pytest.mark.parametrize("path", PAGES, ids=lambda path: path.name)
def test_element_ids_are_unique_and_lines_are_clean(path: Path) -> None:
    ids = [attributes["id"] for _, attributes in Page(path).tags if attributes.get("id")]
    assert len(ids) == len(set(ids))
    assert not re.search(r"[ \t]+$", path.read_text(encoding="utf-8"), re.MULTILINE)


def test_heading_slugs_follow_github_rules() -> None:
    markdown = "## Amendment — 2026-11-04: `a` b\n```\n## Not A Heading\n```\n### Same\n### Same\n"
    assert builder.heading_slugs(markdown) == {"amendment--2026-11-04-a-b", "same", "same-1"}


def test_build_is_deterministic(tree: Path) -> None:
    assert _run(tree).returncode == 0
    first = {path: path.read_bytes() for path in (tree / "docs/structure").rglob("*.html")}
    assert _run(tree).returncode == 0
    assert first == {path: path.read_bytes() for path in (tree / "docs/structure").rglob("*.html")}


@pytest.mark.parametrize("name", ["src/theme.css", "src/01-intake-inventory.html", "modules/02-threat-models.html"])
def test_check_detects_drift(tree: Path, name: str) -> None:
    path = tree / "docs/structure" / name
    path.write_text(path.read_text(encoding="utf-8") + "\n<!-- drift -->\n", encoding="utf-8")
    assert _run(tree, "--check").returncode == 1


def test_check_detects_a_stale_page(tree: Path) -> None:
    (tree / "docs/structure/modules/99-removed.html").write_text("stale\n", encoding="utf-8")
    assert _run(tree, "--check").returncode == 1
    assert _run(tree).returncode == 0
    assert not (tree / "docs/structure/modules/99-removed.html").exists()


@pytest.mark.parametrize("injected", [
    '<a href="spec:no-such-anchor">x</a>',
    '<a href="repo:docs/no-such-file.md">x</a>',
    '<a href="module:99-none">x</a>',
    '<script src="https://example.invalid/x.js"></script>',
    '<div id="unprefixed"></div>',
])
def test_build_rejects_broken_fragments(tree: Path, injected: str) -> None:
    path = tree / "docs/structure/src/01-intake-inventory.html"
    path.write_text(injected + "\n" + path.read_text(encoding="utf-8"), encoding="utf-8")
    completed = _run(tree)
    assert completed.returncode == 2
    assert "build_structure_docs:" in completed.stderr


def test_every_module_page_links_its_design_document() -> None:
    for module in MODULES:
        assert module["design_doc"] == f"docs/design/{module['id']}.md"
        assert (ROOT / module["design_doc"]).is_file()
        path = STRUCTURE / "modules" / f"{module['id']}.html"
        targets = {(path.parent / unquote(attributes["href"]).partition("#")[0]).resolve()
                   for tag, attributes in Page(path).tags
                   if tag == "a" and attributes.get("href") and not attributes["href"].startswith("#")
                   and not EXTERNAL.match(attributes["href"])}
        assert (ROOT / module["design_doc"]).resolve() in targets, module["id"]


@pytest.mark.parametrize("design_doc", ["docs/design/99-other.md", "docs/specs/01-intake-inventory.md"])
def test_build_rejects_a_misplaced_design_document(tree: Path, design_doc: str) -> None:
    path = tree / "docs/structure/src/modules.json"
    modules = json.loads(path.read_text(encoding="utf-8"))
    modules[0]["design_doc"] = design_doc
    path.write_text(json.dumps(modules, ensure_ascii=False), encoding="utf-8")
    completed = _run(tree)
    assert completed.returncode == 2
    assert "design_doc" in completed.stderr
