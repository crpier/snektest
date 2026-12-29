"""Release-artifact manifest, metadata, installation, and version tests."""

from __future__ import annotations

import email.parser
import json
import os
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path
from textwrap import dedent
lazy import re

from snektest import assert_eq, assert_in, assert_ne, assert_true, test
from testutils.fixtures import tmp_dir_fixture

_VERSION = "0.17.3.dev0"
_TIMEOUT_SECONDS = 60
_LIBRARY_SKILL = "snektest/.agents/skills/snektest/SKILL.md"
_REQUIRED_PROJECT_FILES = {
    ".gitignore",
    "CHANGELOG.md",
    "LICENSE",
    "README.md",
    "SECURITY.md",
    "pyproject.toml",
}
_REQUIRED_EXAMPLES = {
    "snektest/examples/__init__.py",
    "snektest/examples/async_tests.py",
    "snektest/examples/anyio_tests.py",
    "snektest/examples/basic_test.py",
    "snektest/examples/benchmark.py",
    "snektest/examples/fixtures.py",
    "snektest/examples/temporary.py",
    "snektest/temporary.py",
    "snektest/examples/graphql.py",
    "snektest/examples/log_capture.py",
    "snektest/examples/memory.py",
    "snektest/examples/outcomes.py",
    "snektest/examples/parametrize.py",
    "snektest/examples/schema.py",
    "snektest/examples/stateful.py",
    "snektest/examples/transactions.py",
    "snektest/examples/type_contracts.py",
}


def _run(command: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ)
    environment.pop("COVERAGE_PROCESS_START", None)
    return subprocess.run(
        command,
        cwd=cwd,
        capture_output=True,
        check=False,
        env=environment,
        text=True,
        timeout=_TIMEOUT_SECONDS,
    )


def _strip_sdist_root(members: list[str]) -> set[str]:
    roots = {member.split("/", maxsplit=1)[0] for member in members}
    assert_eq(len(roots), 1)
    root = next(iter(roots))
    return {
        member.removeprefix(f"{root}/")
        for member in members
        if member != root and not member.endswith("/")
    }


def _package_files(source: Path) -> set[str]:
    package = source / "snektest"
    return {
        path.relative_to(source).as_posix()
        for path in package.rglob("*")
        if path.is_file()
        and (path.suffix in {".py", ".pyi"} or path.name == "py.typed")
    } | {_LIBRARY_SKILL}


