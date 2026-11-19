#!/usr/bin/env python3
"""Build OpenCheck's HTML structure documentation from docs/structure/src.

Output is deterministic: module order comes from modules.json and nothing depends on the clock.
`--check` writes nothing and exits 1 when a generated file differs from what the sources produce.

Link forms a fragment may use in href, rewritten for each page:
  spec:<anchor-id>         an entry of any module's spec_anchors in modules.json
  repo:<path>[#<slug>]     a repository file, with an optional GitHub heading slug for Markdown
  module:<module-id>       another module
"""

from __future__ import annotations

import argparse
import html
import json
import posixpath
import re
import sys
from pathlib import Path
from urllib.parse import quote

DEFAULT_ROOT = Path(__file__).resolve().parents[1]
SRC = "docs/structure/src"
OUT = "docs/structure"
STATUS_CLASSES = {
    "IMPLEMENTED": "is-implemented", "PARTIAL": "is-partial", "SPECIFIED": "is-specified", "OUT_OF_CORE": "is-excluded"}
MODULE_FIELDS = {"id", "title", "short", "summary", "status", "status_note", "design_doc", "spec_anchors"}
DESIGN_DIR = "docs/design"
ANCHOR_FIELDS = {"id", "label", "path", "anchor"}
MODULE_ID = re.compile(r"^[0-9]{2}-[a-z0-9]+(?:-[a-z0-9]+)*$")
LINK = re.compile(r'href="(spec|repo|module):([^"]*)"')
ID_ATTRIBUTE = re.compile(r'\sid="([^"]*)"')
FORBIDDEN_IN_FRAGMENT = re.compile(r"<(?:!doctype|html|head|body|meta|title|style|script|link|iframe)\b", re.IGNORECASE)
HEADING = re.compile(r"^#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")

SVG_DEFS = """<svg class="svg-defs" aria-hidden="true" focusable="false"><defs>
<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path class="arrow-head" d="M0 0 L10 5 L0 10 z" /></marker>
<marker id="arrow-blocked" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path class="arrow-head-blocked" d="M0 0 L10 5 L0 10 z" /></marker>
</defs></svg>"""


class BuildError(Exception):
    """A source file breaks a documented convention."""


def heading_slugs(markdown: str) -> set[str]:
    """Return the GitHub heading anchors of a Markdown document."""
    slugs: set[str] = set()
    counts: dict[str, int] = {}
    fence = None
    for line in markdown.splitlines():
        opened = FENCE.match(line)
        if opened:
            marker = opened.group(1)
            if fence is None:
                fence = marker
            elif marker[0] == fence[0] and len(marker) >= len(fence):
                fence = None
            continue
        match = HEADING.match(line) if fence is None else None
        if not match:
            continue
        text = re.sub(r"\[([^]]*)\]\([^)]*\)", r"\1", match.group(1)).replace("`", "")
        base = re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")
        seen = counts.get(base, 0)
        counts[base] = seen + 1
        slugs.add(f"{base}-{seen}" if seen else base)
    return slugs


