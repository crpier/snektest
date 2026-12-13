"""Verbose collection navigation through the real consumer CLI."""

lazy import json
lazy import os
lazy import subprocess
lazy import sys
lazy from pathlib import Path
lazy from textwrap import dedent

lazy from snektest import assert_eq, assert_in, cases, skip, temporary_directory, test


def _collect(project: Path, *args: str, exit_code: int = 0) -> str:
    result = subprocess.run(
        [sys.executable, "-m", "snektest", "--collect-only", *args],
        cwd=project,
        env={**os.environ, "XDG_CACHE_HOME": str(project / ".cache")},
        capture_output=True,
        check=False,
        text=True,
        timeout=15,
    )
    assert_eq(result.returncode, exit_code, msg=result.stdout + result.stderr)
    if exit_code:
        return result.stdout + result.stderr
    assert_eq(result.stderr, "")
    return result.stdout


def _site(path: Path, line: str) -> str:
    number = path.read_text(encoding="utf-8").splitlines().index(line) + 1
    return f"{path.name}:{number}"


@test(mark="slow")
def test_verbose_listing_adds_static_navigation_without_running_user_code() -> None:
    project = temporary_directory()
    resources = project / "resources.py"
    _ = resources.write_text(
        dedent("""
            from collections.abc import Generator
            from pathlib import Path
            from snektest import fixture

            class Value:
                def __getattribute__(self, name: str) -> object:
                    Path("value-attribute.ran").touch()
                    return object.__getattribute__(self, name)

                def __repr__(self) -> str:
                    Path("value-repr.ran").touch()
                    return "private row value"

                __str__ = __repr__

                def __bool__(self) -> bool:
                    Path("value-bool.ran").touch()
                    return False

            def __getattr__(name: str) -> object:
                if name == "missing":
                    Path("attribute-hook.ran").touch()
                raise AttributeError(name)

            @fixture(scope="run")
            def shared() -> Generator[int]:
                Path("run-setup.ran").touch()
                yield 7

            @fixture(scope="session")
            def cached() -> Generator[int]:
                Path("session-setup.ran").touch()
                yield shared()

            @fixture
            def prepare() -> Generator[int]:
                Path("function-setup.ran").touch()
                yield cached()
        """).lstrip(),
        encoding="utf-8",
    )
    consumer = project / "test_navigation.py"
    _ = consumer.write_text(
        dedent("""
            from pathlib import Path
            from snektest import cases, test
            from . import resources

            print("imported navigation")

            @cases(mark="fast", mutex="db", xfail="known bug")
            def check(value: resources.Value) -> None:
                Path("body.ran").touch()
                if value:
                    resources.prepare()
                resources.missing

            for name in ("tiny", "tiny extra"):
                check.case(name, resources.Value())

            @test(mark="slow")
            def other() -> None:
                Path("other-body.ran").touch()
        """).lstrip(),
        encoding="utf-8",
    )
    tiny = f"{consumer.name}::check[tiny]"
    extra = f"{consumer.name}::check[tiny extra]"
    other = f"{consumer.name}::other"
    assert_eq(
        _collect(project, consumer.name).splitlines(),
        [tiny, extra, other, "3 tests collected"],
    )
    labels = "  mark=fast  mutex=db  xfail"
    row_site = f"  Case: {_site(consumer, '    check.case(name, resources.Value())')}"
    declaration = _site(consumer, '@cases(mark="fast", mutex="db", xfail="known bug")')
    cached = _site(resources, '@fixture(scope="session")')
    shared = _site(resources, '@fixture(scope="run")')
    navigation = [
        f"  Test: {declaration}",
        row_site,
        labels,
        "  Fixture references (static):",
        f"    prepare (function)  {_site(resources, '@fixture')}",
        f"    cached (session)  {cached}  via prepare",
        f"    shared (run)  {shared}  via cached",
    ]
    assert_eq(
        _collect(project, "-v", consumer.name).splitlines(),
        [
            tiny,
            *navigation,
            extra,
            row_site,
            labels,
            other,
            f"  Test: {_site(consumer, '@test(mark="slow")')}",
            "  mark=slow",
            "3 tests collected",
        ],
    )
    document = json.loads(_collect(project, "--json-output", consumer.name))
    assert_eq(
        json.loads(_collect(project, "-v", "--json-output", consumer.name)), document
    )
    assert_eq((document["schema_version"], document["kind"]), (1, "collection"))
    assert_eq(document["collection_output"], "imported navigation\n")
    assert_eq(
        document["tests"],
        [
            {"name": tiny, "markers": ["fast"]},
            {"name": extra, "markers": ["fast"]},
            {"name": other, "markers": ["slow"]},
        ],
    )

    assert_eq(
        _collect(project, "--verbose", tiny).splitlines(),
        [tiny, *navigation, "1 test collected"],
    )
    missing = f"{consumer.name}::check[tin]"
    assert_in(
        "No parameterized case `tin`",
        _collect(project, "-v", "--allow-empty", missing, exit_code=2),
    )
    assert_eq(list(project.glob("*.ran")), [])


@cases(mark="slow")
def test_verbose_listing_preserves_aliased_and_repeated_selectors(
    *, symlink: bool
) -> None:
    project = temporary_directory()
    consumer = project / "test_target.py"
    _ = consumer.write_text(
        "from snektest import test\n"
        "from pathlib import Path\n"
        "with Path('imports').open('a') as log:\n"
        "    _ = log.write('imported\\n')\n"
        "@test\n"
        "def check() -> None:\n"
        "    Path('body.ran').touch()\n",
        encoding="utf-8",
    )
    alias = str(consumer)
    if symlink:
        link = project / "test_alias.py"
        try:
            link.symlink_to(consumer)
        except OSError as error:
            skip(f"Symlink creation unavailable: {error}")
        alias = link.name

    original = f"{consumer.name}::check"
    alternate = f"{alias}::check"
    assert_eq(
        _collect(project, "-v", alternate, original, alternate).splitlines(),
        [
            alternate,
            "  Test: test_target.py:5",
            original,
            alternate,
            "3 tests collected",
        ],
    )
    assert_eq((project / "imports").read_text(encoding="utf-8"), "imported\n")
    assert_eq(list(project.glob("*.ran")), [])


test_verbose_listing_preserves_aliased_and_repeated_selectors.case(
    "absolute", symlink=False
)
test_verbose_listing_preserves_aliased_and_repeated_selectors.case(
    "symlink", symlink=True
)