def _assert_install_smoke(artifact: Path, *, target: Path, cwd: Path) -> None:
    installed = _run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            sys.executable,
            "--target",
            str(target),
            "--no-deps",
            str(artifact),
        ],
        cwd=cwd,
    )
    assert_eq(installed.returncode, 0, msg=installed.stdout + installed.stderr)
    assert_eq((target / _LIBRARY_SKILL).read_bytes(), Path(_LIBRARY_SKILL).read_bytes())

    rejected = _run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            sys.executable,
            "--python-version",
            "3.14",
            "--target",
            str(target.with_name(f"{target.name}-python314")),
            "--no-deps",
            "--dry-run",
            str(artifact),
        ],
        cwd=cwd,
    )
    assert_ne(rejected.returncode, 0, msg=rejected.stdout + rejected.stderr)
    assert_in("does not satisfy Python>=3.15", rejected.stderr)

    script = (
        "import json, sys; "
        f"sys.path.insert(0, {str(target)!r}); "
        "import snektest; "
        "print(json.dumps({'version': snektest.__version__}))"
    )
    cli_script = (
        "import runpy, sys; "
        f"sys.path.insert(0, {str(target)!r}); "
        "sys.argv = ['snektest', '--version']; "
        "runpy.run_module('snektest', run_name='__main__')"
    )
    test_path = cwd / f"test_{target.name.replace('-', '_')}.py"
    test_path.write_text(
        "import asyncio, logging\n"
        "from collections.abc import Generator\n"
        "from hypothesis import Phase, event, example, note, settings, strategies as st, target\n"
        "from snektest import assert_eq, assert_group_members, capture_logs, cases, fixture, test, test_hypothesis\n"
        "from snektest.assertions import assert_raises_group\n"
        "@test(xfail='installed assertion rewriting')\n"
        "def test_statement() -> None:\n"
        "    assert {'id': 42} == {'id': 7}, 'installed comparison'\n"
        "@fixture(scope='run')\n"
        "def descriptor() -> Generator[int]:\n"
        "    yield 7\n"
        "@settings(max_examples=1, database=None, deadline=None)\n"
        "@test_hypothesis(st.just(7), st.data(), mark='medium')\n"
        "async def property_case(expected: int, data: st.DataObject) -> None:\n"
        "    await asyncio.sleep(0)\n"
        "    assert_eq(data.draw(st.integers(min_value=7, max_value=7)), expected)\n"
        "    event('installed example')\n"
        "    target(float(expected))\n"
        "    note('installed async context')\n"
        "    assert_eq(descriptor(), expected)\n"
        "    with capture_logs('installed.artifact') as logs:\n"
        "        logging.getLogger('installed.artifact').info('artifact capture')\n"
        "    assert_eq(logs.messages, ('artifact capture',))\n"
        "@example(suffix='!', raw='snek')\n"
        "@test_hypothesis(suffix=st.just('?'), raw=st.just('generated'), mark='medium')\n"
        "@settings(phases=[Phase.explicit], database=None, deadline=None)\n"
        "async def named_property(*, raw: str, suffix: str) -> None:\n"
        "    await asyncio.sleep(0)\n"
        "    assert_eq(raw + suffix, 'snek!')\n"
        "    print('installed explicit example')\n"
        "@cases\n"
        "def named_case(expected: int) -> None:\n"
        "    assert_eq(descriptor(), expected)\n"
        "named_case.case('seven', 7)\n"
        "@test\n"
        "def test_group_assertions() -> None:\n"
        "    inner = ExceptionGroup('fields', [ValueError('bad port')])\n"
        "    missing = KeyError('host')\n"
        "    outer = ExceptionGroup('request', [inner, missing])\n"
        "    with assert_raises_group(KeyError, ExceptionGroup) as caught:\n"
        "        raise outer\n"
        "    assert caught.exception is outer\n"
        "    assert caught.exceptions == (missing, inner)\n"
        "    assert assert_group_members(inner, ValueError) == inner.exceptions\n"
        "@test\n"
        "def test_missing_await() -> None:\n"
        "    async def allowed() -> bool:\n"
        "        return False\n"
        "    pending = allowed()\n"
        "    try:\n"
        "        assert pending\n"
        "    finally:\n"
        "        pending.close()\n"
        "@test\n"
        "def test_false_return() -> bool:\n"
        "    return False\n"
        "@test\n"
        "async def test_unretrieved_task() -> None:\n"
        "    async def deliver() -> None:\n"
        "        raise ValueError('installed delivery failure')\n"
        "    _ = asyncio.create_task(deliver(), name='installed-delivery', eager_start=True)\n"
    )
    property_script = (
        "import runpy, sys; "
        f"sys.path.insert(0, {str(target)!r}); "
        f"sys.argv = ['snektest', '--json-output', '--workers', '1', {str(test_path)!r}]; "
        "runpy.run_module('snektest', run_name='__main__')"
    )
    for mode in ("normal", "all"):
        arguments = [sys.executable, "-I", "-X", f"lazy_imports={mode}", "-c"]
        imported = _run([*arguments, script], cwd=cwd)
        assert_eq(imported.returncode, 0, msg=imported.stderr)
        assert_eq(json.loads(imported.stdout), {"version": _VERSION})
        invoked = _run([*arguments, cli_script], cwd=cwd)
        assert_eq(invoked.returncode, 0, msg=invoked.stderr)
        assert_eq(invoked.stdout, f"snektest {_VERSION}\n")
        executed = _run([*arguments, property_script], cwd=cwd)
        assert_eq(executed.returncode, 1, msg=executed.stdout + executed.stderr)
        result = json.loads(executed.stdout)
        assert_eq(result["passed"], 4)
        assert_eq(result["expected_failures"], 1)
        assert_eq(result["errors"], 3)
        errors = {
            entry["name"].partition("::")[2]: entry["exception"]
            for entry in result["tests"]
            if entry["status"] == "error"
        }
        missing_await = errors["test_missing_await"]
        assert_eq(missing_await["type"], "TypeError")
        assert_in("await it first", missing_await["message"])
        false_return = errors["test_false_return"]
        assert_eq(false_return["type"], "TypeError")
        assert_in("Tests must return None, got bool", false_return["message"])
        unretrieved = errors["test_unretrieved_task"]
        assert_eq(unretrieved["type"], "ValueError")
        assert_eq(unretrieved["message"], "installed delivery failure")
        assert_in(
            "Unretrieved exception in asyncio task installed-delivery",
            unretrieved["notes"],
        )
        assert_eq(
            [
                entry["captured_output"]
                for entry in result["tests"]
                if entry["name"].endswith("::named_property")
            ],
            ["installed explicit example\n"],
        )
        assert_in("::named_case[seven]", executed.stdout)
        assert_in("installed comparison", executed.stdout)
        assert_in("42 != 7", executed.stdout)


