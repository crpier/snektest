"""The agent guide is discoverable in layers and its quick start works as printed."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

from snektest import (
    BadRequestError,
    agent_docs,
    assert_eq,
    assert_false,
    assert_in,
    assert_is_not_none,
    assert_le,
    assert_ne,
    assert_raises,
    assert_true,
    temporary_directory,
    test,
)
from testutils.docblocks import extract_blocks

_TOPIC_NAMES = (
    "philosophy",
    "cases",
    "fixtures",
    "assertions",
    "async",
    "outcomes",
    "properties",
    "stateful",
    "cli",
    "reports",
    "workers",
    "progress",
    "runner",
    "typing",
    "temporary",
    "logging",
    "memory",
    "benchmark",
    "schema",
    "graphql",
    "startup",
)
_EXAMPLE_REFERENCE = re.compile(r"--example\s+([a-z][a-z0-9_-]*)\b")
_SELECTOR = "test_price.py::test_price[small]"


def _cli(cwd: Path, *args: str, expected: int = 0) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        [sys.executable, "-m", "snektest", *args],
        cwd=cwd,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        capture_output=True,
        check=False,
        encoding="utf-8",
        timeout=15,
    )
    assert_eq(
        result.returncode, expected, msg=f"{args!r}\n{result.stdout}{result.stderr}"
    )
    return result


@test(mark="fast")
def test_quick_start_indexes_every_topic_within_its_byte_budget() -> None:
    starter = agent_docs.get_agent_docs()
    assert_le(len(starter.encode("utf-8")), 3500)
    index_names = set(re.findall(r"`(?:[^`\n]*--agent-docs\s+)?([a-z]+)`", starter))
    assert_eq(tuple(agent_docs.TOPICS), _TOPIC_NAMES)
    assert_eq((set(_TOPIC_NAMES) | {"all"}) - index_names, set())


@test(mark="fast")
def test_all_is_the_quick_start_followed_by_each_focused_guide_once() -> None:
    full = agent_docs.get_agent_docs("all")
    assert_eq(full, agent_docs.AGENT_DOCS)
    starter = agent_docs.get_agent_docs().strip()
    assert_eq(full.count(starter), 1)
    end = full.index(starter) + len(starter)
    for topic in _TOPIC_NAMES:
        body = agent_docs.get_agent_docs(topic)
        assert_eq(body, agent_docs.TOPICS[topic])
        _ = assert_is_not_none(
            re.search(r"^#{1,6}\s+\S", body, re.MULTILINE), msg=topic
        )
        section = body.strip()
        assert_eq(full.count(section), 1, msg=topic)
        start = full.find(section, end)
        assert_ne(start, -1, msg=f"{topic} is out of order")
        end = start + len(section)

    with assert_raises(BadRequestError):
        _ = agent_docs.get_agent_docs("not-a-topic")


@test(mark="medium")
def test_example_links_resolve_to_bundled_python() -> None:
    routes = (
        ("philosophy", "basic"),
        ("cases", "parametrize"),
        ("assertions", "basic"),
        ("async", "anyio"),
        ("properties", "async"),
        ("stateful", "stateful"),
        ("fixtures", "fixtures"),
        ("fixtures", "transactions"),
        ("outcomes", "outcomes"),
        ("typing", "typing"),
        ("temporary", "temporary"),
        ("logging", "logging"),
        ("memory", "memory"),
        ("benchmark", "benchmark"),
        ("schema", "schema"),
        ("graphql", "graphql"),
    )
    examples = set(_EXAMPLE_REFERENCE.findall(agent_docs.get_examples_listing()))
    assert_eq(examples, {example for _, example in routes})
    references = set(_EXAMPLE_REFERENCE.findall(agent_docs.AGENT_DOCS))
    assert_eq(references - examples, set())
    for example in sorted(examples):
        source = agent_docs.get_example_source(example)
        assert_ne(source.strip(), "", msg=example)
        _ = compile(source, f"<example {example}>", "exec")

    for topic, example in routes:
        assert_in(example, _EXAMPLE_REFERENCE.findall(agent_docs.get_agent_docs(topic)))


@test(mark="slow")
def test_cli_prints_the_same_guides_for_both_spellings() -> None:
    project = temporary_directory()
    starter = _cli(project, "--agent-docs").stdout
    assert_eq(starter, agent_docs.get_agent_docs())
    assert_eq(_cli(project, "--llms").stdout, starter)
    focused = _cli(project, "--agent-docs", "cases").stdout
    assert_eq(focused, agent_docs.TOPICS["cases"])
    assert_eq(_cli(project, "--llms", "cases").stdout, focused)
    assert_eq(_cli(project, "--agent-docs", "all").stdout, agent_docs.AGENT_DOCS)


@test(mark="slow")
def test_invalid_guide_requests_never_import_or_run_tests() -> None:
    project = temporary_directory()
    consumer = project / "test_consumer.py"
    _ = consumer.write_text(
        dedent("""
            from pathlib import Path
            from snektest import test

            Path("imported").touch()

            @test
            def test_consumer() -> None:
                Path("executed").touch()
        """),
        encoding="utf-8",
    )
    bad = _cli(project, "--agent-docs", "not-a-topic", expected=2)
    diagnostic = bad.stdout + bad.stderr
    assert_in("not-a-topic", diagnostic)
    assert_eq(set(_TOPIC_NAMES) - set(re.findall(r"\b[a-z]+\b", diagnostic)), set())

    for conflict in ("--examples", consumer.name, "--json-output"):
        _ = _cli(project, "--agent-docs", "cases", conflict, expected=2)

    assert_false((project / "imported").exists())
    assert_false((project / "executed").exists())


@test(mark="slow")
def test_quick_start_exact_selector_collects_and_runs_the_named_case() -> None:
    starter = agent_docs.get_agent_docs()
    assert_true(f"'{_SELECTOR}'" in starter, msg=f"Missing shell-quoted {_SELECTOR}")
    project = temporary_directory()
    source = assert_is_not_none(
        next(
            (
                block.code
                for block in extract_blocks(starter, "quick start")
                if block.lang == "python" and re.search(r"\btest_price\b", block.code)
            ),
            None,
        ),
        msg="The quick start must provide the Python source for test_price.py",
    )
    _ = (project / "test_price.py").write_text(source, encoding="utf-8")
    collected = _cli(project, _SELECTOR, "--collect-only", "--json-output")
    assert_eq(
        [row["name"] for row in json.loads(collected.stdout)["tests"]], [_SELECTOR]
    )
    executed = _cli(project, _SELECTOR, "--json-output", "--no-cache")
    run = json.loads(executed.stdout)
    assert_eq([row["name"] for row in run["tests"]], [_SELECTOR])
    assert_eq(run["passed"], 1)


@test(mark="slow")
def test_printed_stateful_example_collects_and_runs_each_selector() -> None:
    project = temporary_directory()
    consumer = project / "test_stateful.py"
    source = _cli(project, "--example", "stateful").stdout
    _ = consumer.write_text(source, encoding="utf-8")
    selectors = [
        f"{consumer.name}::test_publication_order",
        f"{consumer.name}::test_replica_converges",
        f"{consumer.name}::test_stale_delivery",
    ]
    options = ("--no-cache", "--json-output", "--backend", "asyncio")

    collected = _cli(project, consumer.name, "--collect-only", *options)
    assert_eq([row["name"] for row in json.loads(collected.stdout)["tests"]], selectors)
    for workers in ((), ("--workers", "1")):
        executed = _cli(project, *selectors, *options, *workers)
        run = json.loads(executed.stdout)
        assert_eq([row["name"] for row in run["tests"]], selectors)
        assert_eq(run["passed"], len(selectors))


@test(mark="medium")
def test_shared_guides_match_installed_topics() -> None:
    """The website uses the installed topics with a page-level title."""
    for topic in ("typing", "graphql"):
        guide = Path(f"docs/guides/{topic}.md").read_text(encoding="utf-8")
        assert_eq(
            guide, agent_docs.get_agent_docs(topic).removeprefix("#").rstrip() + "\n"
        )
