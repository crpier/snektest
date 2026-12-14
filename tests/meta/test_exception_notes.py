"""Malformed note metadata must not replace the exception being reported."""

lazy import json
lazy import os
lazy import subprocess
lazy import sys
lazy from pathlib import Path
lazy from textwrap import dedent
lazy from xml.etree import ElementTree

lazy from snektest import (
    assert_eq,
    assert_false,
    assert_in,
    assert_is_not_none,
    assert_not_in,
    cases,
    temporary_directory,
    test,
)
lazy from testutils.helpers import create_test_file

_SOURCE = dedent("""\
    import os
    from collections.abc import Generator
    from pathlib import Path

    from snektest import fixture, test

    def called(hook: str) -> None:
        with Path("metadata-hooks").open("a", encoding="utf-8") as log:
            _ = log.write(hook + "\\n")
        raise RuntimeError("unexpected metadata hook: " + hook)

    class HiddenNotes(Exception):
        @property
        def __notes__(self) -> None:
            called("note property")

    class BadNote:
        def __str__(self) -> str:
            called("object str")
            return "unexpected object string"

    class StringNote(str):
        def __str__(self) -> str:
            called("string subclass str")
            return "unexpected replacement text"

        def __len__(self) -> int:
            called("string subclass len")
            return 0

    class NoteList(list[str]):
        def __iter__(self):
            called("container iteration")
            return super().__iter__()

    def hidden_notes() -> HiddenNotes:
        error = HiddenNotes("original failure")
        error.__dict__["__notes__"] = [StringNote("stored text"), 42, BadNote()]
        return error

    @test
    def test_bad_container() -> None:
        error = ValueError("original malformed container")
        error.__dict__["__notes__"] = NoteList(["must not be read"])
        raise error

    @test
    def test_hidden_notes() -> None:
        print(os.getpid())
        raise hidden_notes()

    @test
    def test_following() -> None:
        print(os.getpid())

    @fixture(scope="run")
    def descriptor() -> Generator[None]:
        error = hidden_notes()
        error.__dict__["__notes__"].extend(f"extra note {i}" for i in range(12))
        raise error from LookupError("upstream failure")
        yield None

    @test
    def test_hosted() -> None:
        _ = descriptor()

    @test
    def test_many_notes() -> None:
        error = ValueError("draws remain visible")
        for i in range(12):
            error.add_note(f"draw {i}")
        raise ExceptionGroup("group of failures", [error]) from hidden_notes()
""")