class Sources:
    """Validated modules, their fragments and the anchor table."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self._slugs: dict[str, set[str]] = {}
        self.theme = (root / SRC / "theme.css").read_text(encoding="utf-8").rstrip("\n")
        self.modules = json.loads((root / SRC / "modules.json").read_text(encoding="utf-8"))
        if not isinstance(self.modules, list) or not self.modules:
            raise BuildError("modules.json must be a non-empty list")
        self.anchors: dict[str, dict] = {}
        self.fragments: dict[str, str] = {}
        ids = [module.get("id") for module in self.modules]
        if len(set(ids)) != len(ids) or ids != sorted(ids):
            raise BuildError("module ids must be unique and in ascending order")
        for module in self.modules:
            self._load_module(module)

    def _load_module(self, module: dict) -> None:
        if set(module) != MODULE_FIELDS:
            raise BuildError(f"{module.get('id')}: module fields must be exactly {sorted(MODULE_FIELDS)}")
        module_id = module["id"]
        if not MODULE_ID.fullmatch(module_id):
            raise BuildError(f"{module_id}: id must look like 01-some-slug")
        if module["status"] not in STATUS_CLASSES:
            raise BuildError(f"{module_id}: unknown status {module['status']}")
        if module["design_doc"] != f"{DESIGN_DIR}/{module_id}.md":
            raise BuildError(f"{module_id}: design_doc must be {DESIGN_DIR}/{module_id}.md")
        self.verify_target(module["design_doc"], None, f"{module_id}: design_doc")
        for anchor in module["spec_anchors"]:
            if anchor.get("path") != module["design_doc"]:
                raise BuildError(f"{module_id}: anchor {anchor.get('id')} must point into its own design document")
        for anchor in module["spec_anchors"]:
            self._add_anchor(module_id, anchor)
        fragment_path = self.root / SRC / f"{module_id}.html"
        if not fragment_path.is_file():
            raise BuildError(f"{module_id}: fragment {fragment_path.name} is missing")
        fragment = fragment_path.read_text(encoding="utf-8").strip("\n")
        forbidden = FORBIDDEN_IN_FRAGMENT.search(fragment)
        if forbidden:
            raise BuildError(f"{module_id}: {forbidden.group(0)} is not allowed in a fragment")
        prefix = f"m{module_id[:2]}-"
        for element_id in ID_ATTRIBUTE.findall(fragment):
            if not element_id.startswith(prefix):
                raise BuildError(f'{module_id}: id "{element_id}" must start with {prefix}')
        self.fragments[module_id] = fragment

    def _add_anchor(self, module_id: str, anchor: dict) -> None:
        if set(anchor) != ANCHOR_FIELDS:
            raise BuildError(f"{module_id}: anchor fields must be exactly {sorted(ANCHOR_FIELDS)}")
        previous = self.anchors.setdefault(anchor["id"], anchor)
        if previous != anchor:
            raise BuildError(f"{module_id}: anchor id {anchor['id']} is defined twice with different values")
        self.verify_target(anchor["path"], anchor["anchor"], f"{module_id}: anchor {anchor['id']}")

    def verify_target(self, path: str, slug: str | None, context: str) -> None:
        target = self.root / path
        if posixpath.normpath(path) != path or path.startswith(("/", "../")) or not target.is_file():
            raise BuildError(f"{context}: no repository file {path}")
        if slug is None:
            return
        if path not in self._slugs:
            self._slugs[path] = heading_slugs(target.read_text(encoding="utf-8"))
        if slug not in self._slugs[path]:
            raise BuildError(f"{context}: {path} has no heading with slug {slug}")

    def resolve(self, scheme: str, value: str, page: str, integrated: bool, context: str) -> str:
        if scheme == "module":
            if value not in self.fragments:
                raise BuildError(f"{context}: unknown module {value}")
            return f"#m{value}" if integrated else f"{value}.html"
        if scheme == "spec":
            if value not in self.anchors:
                raise BuildError(f"{context}: unknown spec anchor {value}")
            path, slug = self.anchors[value]["path"], self.anchors[value]["anchor"]
        else:
            path, _, slug = value.partition("#")
            slug = slug or None
            self.verify_target(path, slug, context)
        relative = quote(posixpath.relpath(path, posixpath.dirname(page)), safe="/")
        return f"{relative}#{quote(slug)}" if slug else relative

    def rewrite_links(self, body: str, page: str, integrated: bool, context: str) -> str:
        def replace(match: re.Match) -> str:
            resolved = self.resolve(match.group(1), match.group(2), page, integrated, context)
            return f'href="{html.escape(resolved)}"'

        return LINK.sub(replace, body)


def status_pill(status: str) -> str:
    return f'<span class="status {STATUS_CLASSES[status]}">{status}</span>'


def module_section(sources: Sources, module: dict, page: str, integrated: bool) -> str:
    module_id = module["id"]
    standalone = ""
    if integrated:
        standalone = f' <a href="modules/{module_id}.html">단독 페이지</a>'
    links = "\n".join(
        f'<li><a href="spec:{anchor["id"]}">{html.escape(anchor["label"])}</a></li>'
        for anchor in module["spec_anchors"])
    design = f'<a class="design-doc" href="repo:{module["design_doc"]}">상세 설계 문서 ({module_id}.md)</a>'
    heading = "h1" if not integrated else "h2"
    section = f"""<section class="module" id="m{module_id}">
