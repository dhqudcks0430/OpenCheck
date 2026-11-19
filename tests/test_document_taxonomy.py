import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SPECS = REPO_ROOT / "docs" / "specs"
PLANS = REPO_ROOT / "docs" / "plans"
DESIGN = REPO_ROOT / "docs" / "design"


def test_one_design_document_per_module_and_no_amendments() -> None:
    assert not (REPO_ROOT / "docs" / "superpowers").exists()
    assert not SPECS.exists(), "contracts live in docs/design/, not docs/specs/"
    assert not PLANS.exists(), "implementation steps live in the module design document, not docs/plans/"
    modules = json.loads((REPO_ROOT / "docs/structure/src/modules.json").read_text(encoding="utf-8"))
    ids = {module["id"] for module in modules}
    documents = {path.stem for path in DESIGN.glob("*.md") if path.name != "README.md"}
    assert documents == ids, "docs/design/ holds exactly one document per structure module"
    index = (DESIGN / "README.md").read_text(encoding="utf-8")
    for module_id in sorted(ids):
        assert f"({module_id}.md)" in index, f"docs/design/README.md does not list {module_id}"
        text = (DESIGN / f"{module_id}.md").read_text(encoding="utf-8")
        assert not re.search(r"^#{1,6}\s*Amendment\b", text, re.MULTILINE), f"{module_id}: edit in place, no Amendment"


def test_no_markdown_link_targets_a_missing_local_file() -> None:
    for markdown in (REPO_ROOT / "docs").rglob("*.md"):
        source = markdown.read_text(encoding="utf-8")
        for match in re.finditer(r"\[[^]]+\]\(([^)]+)\)", source):
            raw_target = match.group(1)
            target = raw_target.strip("<>").split("#", 1)[0]
            if (
                not target
                or "<" in raw_target
                or "://" in target
                or target.startswith("mailto:")
            ):
                continue
            assert (markdown.parent / target).resolve().is_file(), (
                f"{markdown}: missing local link target {target}"
            )