def _assert_standalone_cli_startup(artifact: Path, *, target: Path, cwd: Path) -> None:
    environment_root = target.with_name(f"{target.name}-venv")
    created = _run(
        ["uv", "venv", "--python", sys.executable, str(environment_root)], cwd=cwd
    )
    assert_eq(created.returncode, 0, msg=created.stdout + created.stderr)
    binary = environment_root / ("Scripts" if os.name == "nt" else "bin")
    python = binary / ("python.exe" if os.name == "nt" else "python")
    executable = binary / ("snektest.exe" if os.name == "nt" else "snektest")
    constraints = cwd / f"{target.name}-constraints.txt"
    exported = _run(
        [
            "uv",
            "export",
            "--locked",
            "--no-dev",
            "--extra",
            "anyio",
            "--extra",
            "trio",
            "--extra",
            "typing",
            "--no-emit-project",
            "--no-hashes",
            "--output-file",
            str(constraints),
        ],
        cwd=Path.cwd(),
    )
    assert_eq(exported.returncode, 0, msg=exported.stderr)
    installed = _run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            str(python),
            "--constraints",
            str(constraints),
            str(artifact),
        ],
        cwd=cwd,
    )
    assert_eq(installed.returncode, 0, msg=installed.stdout + installed.stderr)
    consumer = cwd / f"test_{target.name.replace('-', '_')}_startup.py"
    consumer.write_text(
        "import sys\n"
        "from snektest import assert_eq, test\n"
        "assert_eq(sys.flags.context_aware_warnings, 1)\n"
        "@test(mark='fast')\n"
        "def startup_policy() -> None:\n"
        "    assert_eq(sys.flags.context_aware_warnings, 1)\n"
    )
    environment = dict(os.environ)
    environment.pop("COVERAGE_PROCESS_START", None)
    environment.pop("PYTHON_CONTEXT_AWARE_WARNINGS", None)
    environment["XDG_CACHE_HOME"] = str(cwd / f"{target.name}-cli-cache")
    _assert_installed_guidance(executable=executable, cwd=cwd, environment=environment)

    for index, entry in enumerate(
        ([str(executable)], [str(python), "-I", "-m", "snektest"])
    ):
        for workers in ([], ["--workers", "1"]):
            events = cwd / f"{target.name}-progress-{index}-{len(workers)}.jsonl"
            executed = subprocess.run(
                [
                    *entry,
                    "--json-output",
                    "--progress-output",
                    str(events),
                    *workers,
                    str(consumer),
                ],
                cwd=cwd,
                env=environment,
                capture_output=True,
                check=False,
                text=True,
                timeout=_TIMEOUT_SECONDS,
            )
            assert_eq(executed.returncode, 0, msg=executed.stdout + executed.stderr)
            assert_eq(json.loads(executed.stdout)["passed"], 1)
            records = [json.loads(line) for line in events.read_text().splitlines()]
            assert_eq(records[0]["event"], "run_started")
            assert_eq(records[-1]["event"], "run_finished")
            assert_eq(records[-1]["status"], "completed")
            assert_eq(
                [
                    record["ordinal"]
                    for record in records
                    if record["event"] == "test_started"
                ],
                [0],
            )

    if os.name != "nt":
        consumer.write_text(
            "import signal, subprocess, sys\n"
            "from snektest import assert_eq, test\n"
            "@test(mark='slow')\n"
            "def inherited_signals() -> None:\n"
            "    for sig in (signal.SIGINT, signal.SIGQUIT, signal.SIGHUP):\n"
            "        assert_eq(signal.getsignal(sig), signal.SIG_IGN)\n"
            "    signal.raise_signal(signal.SIGINT)\n"
            "    child = subprocess.run([sys.executable, '-c', "
            "'import signal; signal.raise_signal(signal.SIGINT); print(42)'], "
            "capture_output=True, text=True, check=False, timeout=5)\n"
            "    assert_eq(child.returncode, 0, msg=child.stderr)\n"
            "    assert_eq(child.stdout.strip(), '42')\n"
        )
        launcher = (
            "import os, signal, sys; "
            "[signal.signal(sig, signal.SIG_IGN) for sig in "
            "(signal.SIGINT, signal.SIGQUIT, signal.SIGHUP)]; "
            "os.execv(sys.argv[1], sys.argv[1:])"
        )
        for entry in ([str(executable)], [str(python), "-I", "-m", "snektest"]):
            for workers in ([], ["--workers", "1"]):
                executed = subprocess.run(
                    [
                        str(python),
                        "-c",
                        launcher,
                        *entry,
                        "--json-output",
                        *workers,
                        str(consumer),
                    ],
                    cwd=cwd,
                    env=environment,
                    capture_output=True,
                    check=False,
                    text=True,
                    timeout=_TIMEOUT_SECONDS,
                )
                assert_eq(executed.returncode, 0, msg=executed.stdout + executed.stderr)
                assert_eq(json.loads(executed.stdout)["passed"], 1)
                assert_eq(executed.stderr, "")

    consumer.write_text(
        "from snektest import assert_eq, cases\n"
        "@cases\n"
        "def test_price(amount: int) -> None:\n"
        "    assert_eq(amount, 7)\n"
        "test_price.case('good row', 7)\n"
        "test_price.case('bad row', 3)\n",
        encoding="utf-8",
    )
    selected = f"{consumer}::test_price[bad row]"
    for command, code, kind in (
        ([str(executable), "--json-output", selected], 1, "test_run"),
        (
            [
                str(python),
                "-I",
                "-m",
                "snektest",
                "--json-output",
                "--failed",
                "--collect-only",
            ],
            0,
            "collection",
        ),
    ):
        executed = subprocess.run(
            command,
            cwd=cwd,
            env=environment,
            capture_output=True,
            check=False,
            text=True,
            timeout=_TIMEOUT_SECONDS,
        )
        assert_eq(executed.returncode, code, msg=executed.stdout + executed.stderr)
        document = json.loads(executed.stdout)
        assert_eq((document["schema_version"], document["kind"]), (1, kind))
        assert_eq(
            [entry["name"].partition("::")[2] for entry in document["tests"]],
            ["test_price[bad row]"],
        )

    _assert_ordered_cli(
        executable=executable, consumer=consumer, environment=environment
    )
    _assert_programmatic_runner(python=python, project=cwd / f"{target.name}-embedded")
    _assert_optional_anyio(artifact, python=python, constraints=constraints, cwd=cwd)
    _assert_optional_trio(artifact, python=python, constraints=constraints, cwd=cwd)