<header class="module-head">
<p class="eyebrow">Module {module_id[:2]}</p>
<{heading}>{html.escape(module["title"])}</{heading}>
<p class="module-meta">{status_pill(module["status"])} <span>{html.escape(module["status_note"])}</span>{standalone}</p>
<p class="module-design">{design}</p>
</header>
<p class="lede">{html.escape(module["summary"])}</p>
{sources.fragments[module_id]}
<nav class="spec-links" aria-label="상세 설계 링크">
<h3>상세 설계</h3>
<ul>
<li>{design}</li>
{links}
</ul>
</nav>
</section>"""
    return sources.rewrite_links(section, page, integrated, module_id)


def page_document(sources: Sources, title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<meta name="color-scheme" content="dark" />
<title>{html.escape(title)} · OpenCheck 구조</title>
<style>
{sources.theme}
</style>
</head>
<body>
{SVG_DEFS}
<div class="shell">
{body}
</div>
</body>
</html>
"""


def module_page(sources: Sources, index: int) -> str:
    module = sources.modules[index]
    page = f"{OUT}/modules/{module['id']}.html"
    previous_link = next_link = "<span></span>"
    if index > 0:
        other = sources.modules[index - 1]
        previous_link = f'<a href="{other["id"]}.html">이전: {html.escape(other["short"])}</a>'
    if index + 1 < len(sources.modules):
        other = sources.modules[index + 1]
        next_link = f'<a href="{other["id"]}.html">다음: {html.escape(other["short"])}</a>'
    nav = f"""<nav class="page-nav" aria-label="모듈 이동">
<a href="../index.html">전체 구조</a>
{previous_link}
{next_link}
</nav>"""
    return page_document(sources, module["title"], f"{nav}\n{module_section(sources, module, page, False)}")


def overview_node(module: dict, x: int, y: int, width: int, height: int = 84) -> str:
    """Return one linked node of the overview; every value comes from modules.json."""
    status_class = STATUS_CLASSES[module["status"]]
    title = html.escape(module["short"])
    return f"""<a href="#m{module['id']}" aria-label="{module['id'][:2]} {html.escape(module['title'])}">
<rect class="node {status_class}" x="{x}" y="{y}" width="{width}" height="{height}" rx="10" />
<text class="t-code" x="{x + 12}" y="{y + 24}">{module['id'][:2]} · {module['status']}</text>
<text class="t" x="{x + 12}" y="{y + 56}">{title}</text>
</a>"""


# Overview layout keyed by module id (x, y). Every module in modules.json must have a slot, so adding or renaming a
# module is a visible build error instead of a silently misplaced node.
LAYOUT = {
    "01-intake-inventory": (16, 74), "03-recon-coverage": (180, 74), "04-analysis-agent": (344, 74),
    "06-critique-refine": (508, 74), "02-threat-models": (180, 214), "05-footprint-graph": (344, 214),
    "07-orchestration": (508, 214), "08-budget-clean-room": (16, 214), "09-scoring-experiments": (760, 214),
    "10-stage2-dynamic": (760, 74),
}
NODE_W, NODE_H = 148, 84


