"""Materialize candidate-local author guidance without exposing the checkout."""

lazy from pathlib import Path
lazy from typing import Literal

lazy from snektest import agent_docs

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
GUIDES = ROOT / "guides"
# This exact file is allowlisted for both the wheel and sdist in pyproject.toml.
SNEKTEST_SKILL = ".agents/skills/snektest/SKILL.md"
PYTEST_SKILL = ".agents/skills/pytest/SKILL.md"
MODES = ("product", "matched", "plain", "skill-only", "docs-only")

type GuidanceMode = Literal["product", "matched", "plain", "skill-only", "docs-only"]


def _snapshot(*, classic: bool) -> dict[str, bytes]:
    files = {
        "snektest": (GUIDES / "snapshot-cli.sh").read_bytes(),
        "docs/agent-docs/quick-start.md": agent_docs.get_agent_docs().encode(),
        "docs/examples/index.txt": agent_docs.get_examples_listing().encode(),
        **{
            f"docs/examples/{name}.py": agent_docs.get_example_source(name).encode()
            for name in agent_docs.EXAMPLE_FILES
        },
    }
    # The classic CLI supports the bare action but has no topic argument.
    if not classic:
        files.update(
            {
                f"docs/agent-docs/{topic}.md": agent_docs.get_agent_docs(topic).encode()
                for topic in (*agent_docs.TOPICS, "all")
            }
        )
    return files


def _snektest_skill(*, classic: bool) -> dict[str, bytes]:
    if classic:
        source = GUIDES / "classic-skill.md"
    else:
        source = REPO / "snektest" / SNEKTEST_SKILL
        if source.is_symlink() or not source.is_file():
            msg = f"Snektest candidate has no regular official skill at {source}"
            raise FileNotFoundError(msg)
    return {SNEKTEST_SKILL: source.read_bytes()}


def _skill_pointer(framework: str, skill: str, fallback: str) -> bytes:
    return (
        f"When writing, reviewing, or debugging {framework} tests, consult the "
        f"`{framework.lower()}` skill (`{skill}`). If unavailable, {fallback}.\n"
    ).encode()


def guidance_files(mode: GuidanceMode, *, classic: bool) -> dict[str, dict[str, bytes]]:
    """Render the guidance for each framework once per staging operation."""
    snek_guide = "classic.md" if classic else "fresh-snektest.md"
    snek = {
        "GUIDE.md": (GUIDES / snek_guide).read_bytes(),
        **_snapshot(classic=classic),
    }
    if classic:
        snek["GUIDE.md"] += (
            b"\nRun `./snektest --agent-docs` for the complete classic guide or "
            b"`./snektest --examples` and `./snektest --example NAME` for examples.\n"
        )
    pytest = {"GUIDE.md": (GUIDES / "pytest.md").read_bytes()}
    if mode in {"product", "matched", "skill-only"}:
        snek.update(_snektest_skill(classic=classic))
    if mode in {"product", "matched", "docs-only"}:
        snek["AGENTS.md"] = b"Authoring Snektest tests: see `GUIDE.md`.\n"
        pytest["AGENTS.md"] = b"Authoring pytest tests: see `GUIDE.md`.\n"
    if mode in {"product", "matched"}:
        snek["AGENTS.md"] = _skill_pointer(
            "Snektest", SNEKTEST_SKILL, "run `./snektest --agent-docs`"
        )
    if mode == "matched":
        pytest[PYTEST_SKILL] = (GUIDES / "pytest-skill.md").read_bytes()
        pytest["AGENTS.md"] = _skill_pointer("pytest", PYTEST_SKILL, "read `GUIDE.md`")
    return {"snektest": snek, "pytest": pytest}


def write_guidance(folder: Path, files: dict[str, bytes]) -> None:
    for name, content in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        if name == "snektest":
            path.chmod(0o500)