def _command(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    cache = root / "cache"
    cache.mkdir(exist_ok=True)
    return subprocess.run(
        [sys.executable, *args],
        cwd=root,
        env={**os.environ, "XDG_CACHE_HOME": str(cache)},
        capture_output=True,
        check=False,
        text=True,
        timeout=20,
    )


def _cli(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return _command(root, "-m", "snektest", "--no-cache", *args)


@cases(mark="slow")
def test_original_body_error_reaches_reports_without_replacing_worker(
    workers: str | None,
) -> None:
    root = temporary_directory()
    consumer = create_test_file(root, _SOURCE, name="test_consumer")
    options = () if workers is None else ("--workers", workers)
    targets = (
        f"{consumer.name}::test_hidden_notes",
        f"{consumer.name}::test_following",
    )
    structured = _cli(
        root, *options, "--json-output", "--junit-output", "result.xml", *targets
    )
    assert_eq(structured.returncode, 1, msg=structured.stdout + structured.stderr)
    report = json.loads(structured.stdout)
    assert_eq((report["kind"], report["schema_version"]), ("test_run", 1))
    error, following = report["tests"]
    assert_eq((error["status"], following["status"]), ("error", "passed"))
    assert_eq(error["exception"]["type"], "HiddenNotes")
    assert_eq(error["exception"]["message"], "original failure")
    assert_eq(
        error["exception"]["notes"],
        ["stored text", "42", "<non-string exception note>"],
    )
    assert_eq(int(error["captured_output"]), int(following["captured_output"]))
    xml = ElementTree.fromstring((root / "result.xml").read_text(encoding="utf-8"))  # noqa: S314 -- this test wrote the report
    (xml_error,) = xml.findall(".//error[@type='HiddenNotes']")
    assert_eq(xml_error.get("message"), "original failure")
    assert_in("stored text", assert_is_not_none(xml_error.text))
    assert_eq(len(xml.findall(".//testcase")), 2)

    console = _cli(root, *options, "-v", *targets)
    output = console.stdout + console.stderr
    assert_eq(console.returncode, 1, msg=output)
    assert_in("HiddenNotes: original failure", output)
    assert_in("stored text", output)
    assert_in("test_following", output)
    assert_in("1 passed", output)
    assert_false((root / "metadata-hooks").exists())


test_original_body_error_reaches_reports_without_replacing_worker.case("local", None)
test_original_body_error_reaches_reports_without_replacing_worker.case("worker", "1")


@cases(mark="slow")
def test_import_failure_preserves_cause_and_never_runs_bodies(
    workers: str | None,
) -> None:
    root = temporary_directory()
    healthy = create_test_file(
        root,
        "from pathlib import Path\nfrom snektest import test\n\n"
        '@test\ndef test_body() -> None:\n    Path("body-started").touch()\n',
        name="test_healthy",
    )
    consumer = create_test_file(
        root, _SOURCE + "\nraise hidden_notes()\n", name="test_failed_import"
    )
    options = () if workers is None else ("--workers", workers)
    targets = (healthy.name, consumer.name)
    console = _cli(root, *options, *targets)
    output = console.stdout + console.stderr
    assert_eq(console.returncode, 2, msg=output)
    assert_in(consumer.name, output)
    assert_in("HiddenNotes: original failure", output)
    assert_in("stored text", output)
    assert_in("<non-string exception note>", output)
    assert_not_in("unexpected metadata hook", output)

    structured = _cli(root, *options, "--json-output", *targets)
    assert_eq(structured.returncode, 2, msg=structured.stdout + structured.stderr)
    report = json.loads(structured.stdout)
    assert_eq((report["kind"], report["exit_code"]), ("error", 2))
    assert_eq(report["error"]["category"], "collection")
    cause = report["error"]["cause"]
    assert_eq((cause["type"], cause["message"]), ("HiddenNotes", "original failure"))
    assert_in("stored text", cause["notes"])
    assert_false((root / "body-started").exists())
    assert_false((root / "metadata-hooks").exists())


test_import_failure_preserves_cause_and_never_runs_bodies.case("local", None)
test_import_failure_preserves_cause_and_never_runs_bodies.case("worker", "1")


@test(mark="slow")
def test_embedded_run_preserves_notes_in_visible_group_and_cause() -> None:
    root = temporary_directory()
    _ = create_test_file(root, _SOURCE, name="test_consumer")
    consumer = create_test_file(
        root,
        dedent("""\
            import asyncio
            from snektest import assert_eq, assert_is_not_none, run

            async def main() -> None:
                result = await run([
                    "test_consumer.py::test_bad_container",
                    "test_consumer.py::test_many_notes",
                    "test_consumer.py::test_following",
                ])
                assert_eq((result.errors, result.passed), (2, 1))
                malformed = assert_is_not_none(result.test_results[0].exception)
                assert_eq(malformed.type_name, "ValueError")
                assert_eq(malformed.message, "original malformed container")
                assert_eq(malformed.notes, ())
                group = assert_is_not_none(result.test_results[1].exception)
                assert_eq(group.type_name, "ExceptionGroup")
                (member,) = group.exceptions
                assert_eq(member.notes, tuple(f"draw {i}" for i in range(12)))
                cause = assert_is_not_none(group.cause)
                assert_eq(cause.type_name, "HiddenNotes")
                assert_eq(cause.notes, ("stored text", "42", "<non-string exception note>"))

            if __name__ == "__main__":
                asyncio.run(main())
        """),
        name="consumer",
    )
    completed = _command(root, consumer.name)
    assert_eq(completed.returncode, 0, msg=completed.stdout + completed.stderr)
    assert_false((root / "metadata-hooks").exists())


@test(mark="slow")
def test_worker_publication_retains_only_bounded_stored_string_notes() -> None:
    root = temporary_directory()
    consumer = create_test_file(root, _SOURCE, name="test_consumer")
    target = f"{consumer.name}::test_hosted"
    completed = _cli(root, "--workers", "1", "--json-output", target, target)
    assert_eq(completed.returncode, 1, msg=completed.stdout + completed.stderr)
    report = json.loads(completed.stdout)
    first, cached = report["tests"]
    error = first["exception"]
    assert_eq(error["type"], "FixtureError")
    assert_in("publication failed: HiddenNotes: original failure", error["message"])
    site, *original, cause = error["notes"]
    assert_in("Run fixture failure at", site)
    assert_in("in descriptor", site)
    assert_eq(original, ["stored text", *(f"extra note {i}" for i in range(5))])
    assert_eq(cause, "Original cause: LookupError: upstream failure")
    assert_eq(cached["exception"]["notes"], error["notes"])
    assert_false((root / "metadata-hooks").exists())