def _assert_ordered_cli(
    *, executable: Path, consumer: Path, environment: dict[str, str]
) -> None:
    bad_row = f"{consumer.name}::test_price[bad row]"
    good_row = f"{consumer.name}::test_price[good row]"
    for flags, code, expected in (
        (["--reverse", "--collect-only"], 0, [bad_row, good_row]),
        (
            ["--shuffle", "1", "--verbose"],
            1,
            [f"{bad_row} ... FAIL", f"{good_row} ... OK"],
        ),
    ):
        ordered = subprocess.run(
            [str(executable), "--no-cache", *flags, consumer.name],
            cwd=consumer.parent,
            env=environment,
            capture_output=True,
            check=False,
            text=True,
            timeout=_TIMEOUT_SECONDS,
        )
        assert_eq(ordered.returncode, code, msg=ordered.stdout + ordered.stderr)
        lines = ordered.stdout.splitlines()
        assert_eq(
            [
                line.partition(" (")[0]
                for line in lines
                if line.startswith(f"{consumer.name}::")
            ],
            expected,
        )
        if code == 1:
            assert_in(
                f"Replay order: snektest --no-cache --shuffle 1 --verbose {consumer.name}",
                lines,
            )


def _assert_installed_guidance(
    *, executable: Path, cwd: Path, environment: dict[str, str]
) -> None:
    guides: list[str] = []
    for args, marker in (
        (["--agent-docs"], "# Snektest quick start"),
        (["--agent-docs", "cases"], "parametrize"),
        (["--agent-docs", "stateful"], "--example stateful"),
        (["--examples"], "Bundled snektest examples:"),
    ):
        guide = subprocess.run(
            [str(executable), *args],
            cwd=cwd,
            env={**environment, "PYTHONIOENCODING": "utf-8"},
            capture_output=True,
            check=False,
            encoding="utf-8",
            timeout=_TIMEOUT_SECONDS,
        )
        assert_eq(guide.returncode, 0, msg=guide.stdout + guide.stderr)
        assert_in(marker, guide.stdout)
        guides.append(guide.stdout)
    quick_start, cases_guide, stateful_guide, examples = guides
    assert_ne(quick_start, cases_guide)
    assert_in("st.permutations(actions)", stateful_guide)
    _assert_library_skill_contract(quick_start, examples)

    printed = subprocess.run(
        [str(executable), "--example", "transactions"],
        cwd=cwd,
        env=environment,
        capture_output=True,
        check=False,
        text=True,
        timeout=_TIMEOUT_SECONDS,
    )
    assert_eq(printed.returncode, 0, msg=printed.stdout + printed.stderr)
    consumer = cwd / "test_transactions.py"
    _ = consumer.write_text(printed.stdout, encoding="utf-8")
    selector = f"{consumer.name}::test_share_transaction"
    listing = subprocess.run(
        [str(executable), "--collect-only", "-v", selector],
        cwd=cwd,
        env=environment,
        capture_output=True,
        check=False,
        text=True,
        timeout=_TIMEOUT_SECONDS,
    )
    assert_eq(listing.returncode, 0, msg=listing.stdout + listing.stderr)
    assert_in(selector, listing.stdout.splitlines())
    assert_in(f"  Test: {consumer.name}:", listing.stdout)
    assert_in(f"    database_path (function)  {consumer.name}:", listing.stdout)
    assert_in("1 test collected", listing.stdout.splitlines())

    executed = subprocess.run(
        [
            str(executable),
            "--json-output",
            "--no-cache",
            "--workers",
            "1",
            str(consumer),
        ],
        cwd=cwd,
        env=environment,
        capture_output=True,
        check=False,
        text=True,
        timeout=_TIMEOUT_SECONDS,
    )
    assert_eq(executed.returncode, 0, msg=executed.stdout + executed.stderr)
    assert_eq(json.loads(executed.stdout)["passed"], 2)
    _assert_installed_stateful(executable=executable, cwd=cwd, environment=environment)


