"""Generate synthetic suites with matched bodies, case IDs and fixture scopes."""

lazy import sys
lazy from dataclasses import dataclass
lazy from pathlib import Path
lazy from typing import Literal

type Runner = Literal["snektest", "pytest"]
type LoopScope = Literal["session", "function"]

RUNNERS: tuple[Runner, ...] = ("snektest", "pytest")
ONE_ROW = "test_rows.py::test_rows[row-05000]"


@dataclass(frozen=True)
class Workload:
    """One group of comparable fresh-process measurements."""

    name: str
    suite: str
    count: int
    target: str = "."
    collect: bool = False
    asyncio: bool = False
    function_control: bool = False


WORKLOADS = (
    Workload("single-sync", "single", 1),
    Workload("functions-1k", "functions", 1_000),
    Workload("rows-1k", "rows-1k", 1_000),
    Workload("rows-10k", "rows-10k", 10_000),
    Workload("collect-functions-1k", "functions", 1_000, collect=True),
    Workload("collect-rows-10k", "rows-10k", 10_000, collect=True),
    Workload("select-row-10k", "rows-10k", 1, target=ONE_ROW),
    Workload("async-1k", "async", 1_000, asyncio=True),
    Workload(
        "async-fixture-1k", "async-fixture", 1_000, asyncio=True, function_control=True
    ),
)


@dataclass(frozen=True)
class Cell:
    """CLI invocation for one framework and loop policy."""

    workload: Workload
    name: str
    cwd: Path
    command: list[str]


def runner_command(runner: Runner, *, loop: LoopScope | None = None) -> list[str]:
    command = [sys.executable, "-m", runner]
    if runner == "pytest":
        command.extend(("-q", "--color=no"))
        if loop is not None:
            command.extend(
                (
                    "-p",
                    "pytest_asyncio.plugin",
                    "--asyncio-mode=auto",
                    "-o",
                    f"asyncio_default_fixture_loop_scope={loop}",
                    "-o",
                    f"asyncio_default_test_loop_scope={loop}",
                )
            )
    return command


def cells(workload: Workload, root: Path) -> list[Cell]:
    policies: list[tuple[Runner, str, LoopScope | None]] = [
        ("snektest", "snektest", None),
        ("pytest", "pytest", "session" if workload.asyncio else None),
    ]
    if workload.function_control:
        policies.append(("pytest", "pytest-function-loop", "function"))
    result = []
    for runner, label, loop in policies:
        command = runner_command(runner, loop=loop)
        if workload.collect:
            command.append("--collect-only")
        command.append(workload.target)
        result.append(Cell(workload, label, root / runner / workload.suite, command))
    return result


def _tiny_tests(path: Path, names: list[str], runner: Runner) -> None:
    snektest = runner == "snektest"
    prefix = "lazy from snektest import test\n\n\n" if snektest else ""
    decorator = "@test\n" if snektest else ""
    body = "    value = 41\n    assert value + 1 == 42\n"
    tests = [f"{decorator}def {name}() -> None:\n{body}" for name in names]
    path.write_text(prefix + "\n\n".join(tests), encoding="utf-8")


def _rows(*, snektest: bool, suite: str, count: int) -> str:
    asynchronous = suite.startswith("async")
    fixture = suite == "async-fixture"
    imports = ["lazy import asyncio"] if asynchronous else []
    if fixture:
        imports.append("lazy from collections.abc import AsyncGenerator")
    if snektest:
        imports.append(
            "lazy from snektest import cases" + (", fixture" if fixture else "")
        )
    else:
        imports.append("lazy import pytest")
        if fixture:
            imports.append("lazy import pytest_asyncio")

    setup = ""
    body = ""
    params = "value: int"
    if fixture:
        decorator = "@fixture" if snektest else "@pytest_asyncio.fixture"
        setup = f"""{decorator}
async def resource() -> AsyncGenerator[int]:
    await asyncio.sleep(0)
    try:
        yield 17
    finally:
        await asyncio.sleep(0)


"""
        if not snektest:
            params += ", resource: int"
        value = "await resource()" if snektest else "resource"
        body = f"    resource_value = {value}\n    assert resource_value == 17\n"
    elif asynchronous:
        body = "    await asyncio.sleep(0)\n"

    kind = "async def" if asynchronous else "def"
    row_ids = 'f"row-{i:05d}"'
    if snektest:
        declare = "@cases"
        register = f"\n\nfor i in range({count}):\n    test_rows.case({row_ids}, i)\n"
    else:
        declare = (
            f'@pytest.mark.parametrize("value", range({count}), '
            f"ids=[{row_ids} for i in range({count})])"
        )
        register = ""
    header = "\n".join(imports)
    return (
        f"{header}\n\n\n{setup}{declare}\n{kind} test_rows({params}) -> None:\n"
        f"{body}    assert value + 1 > value\n{register}"
    )


def generate(root: Path, suites: set[str]) -> None:
    for runner in RUNNERS:
        for suite in sorted(suites):
            folder = root / runner / suite
            folder.mkdir(parents=True)
            if suite == "single":
                _tiny_tests(folder / "test_single.py", ["test_tiny"], runner)
            elif suite == "functions":
                for file_no in range(20):
                    names = [
                        f"test_tiny_{i:04d}"
                        for i in range(file_no * 50, (file_no + 1) * 50)
                    ]
                    _tiny_tests(folder / f"test_tiny_{file_no:02d}.py", names, runner)
            else:
                count = 10_000 if suite == "rows-10k" else 1_000
                source = _rows(snektest=runner == "snektest", suite=suite, count=count)
                (folder / "test_rows.py").write_text(source, encoding="utf-8")
