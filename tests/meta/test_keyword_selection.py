"""Public keyword selection across collection, local execution, and workers."""

import asyncio
import json
import os
import subprocess
import sys
from collections.abc import AsyncGenerator
from pathlib import Path
from tempfile import TemporaryDirectory
from textwrap import dedent

from snektest import (
    assert_eq,
    assert_false,
    assert_in,
    cases,
    fixture,
    test,
)

_MODES = (
    ("local", ()),
    ("workers", ("--workers", "2")),
    ("collection", ("--collect-only",)),
)


def _write_project(root: Path) -> None:
    (root / "pyproject.toml").write_text("[tool.snektest]\n", encoding="utf-8")
    (root / "tests" / "auth").mkdir(parents=True)
    (root / "tests" / "auth" / "test_first.py").write_text(
        dedent("""
            from snektest import cases, test

            @cases(mark="fast")
            def test_alpha(value: int) -> None:
                pass

            test_alpha.case("red", 1)
            test_alpha.case("blue", 2)

            @test(mark="medium")
            def test_slow_connection() -> None:
                pass
        """),
        encoding="utf-8",
    )
    (root / "tests" / "test_second.py").write_text(
        dedent("""
            from snektest import test

            @test(mark="slow")
            def test_beta() -> None:
                pass
        """),
        encoding="utf-8",
    )
    (root / "test_empty.py").write_text("", encoding="utf-8")
    (root / "test_bad_import.py").write_text(
        "raise RuntimeError('import must not happen')\n", encoding="utf-8"
    )


@fixture
async def _project() -> AsyncGenerator[Path]:
    directory = await asyncio.to_thread(
        lambda: TemporaryDirectory(prefix="keyword-checkout-")
    )
    try:
        root = Path(directory.name)
        await asyncio.to_thread(_write_project, root)
        yield root
    finally:
        await asyncio.to_thread(directory.cleanup)


async def _run(root: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    def run_command() -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "snektest.cli", "--json-output", *arguments],
            cwd=root,
            env={**os.environ, "XDG_CACHE_HOME": str(root / "cache")},
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )

    return await asyncio.to_thread(run_command)


@cases(mark="slow")
async def test_keyword_selection_is_global(mode: tuple[str, ...]) -> None:
    """An unmatched positional file does not invalidate a keyword selection."""
    root = await _project()

    completed = await _run(
        root,
        "tests/auth/test_first.py",
        "tests/test_second.py",
        "-k",
        "RED",
        *mode,
    )
    document = json.loads(completed.stdout)

    assert_eq(completed.returncode, 0)
    assert_eq(len(document["tests"]), 1)
    assert_in("test_alpha[red]", completed.stdout)
    assert_false("test_beta" in completed.stdout)


for _mode_id, _mode in _MODES:
    test_keyword_selection_is_global.case(_mode_id, _mode)


@cases(mark="slow")
async def test_keyword_searches_collected_names(example: tuple[str, int]) -> None:
    root = await _project()
    expression, count = example

    completed = await _run(root, "tests", "--collect-only", "-k", expression)

    assert_eq(completed.returncode, 0)
    assert_eq(len(json.loads(completed.stdout)["tests"]), count)


test_keyword_searches_collected_names.case("marker-or-function", ("slow", 2))
test_keyword_searches_collected_names.case("directory", ("auth", 3))
test_keyword_searches_collected_names.case("module", ("test_second.py", 1))
test_keyword_searches_collected_names.case("case-exclusion", ("alpha and not blue", 1))
test_keyword_searches_collected_names.case("boolean", ("(red or beta) and not blue", 2))
test_keyword_searches_collected_names.case("empty-expression", ("", 4))


@cases(mark="slow")
async def test_quoted_keyword_matches_a_parameter_phrase(mode: tuple[str, ...]) -> None:
    root = await _project()
    file = root / "tests" / "test_reconnect.py"
    _ = file.write_text(
        dedent("""
            from snektest import assert_true, cases

            @cases(mark="slow")
            def test_reconnect(alice_first: bool) -> None:
                assert_true(alice_first)

            test_reconnect.case("Alice reconnects first", True)
            test_reconnect.case("reconnects Alice first", False)
            test_reconnect.case("Alice reconnects last", False)
        """),
        encoding="utf-8",
    )

    completed = await _run(
        root, str(file), "-k", 'slow and "ALICE RECONNECTS FIRST"', *mode
    )

    assert_eq(completed.returncode, 0, msg=completed.stdout + completed.stderr)
    selected = json.loads(completed.stdout)["tests"]
    assert_eq(len(selected), 1)
    assert_in("test_reconnect[Alice reconnects first]", completed.stdout)