def _assert_installed_stateful(
    *, executable: Path, cwd: Path, environment: dict[str, str]
) -> None:
    def cli(*args: str) -> str:
        result = subprocess.run(
            [str(executable), "--no-cache", *args],
            cwd=cwd,
            env=environment,
            capture_output=True,
            check=False,
            encoding="utf-8",
            timeout=_TIMEOUT_SECONDS,
        )
        assert_eq(result.returncode, 0, msg=result.stdout + result.stderr)
        return result.stdout

    consumer = cwd / "test_stateful.py"
    _ = consumer.write_text(cli("--example", "stateful"), encoding="utf-8")
    selectors = [
        f"{consumer.name}::test_publication_order",
        f"{consumer.name}::test_replica_converges",
        f"{consumer.name}::test_stale_delivery",
    ]
    output = ("--json-output", "--backend", "asyncio")
    collected = json.loads(cli(*output, "--collect-only", consumer.name))
    assert_eq([row["name"] for row in collected["tests"]], selectors)
    executed = json.loads(cli(*output, "--workers", "1", *selectors))
    assert_eq([row["name"] for row in executed["tests"]], selectors)
    assert_eq(executed["passed"], len(selectors))


def _assert_library_skill_contract(quick_start: str, example_listing: str) -> None:
    lines = Path(_LIBRARY_SKILL).read_text(encoding="utf-8").splitlines()
    assert_eq(lines[0], "---")
    end = lines.index("---", 1)
    frontmatter = lines[1:end]
    assert_in("name: snektest", frontmatter)
    assert_true(
        any(
            line.startswith("description:")
            and line.removeprefix("description:").strip()
            for line in frontmatter
        )
    )
    body = "\n".join(lines[end + 1 :])
    topics = re.findall(r"`--agent-docs ([a-z][a-z-]*)`", body)
    examples = re.findall(r"`--example ([a-z][a-z-]*)`", body)
    assert_ne(topics, [])
    assert_ne(examples, [])
    for topic in topics:
        assert_in(f"- `{topic}`:", quick_start)
    available_examples = re.findall(
        r"^  ([a-z][a-z-]*) +snektest --example ", example_listing, re.MULTILINE
    )
    for example in examples:
        assert_in(example, available_examples)