def overview_diagram(modules: list[dict]) -> str:
    """Draw Stage 1 (agent loop + host support row), the Stage 2 handoff and the dev scoring branch."""
    by_id = {module["id"]: module for module in modules}
    if set(by_id) != set(LAYOUT):
        raise BuildError(f"overview layout covers {sorted(LAYOUT)}, modules.json has {sorted(by_id)}")
    parts = [
        '<rect class="zone" x="4" y="28" width="676" height="290" rx="12" />',
        '<text class="zone-label" x="16" y="52">Stage 1 · 정적 발견 (코어) — 판단은 에이전트, 호스트는 접지·한도·완결성</text>',
        '<rect class="zone" x="740" y="28" width="188" height="140" rx="12" />',
        '<text class="zone-label" x="752" y="52">Stage 2 · 동적 확정 (코어 밖)</text>',
    ]
    for module_id, (x, y) in LAYOUT.items():
        parts.append(overview_node(by_id[module_id], x, y, NODE_W, NODE_H))
    mid = 74 + NODE_H // 2
    edges = [
        f'<path class="edge" d="M164 {mid} H178" />',            # 01 -> 03
        f'<path class="edge" d="M328 {mid} H342" />',            # 03 -> 04
        f'<path class="edge" d="M492 {mid - 12} H506" />',       # 04 -> 06 (EMIT)
        f'<path class="edge" d="M506 {mid + 12} H494" />',       # 06 -> 04 (REFINE)
        f'<path class="edge" d="M656 {mid} H758" />',            # 06 -> 10 (forwarded)
        '<path class="edge" d="M410 212 V160" />',               # 05 -> 04 (summary)
        '<path class="edge" d="M426 160 V212" />',               # 04 -> 05 (footprint)
        '<path class="edge" d="M254 212 V190 H380 V160" />',     # 02 -> 04 (threat model + playbook)
        '<path class="edge" d="M582 212 V160" />',               # 07 -> 06 (state policy)
        '<path class="edge edge-dashed" d="M90 212 V182 H360 V160" />',   # 08 bounds every LLM call
        '<path class="edge" d="M640 160 V190 H700 V256 H758" />',          # 06 -> 09 (dev scoring)
    ]
    parts.extend(edges)
    parts.append(f'<text class="t-note" x="666" y="{mid - 8}">후보 인계</text>')
    parts.append(f'<text class="t-note" x="452" y="{74 - 8}" text-anchor="middle">EMIT · REFINE</text>')
    parts.append('<text class="t-note" x="16" y="340">점선: 모든 LLM 호출은 클린룸과 예산 장부를 거친다. 09는 dev 채점(정답 라벨)이며 제품 경로가 아니다.</text>')
    label = "Stage 1 에이전트 루프(01 수집, 03 recon, 04 Analysis, 06 Critique)와 지원 모듈, Stage 2 인계와 채점 분기"
    return f'<svg class="flow" viewBox="0 20 940 336" role="img" aria-label="{label}">\n' + "\n".join(parts) + "\n</svg>"


def index_page(sources: Sources) -> str:
    modules = sources.modules
    page = f"{OUT}/index.html"
    navigation = "\n".join(
        f'<li><a href="#m{module["id"]}"><span>{module["id"][:2]} {html.escape(module["title"])}</span>'
        f'{status_pill(module["status"])}</a></li>'
        for module in modules)
    sections = "\n".join(module_section(sources, module, page, True) for module in modules)
    design_index = sources.resolve("repo", f"{DESIGN_DIR}/README.md", page, True, "index")
    pitfalls = sources.resolve("repo", "PITFALLS.md", page, True, "index")
    experiments = sources.resolve("repo", "docs/development/experiments/README.md", page, True, "index")
    overview = f"""<header class="overview">
<p class="eyebrow">OpenCheck structure</p>
<h1>OpenCheck 구조</h1>
<p class="lede">OpenCheck는 오픈소스를 쓰기 전에 그 <strong>정확한 소스 스냅샷</strong>을 분석해 "어떤 공격 표면과 취약점 후보가
있고, 어떤 코드 근거가 그걸 뒷받침하며, 못 본 영역은 어디인가"에 답하는 <strong>에이전트 중심</strong> 보안 분석기다.
라이브러리에 "안전" 도장을 찍지 않는다. 근거를 단 후보와 커버리지를 내고, 진짜 취약점인지는 동적 확정(Stage 2)이 가린다.</p>
<p class="lede"><strong>결정론 분석기가 아니다.</strong> 어디를 볼지, 무엇이 후보인지, 등급과 신뢰도, 반박으로 후보를 죽일지는 전부
에이전트(recon · Analysis · Critique · Orchestration)가 판단한다. 어떤 영역을 볼지는 recon이, 어디서 무엇을 읽고 언제 멈출지는 Analysis가,
sink에서 source로의 역추적은 Critique가, 처리 순서와 최종 처분은 Orchestration이 정한다. 호스트는 최소로 둔다: 세션 러너(호출·읽기 도구 실행·세션 누적·
최종 응답 형식 검사), 고정 스냅샷 위의 읽기 도구 다섯 개, 역할별 출력 스키마와 인용 참조 검사, 파이프라인, 클린룸, 런 토큰 상한 하나뿐이다. 신뢰도는
코드가 아니라 에이전트 하네스로 올린다. 결정론 등급기·결정론 기각기를 만들었다가 지운 이유는 각 모듈 페이지의 "왜 이 구조인가"에 실험과 함께 적었다.</p>
<figure class="diagram">
{overview_diagram(modules)}
<figcaption>노드를 누르면 해당 모듈 설명으로 이동한다. 각 모듈 페이지는 알고리즘, 이 구조를 고르게 한 실험·결정, 버린 대안을 설명하고
<a href="{design_index}">상세 설계 문서</a>(에이전트에게 구현을 맡길 수 있는 계약)로 이어진다.</figcaption>
</figure>
<div class="card-grid">
<article class="card"><h3>recall은 Stage 1, 정밀도는 Stage 2</h3><p>Stage 1은 오탐을 많이 내도 된다. Critique가 코드를 인용해 반박하면
Analysis가 답하거나, 정할 수 없는 의존을 남기거나, 주장을 철회한다. Orchestration은 코드로 접지된 결정적 반박을 Analysis가 철회로 받아들였을 때만
후보를 버린다 — 예산 상한이나 답 없는 라운드는 철회가 아니다. 애매하면 Stage 2로 넘긴다. 진짜 후보를 지우면 복구할 수 없기 때문이다.</p></article>
<article class="card"><h3>세션 기억과 인용 사슬</h3><p>호스트가 에이전트 세션을 그대로 쌓아 다시 싣고, 넘칠 때만 에이전트가 적은 기록(Analysis의 족적,
Critique·recon의 작업 메모)의 요약으로 줄인다(진행 중 라운드의 요청은 그대로 남는다). 후보는 에이전트가 고른 source→sink 인용 사슬로 주장하고, 호스트는 그 사슬의 구조와
인용(그 세션에 실제로 보인 줄의 보인 구간, 축자 일치)만 확인한다. 받아들인 후보 객체 하나가 그대로 Critique·REFINE·Stage 2 인계의 재료다.</p></article>
<article class="card"><h3>근거는 실험 기록</h3><p>구조 선택마다 근거 실험이 있다. 실험 유닛은 <a href="{experiments}">실험 레지스트리</a>,
틀렸던 주장과 교훈은 <a href="{pitfalls}">PITFALLS</a>에 있다.</p></article>
</div>
<ul class="legend" aria-label="상태 범례">
<li>{status_pill("IMPLEMENTED")} 구현·검증됨</li>
<li>{status_pill("PARTIAL")} 일부 구현, 나머지는 설계 문서에 명세</li>
<li>{status_pill("SPECIFIED")} 설계만 있고 구현 전</li>
<li>{status_pill("OUT_OF_CORE")} 코어 밖 (선택 확장, 미구현)</li>
</ul>
<nav aria-label="모듈 목록">
<ol class="module-nav">
{navigation}
</ol>
</nav>
</header>"""
    return page_document(sources, "전체 구조", f"{overview}\n{sections}")


