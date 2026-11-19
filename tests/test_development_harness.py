from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CROSS_MODEL_SKILL = ROOT / ".agents/skills/opencheck-cross-model-workflow/SKILL.md"
CROSS_MODEL_PLANNING_PROMPT = (
    ROOT
    / ".agents/skills/opencheck-cross-model-workflow/references/claude-planning-prompt.md"
)
CROSS_MODEL_REVIEW_PROMPT = (
    ROOT
    / ".agents/skills/opencheck-cross-model-workflow/references/claude-final-review-prompt.md"
)


def test_external_claude_review_workflow_is_retired() -> None:
    retired_paths = (
        "CLAUDE.md",
        "scripts/claude-review.ps1",
        "scripts/request_claude_review.sh",
        "docs/development/templates/review-pack.md",
        "docs/development/templates/claude-feedback.md",
    )
    assert [path for path in retired_paths if (ROOT / path).exists()] == []
    agents = (ROOT / "AGENTS.md").read_text("utf-8")
    readme = (ROOT / "docs/development/README.md").read_text("utf-8")
    work_item = (ROOT / "docs/development/templates/work-item.md").read_text("utf-8")
    assert "External Claude Review Gate" not in agents
    assert "Claude feedback is required" not in agents
    assert "## Claude 피드백" not in readme
    assert "Claude feedback:" not in work_item
    historical_records = (
        "docs/development/work-items/codex-claude-review-gate.md",
        "docs/development/process/2026-08-09-codex-claude-review-gate-design.md",
        "docs/development/process/2026-08-09-codex-claude-review-gate.md",
    )
    assert [path for path in historical_records if not (ROOT / path).is_file()] == []


def test_registry_uses_review_disposition_header() -> None:
    registry_header = (ROOT / "docs/development/registry.md").read_text("utf-8").splitlines()[2]
    assert "Review disposition" in registry_header
    assert "Claude feedback" not in registry_header


def test_development_harness_contract_files_exist() -> None:
    required = [
        "docs/development/README.md",
        "docs/development/registry.md",
        "docs/development/templates/work-item.md",
        "docs/development/work-items/external-claude-review-workflow-retirement.md",
    ]
    assert [path for path in required if not (ROOT / path).is_file()] == []
    assert CROSS_MODEL_SKILL.is_file()
    assert CROSS_MODEL_PLANNING_PROMPT.is_file()
    assert CROSS_MODEL_REVIEW_PROMPT.is_file()


def test_manual_cross_model_skill_is_explicit_and_bounded() -> None:
    text = CROSS_MODEL_SKILL.read_text(encoding="utf-8")

    assert text.startswith("---\n")
    for command in ("start <goal>", "resume <work-item-path>", "review <work-item-path>"):
        assert command in text
    for state in (
        "CLAUDE_UNAVAILABLE",
        "CODEX_PLAN_REVIEW_BLOCKED",
        "AWAITING_CLAUDE_REVIEW",
        "AWAITING_USER_DECISION",
    ):
        assert state in text
    assert "No implicit activation" in text
    assert "one Claude invocation" in text
    assert "Do not retry automatically" in text
    assert "Do not remediate" in text


def test_manual_cross_model_skill_uses_only_the_active_cc_companion() -> None:
    text = CROSS_MODEL_SKILL.read_text(encoding="utf-8")

    assert "active `cc` plugin root" in text
    assert "scripts/claude-companion.mjs" in text
    assert 'claude-companion.mjs" task' in text
    assert 'claude-companion.mjs" adversarial-review' in text
    assert "Do not pass `--write`" in text
    assert "Do not invoke raw `claude`" in text
    assert "Do not guess or scan plugin cache paths" in text
    assert "Do not nested-invoke public `$cc:` skills" in text


def test_claude_planning_prompt_is_read_only_and_structured() -> None:
    text = CROSS_MODEL_PLANNING_PROMPT.read_text(encoding="utf-8")

    assert "read-only" in text
    assert "Do not create, edit, move, or delete files" in text
    assert "BEGIN OPENcheck DESIGN" in text
    assert "END OPENcheck DESIGN" in text
    assert "BEGIN OPENcheck IMPLEMENTATION PLAN" in text
    assert "END OPENcheck IMPLEMENTATION PLAN" in text
    for field in ("Scope", "Contracts", "Security", "Tests", "Completion criteria"):
        assert field in text


def test_claude_final_review_prompt_is_read_only_and_actionable() -> None:
    text = CROSS_MODEL_REVIEW_PROMPT.read_text(encoding="utf-8")

    assert "read-only" in text
    assert "Do not create, edit, move, or delete files" in text
    assert "Verdict: OK" in text
    assert "Verdict: CONCERN" in text
    for field in (
        "Severity",
        "File",
        "Line",
        "Trigger",
        "Impact",
        "Evidence",
        "Recommendation",
    ):
        assert field in text
    assert "Do not fix findings" in text


def test_work_item_template_requires_living_spec_evidence() -> None:
    template = (ROOT / "docs/development/templates/work-item.md").read_text("utf-8")
    assert "Living specification" in template
    assert "검증 증빙" in template
    assert "위험도" in template


def test_development_workflow_uses_four_primary_states() -> None:
    readme = (ROOT / "docs/development/README.md").read_text("utf-8")
    assert "DRAFT → IMPLEMENTING → VERIFIED → DONE" in readme
    assert "CODEX_SPEC_READY" not in readme
    assert "CLAUDE_FEEDBACK_RECORDED" not in readme


def test_work_item_template_links_the_detailed_design() -> None:
    template = (ROOT / "docs/development/templates/work-item.md").read_text("utf-8")
    assert "상세 설계" in template
    assert "목표" in template
    assert "비목표" in template


def test_manual_cross_model_workflow_is_documented_as_opt_in() -> None:
    paths = (
        ROOT / "AGENTS.md",
        ROOT / "docs/development/README.md",
        ROOT / "docs/Agent_Workflow_통합_명세서.md",
        ROOT / "docs/현재_구현_상태.md",
    )
    texts = [path.read_text(encoding="utf-8") for path in paths]

    assert all("$opencheck-cross-model-workflow" in text for text in texts)
    agents = texts[0]
    assert "user explicitly invokes" in agents
    assert "automatic hook" in agents
    assert "Claude is read-only" in agents
    assert "Codex" in agents
    assert "기본·필수 외부 Claude workflow 없음" in texts[3]


def test_manual_cross_model_workflow_is_registered() -> None:
    registry = (ROOT / "docs/development/registry.md").read_text(encoding="utf-8")

    assert "opencheck-cross-model-workflow" in registry
    assert "docs/development/work-items/opencheck-cross-model-workflow.md" in registry