def _assert_programmatic_runner(*, python: Path, project: Path) -> None:
    """Use each installed archive as a library, not through its CLI entry point."""
    project.mkdir()
    (project / "pyproject.toml").write_text(
        "[tool.snektest]\nunknown_option = true\n", encoding="utf-8"
    )
    (project / "test_consumer.py").write_text(
        dedent("""
            from snektest import assert_eq, cases

            print("imported installed consumer")

            @cases(mark="fast")
            def check(value: int) -> None:
                assert_eq(value, 7, msg="installed runner failure")

            check.case("passing", 7)
            check.case("broken::row", 8)
        """),
        encoding="utf-8",
    )
    driver = project / "embedded.py"
    driver.write_text(
        dedent("""
            import asyncio
            from pathlib import Path

            from snektest import (
                CollectedTest, CollectionResult, ExceptionDiagnostic, RunResult, TestResult,
                assert_eq, assert_is_none, assert_isinstance, collect, run,
            )

            async def main() -> None:
                path = Path("test_consumer.py")
                snapshot = assert_isinstance(await collect(path, mark="fast"), CollectionResult)
                passing, failing = snapshot.selectors
                assert_eq(passing, f"{path.absolute()}::check[passing]")
                assert_eq(failing, f"{path.absolute()}::check[broken::row]")
                assert_eq(snapshot.output, "imported installed consumer\\n")
                row = assert_isinstance(snapshot.tests[1], CollectedTest)
                assert_eq((row.path, row.case_id, row.ordinal), (path.resolve(), "broken::row", 1))

                for workers in (None, 1):
                    result = assert_isinstance(await run((passing, failing, failing), workers=workers), RunResult)
                    assert_eq(result.collection_output, snapshot.output)
                    assert_eq((result.passed, result.failed, result.exit_code), (1, 2, 1))
                    assert_eq(result.rerun_selectors, (failing, failing))
                    succeeded, failed, repeated = result.test_results
                    _ = assert_isinstance(failed, TestResult)
                    assert_eq((succeeded.selector, failed.selector, repeated.selector), (passing, failing, failing))
                    assert_is_none(succeeded.exception)
                    diagnostic = assert_isinstance(failed.exception, ExceptionDiagnostic)
                    assert_eq(diagnostic.message, "installed runner failure")

            if __name__ == "__main__":
                asyncio.run(main())
        """),
        encoding="utf-8",
    )
    for mode in ("normal", "all"):
        executed = _run(
            [str(python), "-I", "-X", f"lazy_imports={mode}", str(driver)], cwd=project
        )
        assert_eq(executed.returncode, 0, msg=executed.stdout + executed.stderr)
        assert_eq((executed.stdout, executed.stderr), ("", ""))


def _assert_optional_anyio(
    artifact: Path, *, python: Path, constraints: Path, cwd: Path
) -> None:
    """Exercise the extra independently, after the core-only installation checks."""
    absent = _run(
        [
            str(python),
            "-I",
            "-c",
            (
                "from importlib.util import find_spec; "
                "from snektest import assert_is_none; assert_is_none(find_spec('anyio'))"
            ),
        ],
        cwd=cwd,
    )
    assert_eq(absent.returncode, 0, msg=absent.stdout + absent.stderr)
    installed = _run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            str(python),
            "--constraints",
            str(constraints),
            f"{artifact}[anyio]",
        ],
        cwd=cwd,
    )
    assert_eq(installed.returncode, 0, msg=installed.stdout + installed.stderr)
    consumer = cwd / f"test_{python.parent.parent.name.replace('-', '_')}_anyio.py"
    consumer.write_text(
        "import asyncio\n"
        "import anyio\n"
        "import snektest\n"
        "from collections.abc import AsyncGenerator\n"
        "from anyio.to_thread import run_sync\n"
        "from snektest import assert_eq, assert_in, assert_is, fixture, test\n"
        "assert_in('site-packages', snektest.__file__ or '')\n"
        "@fixture\n"
        "async def resource() -> AsyncGenerator[int]:\n"
        "    owner = asyncio.current_task()\n"
        "    async with anyio.create_task_group() as group:\n"
        "        group.start_soon(anyio.sleep_forever)\n"
        "        try:\n"
        "            yield await run_sync(lambda: 42)\n"
        "        finally:\n"
        "            assert_is(asyncio.current_task(), owner)\n"
        "            group.cancel_scope.cancel()\n"
        "@test(mark='medium')\n"
        "async def offload() -> None:\n"
        "    assert_eq(await resource(), 42)\n"
    )
    for mode in ("normal", "all"):
        for arguments in ([], ["--workers", "1"]):
            executed = _run(
                [
                    str(python),
                    "-I",
                    "-X",
                    f"lazy_imports={mode}",
                    "-m",
                    "snektest",
                    "--json-output",
                    *arguments,
                    str(consumer),
                ],
                cwd=cwd,
            )
            assert_eq(executed.returncode, 0, msg=executed.stdout + executed.stderr)
            assert_eq(json.loads(executed.stdout)["passed"], 1)