for _mode_id, _mode in _MODES:
    test_quoted_keyword_matches_a_parameter_phrase.case(_mode_id, _mode)


@cases(mark="slow")
async def test_keyword_intersects_marker(mode: tuple[str, ...]) -> None:
    root = await _project()

    completed = await _run(
        root,
        "tests/auth/test_first.py",
        "tests/test_second.py",
        "-k",
        "slow",
        "--mark",
        "slow",
        *mode,
    )

    assert_eq(completed.returncode, 0)
    assert_eq(len(json.loads(completed.stdout)["tests"]), 1)
    assert_in("test_beta", completed.stdout)
    assert_false("test_slow_connection" in completed.stdout)


for _mode_id, _mode in _MODES:
    test_keyword_intersects_marker.case(_mode_id, _mode)


@cases(mark="slow")
async def test_keyword_preserves_repeated_occurrences(mode: tuple[str, ...]) -> None:
    root = await _project()

    completed = await _run(
        root,
        "tests/auth/test_first.py",
        "tests/test_second.py",
        "tests/auth/test_first.py",
        "-k",
        "red or beta",
        *mode,
    )

    assert_eq(completed.returncode, 0)
    assert_eq(
        [
            entry["name"].split("::", 1)[1]
            for entry in json.loads(completed.stdout)["tests"]
        ],
        [
            "test_alpha[red]",
            "test_beta",
            "test_alpha[red]",
        ],
    )


for _mode_id, _mode in _MODES:
    test_keyword_preserves_repeated_occurrences.case(_mode_id, _mode)


@cases(mark="slow")
async def test_empty_keyword_selection_requires_opt_in(mode: tuple[str, ...]) -> None:
    root = await _project()

    completed = await _run(root, "tests", "-k", "absent", *mode)

    assert_eq(completed.returncode, 2)
    assert_eq(json.loads(completed.stdout)["error"]["type"], "EmptyCollectionError")
    assert_in("absent", completed.stdout)


for _mode_id, _mode in _MODES:
    test_empty_keyword_selection_requires_opt_in.case(_mode_id, _mode)


@cases(mark="slow")
async def test_allow_empty_keyword_selection(mode: tuple[str, ...]) -> None:
    root = await _project()

    completed = await _run(root, "tests", "-k", "absent", "--allow-empty", *mode)

    assert_eq(completed.returncode, 0)
    assert_eq(json.loads(completed.stdout)["tests"], [])


for _mode_id, _mode in _MODES:
    test_allow_empty_keyword_selection.case(_mode_id, _mode)


@cases(mark="slow")
async def test_keyword_cannot_hide_invalid_selector(
    selector: str, mode: tuple[str, ...]
) -> None:
    root = await _project()

    completed = await _run(root, selector, "-k", "absent", "--allow-empty", *mode)

    assert_eq(completed.returncode, 2)
    assert_eq(json.loads(completed.stdout)["error"]["type"], "CollectionError")


for _selector_id, _selector in (
    ("function", "tests/auth/test_first.py::missing"),
    ("case", "tests/auth/test_first.py::test_alpha[missing]"),
):
    for _mode_id, _mode in _MODES:
        test_keyword_cannot_hide_invalid_selector.case(
            f"{_selector_id}-{_mode_id}", _selector, _mode
        )


@test(mark="slow")
async def test_keyword_cannot_hide_empty_positional_file() -> None:
    root = await _project()

    completed = await _run(root, "tests", "test_empty.py", "-k", "red")

    assert_eq(completed.returncode, 2)
    assert_in("test_empty.py", json.loads(completed.stdout)["error"]["message"])


@cases(mark="slow")
async def test_invalid_keyword_fails_before_import(mode: tuple[str, ...]) -> None:
    root = await _project()

    for expression in ("alpha and", '"unfinished phrase'):
        completed = await _run(root, "test_bad_import.py", "-k", expression, *mode)

        assert_eq(completed.returncode, 2)
        assert_in("Invalid keyword expression", completed.stdout)
        assert_false("import must not happen" in completed.stdout)


for _mode_id, _mode in _MODES:
    test_invalid_keyword_fails_before_import.case(_mode_id, _mode)


@test(mark="slow")
async def test_checkout_directory_is_not_searchable() -> None:
    root = await _project()

    completed = await _run(root, "tests", "-k", "keyword-checkout")

    assert_eq(completed.returncode, 2)
    assert_eq(json.loads(completed.stdout)["error"]["type"], "EmptyCollectionError")