def expected_files(root: Path) -> dict[str, str]:
    """Map each generated repository path to its exact content."""
    sources = Sources(root)
    files = {f"{OUT}/index.html": index_page(sources)}
    for index, module in enumerate(sources.modules):
        files[f"{OUT}/modules/{module['id']}.html"] = module_page(sources, index)
    return files


def stale_files(root: Path, expected: dict[str, str]) -> list[str]:
    """Return generated-directory files that no source produces any longer."""
    directory = root / OUT / "modules"
    present = (f"{OUT}/modules/{path.name}" for path in directory.iterdir()) if directory.is_dir() else ()
    return sorted(path for path in present if path not in expected)


def check(root: Path) -> list[str]:
    """Return one line per difference between the tree and what the sources produce."""
    expected = expected_files(root)
    problems = [f"stale: {path}" for path in stale_files(root, expected)]
    for path, content in expected.items():
        target = root / path
        if not target.is_file():
            problems.append(f"missing: {path}")
        elif target.read_bytes() != content.encode("utf-8"):
            problems.append(f"differs: {path}")
    return problems


def build(root: Path) -> None:
    expected = expected_files(root)
    (root / OUT / "modules").mkdir(parents=True, exist_ok=True)
    for path in stale_files(root, expected):
        (root / path).unlink()
    for path, content in expected.items():
        (root / path).write_bytes(content.encode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="exit 1 if a generated file is out of date")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="repository root")
    arguments = parser.parse_args(argv)
    try:
        if not arguments.check:
            build(arguments.root)
            return 0
        problems = check(arguments.root)
    except BuildError as error:
        print(f"build_structure_docs: {error}", file=sys.stderr)
        return 2
    for problem in problems:
        print(problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