def _assert_optional_trio(
    artifact: Path, *, python: Path, constraints: Path, cwd: Path
) -> None:
    """Reject unavailable engines, then exercise native tasks and ty in each archive."""
    absent = _run(
        [
            str(python),
            "-I",
            "-c",
            "from importlib.util import find_spec; from snektest import assert_is_none; assert_is_none(find_spec('trio'))",
        ],
        cwd=cwd,
    )
    assert_eq(absent.returncode, 0, msg=absent.stdout + absent.stderr)
    consumer = cwd / f"test_{python.parent.parent.name.replace('-', '_')}_trio.py"
    imported = consumer.with_suffix(".imported")
    consumer.write_text(
        "from pathlib import Path\n"
        f"_ = Path({str(imported)!r}).write_text('imported')\n"
        "import asyncio, trio\n"
        "from collections.abc import AsyncGenerator\n"
        "from snektest import assert_eq, assert_raises, fixture, test\n"
        "@fixture(scope='run')\n"
        "async def resource() -> AsyncGenerator[int]:\n"
        "    owner = trio.lowlevel.current_task()\n"
        "    with trio.CancelScope():\n"
        "        yield await trio.to_thread.run_sync(lambda: 42)\n"
        "        assert_eq(trio.lowlevel.current_task(), owner)\n"
        "@test(mark='medium')\n"
        "async def native() -> None:\n"
        "    assert_eq(await resource(), 42)\n"
        "    with assert_raises(RuntimeError):\n"
        "        _ = asyncio.get_running_loop()\n"
        "    await trio.sleep(0)\n"
        "from hypothesis import event, note, settings, strategies as st, target\n"
        "from snektest import test_hypothesis\n"
        "@settings(max_examples=2, deadline=None, database=None)\n"
        "@test_hypothesis(st.data(), mark='medium')\n"
        "async def controls(data: st.DataObject) -> None:\n"
        "    await trio.sleep(0)\n"
        "    assert_eq(data.draw(st.integers(min_value=7, max_value=7)), 7)\n"
        "    event('installed native example')\n"
        "    target(7.0)\n"
        "    note('installed native context')\n"
    )
    unavailable = _run(
        [
            str(python),
            "-I",
            "-m",
            "snektest",
            "--backend",
            "trio",
            "--json-output",
            str(consumer),
        ],
        cwd=cwd,
    )
    assert_eq(unavailable.returncode, 2, msg=unavailable.stdout + unavailable.stderr)
    assert_in(
        "optional Trio dependency", json.loads(unavailable.stdout)["error"]["message"]
    )
    assert_eq(imported.exists(), False)
    installed = _run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            str(python),
            "--constraints",
            str(constraints),
            f"{artifact}[trio]",
        ],
        cwd=cwd,
    )
    assert_eq(installed.returncode, 0, msg=installed.stdout + installed.stderr)
    for mode in ("normal", "all"):
        for workers in ([], ["--workers", "1"]):
            executed = _run(
                [
                    str(python),
                    "-I",
                    "-X",
                    f"lazy_imports={mode}",
                    "-m",
                    "snektest",
                    "--backend",
                    "trio",
                    "--json-output",
                    *workers,
                    str(consumer),
                ],
                cwd=cwd,
            )
            assert_eq(executed.returncode, 0, msg=executed.stdout + executed.stderr)
            assert_eq(json.loads(executed.stdout)["passed"], 2)
            assert_eq(executed.stderr, "")
    installed = _run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            str(python),
            "--constraints",
            str(constraints),
            f"{artifact}[typing]",
        ],
        cwd=cwd,
    )
    assert_eq(installed.returncode, 0, msg=installed.stdout + installed.stderr)
    with consumer.open("a") as stream:
        _ = stream.write(
            "from typing import assert_type\n"
            "from snektest import assert_type_error, test_typing\n"
            "@test_typing\n"
            "def static(number: int) -> None:\n"
            "    assert_type(number + 1, int)\n"
            "    with assert_type_error('invalid-argument-type'):\n"
            "        len(number)\n"
        )
    for workers in ([], ["--workers", "1"]):
        executed = _run(
            [
                str(python),
                "-I",
                "-m",
                "snektest",
                "--backend",
                "trio",
                "--json-output",
                *workers,
                str(consumer),
            ],
            cwd=cwd,
        )
        assert_eq(executed.returncode, 0, msg=executed.stdout + executed.stderr)
        assert_eq(json.loads(executed.stdout)["passed"], 3)
        assert_eq(executed.stderr, "")