@test(mark="slow")
async def test_absolute_paths_use_project_relative_names() -> None:
    root = await _project()

    completed = await _run(root, str(root / "tests"), "-k", "auth")

    assert_eq(completed.returncode, 0)
    assert_eq(len(json.loads(completed.stdout)["tests"]), 3)


@cases(mark="slow")
async def test_allow_empty_preserves_valid_keyword_matches(
    mode: tuple[str, ...],
) -> None:
    root = await _project()

    completed = await _run(
        root, "tests", "test_empty.py", "-k", "red", "--allow-empty", *mode
    )

    assert_eq(completed.returncode, 0)
    assert_eq(len(json.loads(completed.stdout)["tests"]), 1)


for _mode_id, _mode in _MODES:
    test_allow_empty_preserves_valid_keyword_matches.case(_mode_id, _mode)


@test(mark="slow")
async def test_replacement_worker_reuses_keyword_selection() -> None:
    root = await _project()
    await asyncio.to_thread(
        (root / "test_replacement.py").write_text,
        dedent("""
            import os
            from snektest import test

            @test()
            def test_selected_crash() -> None:
                os._exit(7)

            @test()
            def test_excluded() -> None:
                raise RuntimeError("excluded body ran")

            @test()
            def test_selected_survivor() -> None:
                pass
        """),
        encoding="utf-8",
    )

    completed = await _run(
        root, "test_replacement.py", "-k", "selected", "--workers", "1"
    )
    document = json.loads(completed.stdout)

    assert_eq(completed.returncode, 1)
    assert_eq(document["passed"], 1)
    assert_eq(len(document["tests"]), 2)
    assert_in("test_selected_survivor", completed.stdout)
    assert_false("test_excluded" in completed.stdout)


@test(mark="slow")
async def test_keyword_baseline_update_preserves_unobserved_tests() -> None:
    root = await _project()
    benchmark_file = root / "test_perf.py"
    await asyncio.to_thread(
        benchmark_file.write_text,
        dedent("""
            from snektest import assert_benchmark, test

            @test(mark="fast")
            def test_alpha() -> None:
                with assert_benchmark(name="work", median_below=1.0,
                        median_regression_below=0.5, rounds=1, warmup=0) as timing:
                    for _ in timing.rounds:
                        pass

            @test(mark="fast")
            def test_beta() -> None:
                with assert_benchmark(name="work", median_below=1.0,
                        median_regression_below=0.5, rounds=1, warmup=0) as timing:
                    for _ in timing.rounds:
                        pass
        """),
        encoding="utf-8",
    )
    initial = await _run(
        root, "test_perf.py", "--update-benchmark-baseline", "baseline.json"
    )
    assert_eq(initial.returncode, 0)
    await asyncio.to_thread(
        benchmark_file.write_text,
        "from snektest import test\n@test()\ndef test_alpha() -> None:\n    pass\n",
        encoding="utf-8",
    )

    completed = await _run(
        root,
        "test_perf.py",
        "-k",
        "alpha",
        "--update-benchmark-baseline",
        "baseline.json",
    )
    snapshot = json.loads(
        await asyncio.to_thread((root / "baseline.json").read_text, encoding="utf-8")
    )

    assert_eq(completed.returncode, 0)
    assert_eq(len(snapshot["benchmarks"]), 1)
    assert_eq(snapshot["benchmarks"][0]["identity"]["function"], "test_beta")


@cases(mark="slow")
async def test_marker_selection_is_global(mode: tuple[str, ...]) -> None:
    root = await _project()
    completed = await _run(
        root,
        "tests/auth/test_first.py::test_alpha[red]",
        "tests/test_second.py",
        "--mark",
        "slow",
        *mode,
    )
    assert_eq(completed.returncode, 0)
    assert_eq(
        [entry["name"] for entry in json.loads(completed.stdout)["tests"]],
        [f"{Path('tests/test_second.py')}::test_beta"],
    )


for _mode_id, _mode in _MODES:
    test_marker_selection_is_global.case(_mode_id, _mode)


@test(mark="slow")
async def test_keyword_root_precedes_collection_imports() -> None:
    root = await _project()
    module = root / "tests" / "auth" / "test_move.py"
    _ = await asyncio.to_thread(
        module.write_text,
        "import os\nfrom snektest import test\nos.chdir('tests')\n@test\ndef test_alpha(): pass\n",
        encoding="utf-8",
    )
    _ = await asyncio.to_thread((root / "tests" / "pyproject.toml").touch)
    completed = await _run(root, "tests", "-k", "tests", "--collect-only")
    assert_eq(completed.returncode, 0, msg=completed.stdout)
    assert_in("test_move.py::test_alpha", completed.stdout)
    assert_in("test_second.py::test_beta", completed.stdout)