def _assert_wheel_manifest_and_metadata(
    wheel: Path, expected_package_files: set[str]
) -> None:
    with zipfile.ZipFile(wheel) as archive:
        wheel_members = set(archive.namelist())
        metadata_path = next(
            member for member in wheel_members if member.endswith(".dist-info/METADATA")
        )
        metadata_text = archive.read(metadata_path).decode()
    assert_true(wheel_members >= _REQUIRED_EXAMPLES)
    assert_true("snektest/py.typed" in wheel_members)
    assert_eq(
        {member for member in wheel_members if member.startswith("snektest/")},
        expected_package_files,
    )
    assert_true(
        any(member.endswith(".dist-info/licenses/LICENSE") for member in wheel_members)
    )
    assert_true(
        all(
            member.startswith("snektest/") or ".dist-info/" in member
            for member in wheel_members
        )
    )

    metadata = email.parser.Parser().parsestr(metadata_text)
    assert_eq(metadata["Name"], "snektest")
    assert_eq(metadata["Version"], _VERSION)
    assert_eq(
        metadata["Summary"],
        "An async-native, type-safe Python testing framework",
    )
    assert_eq(metadata["Author"], None)
    assert_eq(metadata["Author-email"], "crpier42@gmail.com")
    assert_eq(metadata["License-Expression"], "MIT")
    assert_eq(metadata["Requires-Python"], ">=3.15")
    assert_in("anyio", metadata.get_all("Provides-Extra"))
    assert_in("trio", metadata.get_all("Provides-Extra"))
    project_urls = metadata.get_all("Project-URL")
    assert_in("Documentation, https://crpier.github.io/snektest/", project_urls)
    assert_in("Repository, https://github.com/crpier/snektest", project_urls)
    assert_in("Issues, https://github.com/crpier/snektest/issues", project_urls)
    classifiers = metadata.get_all("Classifier")
    for classifier in (
        "Operating System :: MacOS",
        "Operating System :: Microsoft :: Windows",
        "Operating System :: POSIX :: Linux",
        "Programming Language :: Python :: 3.15",
        "Programming Language :: Python :: Implementation :: CPython",
    ):
        assert_in(classifier, classifiers)
    assert_in("# snektest", metadata.get_payload())


def _assert_sdist_manifest(sdist: Path, expected_package_files: set[str]) -> None:
    with tarfile.open(sdist, mode="r:gz") as archive:
        sdist_members = _strip_sdist_root(archive.getnames())
    assert_true(sdist_members >= _REQUIRED_PROJECT_FILES)
    assert_true(sdist_members >= _REQUIRED_EXAMPLES)
    assert_true("snektest/py.typed" in sdist_members)
    assert_eq(
        {member for member in sdist_members if member.startswith("snektest/")},
        expected_package_files,
    )
    assert_true(
        all(
            member in _REQUIRED_PROJECT_FILES
            or member == "PKG-INFO"
            or member.startswith("snektest/")
            for member in sdist_members
        )
    )
    assert_true(all(".claude" not in member for member in sdist_members))
    assert_true(all("test_test.py" not in member for member in sdist_members))
    assert_true(all("reports/" not in member for member in sdist_members))


@test(mark="slow")
def test_wheel_and_sdist_are_intentional_and_independently_installable() -> None:
    tmp_dir = tmp_dir_fixture()
    source = Path.cwd()
    project = tmp_dir / "project"
    project.mkdir()
    for project_file in _REQUIRED_PROJECT_FILES:
        _ = shutil.copy2(source / project_file, project / project_file)
    _ = shutil.copytree(source / "snektest", project / "snektest")
    (project / ".claude").mkdir()
    (project / ".claude" / "settings.local.json").write_text("{}")
    (project / "test_scratch.py").write_text("SECRET = True\n")
    (project / "snektest" / "workstation-secret.txt").write_text("secret\n")
    (project / _LIBRARY_SKILL).with_name("draft.md").write_text("not a skill\n")
    expected_package_files = _package_files(source)

    distribution_dir = tmp_dir / "dist"
    built = _run(
        ["uv", "build", "--wheel", "--sdist", "--out-dir", str(distribution_dir)],
        cwd=project,
    )
    assert_eq(built.returncode, 0, msg=built.stdout + built.stderr)

    wheels = list(distribution_dir.glob("*.whl"))
    sdists = list(distribution_dir.glob("*.tar.gz"))
    assert_eq(len(wheels), 1)
    assert_eq(len(sdists), 1)
    wheel = wheels[0]
    sdist = sdists[0]
    assert_in(_VERSION, wheel.name)
    assert_in(_VERSION, sdist.name)

    _assert_wheel_manifest_and_metadata(wheel, expected_package_files)
    _assert_sdist_manifest(sdist, expected_package_files)
    _assert_install_smoke(wheel, target=tmp_dir / "wheel-install", cwd=tmp_dir)
    _assert_install_smoke(sdist, target=tmp_dir / "sdist-install", cwd=tmp_dir)
    _assert_standalone_cli_startup(wheel, target=tmp_dir / "wheel-cli", cwd=tmp_dir)
    _assert_standalone_cli_startup(sdist, target=tmp_dir / "sdist-cli", cwd=tmp_dir)
