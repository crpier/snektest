"""Exercise core property declarations in real consumer test modules."""

lazy import json
lazy import subprocess
lazy import sys
lazy from pathlib import Path
lazy from textwrap import dedent
lazy from typing import Any, cast

lazy from snektest import (
    assert_eq,
    assert_in,
    assert_ne,
    assert_true,
    cases,
    temporary_directory,
    test,
)

_WORKERS = ("--workers", "1")


def _write_consumer(directory: Path, source: str) -> Path:
    path = directory / "test_consumer.py"
    _ = path.write_text(dedent(source), encoding="utf-8")
    return path


def _invoke(path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-X",
            f"lazy_imports={sys.get_lazy_imports()}",
            "-m",
            "snektest",
            "--json-output",
            *args,
        ],
        cwd=path.parent,
        capture_output=True,
        encoding="utf-8",
        check=False,
        timeout=30,
    )


def _run(path: Path, *args: str, exit_code: int) -> dict[str, Any]:
    completed = _invoke(path, *args)
    assert_eq(completed.returncode, exit_code, msg=completed.stdout + completed.stderr)
    return cast("dict[str, Any]", json.loads(completed.stdout))


@test(mark="slow")
def test_native_examples_expose_unicode_regressions_in_both_decorator_orders() -> None:
    path = _write_consumer(
        temporary_directory(),
        """
        import asyncio
        from hypothesis import Phase, example, note, settings, strategies as st
        from snektest import assert_eq, test_hypothesis

        ascii_names = st.text(alphabet="aAbB ", min_size=1, max_size=8)
        regression = " Straße "

        def check_account_key(raw: str) -> None:
            note(f"account name: {raw.strip()}")
            assert_eq(raw.strip().lower(), raw.strip().casefold())

        @settings(max_examples=6, phases=[Phase.generate], database=None, deadline=None)
        @test_hypothesis(ascii_names)
        def test_ascii_only(raw: str) -> None:
            check_account_key(raw)

        @example(regression)
        @settings(phases=[Phase.explicit], database=None)
        @test_hypothesis(ascii_names)
        def test_sync_above(raw: str) -> None:
            check_account_key(raw)

        @test_hypothesis(ascii_names)
        @example(raw=regression)
        @settings(phases=[Phase.explicit], database=None)
        def test_sync_below(raw: str) -> None:
            check_account_key(raw)

        @settings(phases=[Phase.explicit], database=None)
        @example(raw=regression)
        @test_hypothesis(ascii_names)
        async def test_async_above(raw: str) -> None:
            await asyncio.sleep(0)
            check_account_key(raw)

        @test_hypothesis(ascii_names)
        @settings(phases=[Phase.explicit], database=None)
        @example(regression)
        async def test_async_below(raw: str) -> None:
            await asyncio.sleep(0)
            check_account_key(raw)
        """,
    )
    run = _run(path, path.name, exit_code=1)
    assert_eq((run["passed"], run["failed"], run["errors"]), (1, 4, 0), msg=str(run))
    for result in run["tests"][1:]:
        notes = "\n".join(result["exception"]["notes"])
        assert_in("account name: Straße", notes, msg=result["name"])
        assert_in("Failing explicit example", notes, msg=result["name"])


@cases(mark="slow")
def test_named_property_is_one_selector_and_runs_explicit_and_generated_inputs(
    options: tuple[str, ...],
) -> None:
    path = _write_consumer(
        temporary_directory(),
        """
        import asyncio
        from hypothesis import Phase, example, note, settings, strategies as st
        from snektest import assert_eq, test_hypothesis

        @settings(max_examples=2, phases=[Phase.explicit, Phase.generate], database=None, deadline=None)
        @test_hypothesis(suffix=st.just("!"), raw=st.just("ada"), mark="fast", mutex="render")
        @example(raw="BOB", suffix="?")
        async def test_named(raw: str, *, suffix: str) -> None:
            await asyncio.sleep(0)
            print(f"{raw}{suffix}")
            note(f"rendered: {raw}{suffix}")
            assert_eq(raw, raw.upper())
        """,
    )
    selector = f"{path.name}::test_named"
    collection = _run(path, *options, "--collect-only", path.name, exit_code=0)
    assert_eq(collection["kind"], "collection")
    assert_eq(
        [(item["name"], item["markers"]) for item in collection["tests"]],
        [(selector, ["fast"])],
    )

    run = _run(path, *options, "--mark", "fast", selector, exit_code=1)
    assert_eq(run["selected_tests"], 1)
    (result,) = run["tests"]
    assert_eq((result["name"], result["status"]), (selector, "failed"), msg=str(result))
    first, *generated = result["captured_output"].splitlines()
    assert_eq(first, "BOB?")
    assert_eq(set(generated), {"ada!"})
    notes = "\n".join(result["exception"]["notes"])
    assert_in("rendered: ada!", notes)
    assert_in("raw='ada'", notes)
    assert_in("suffix='!'", notes)


test_named_property_is_one_selector_and_runs_explicit_and_generated_inputs.case(
    "local", ()
)
test_named_property_is_one_selector_and_runs_explicit_and_generated_inputs.case(
    "worker", _WORKERS
)


@test(mark="slow")
def test_signature_binding_preserves_defaults_variadics_and_deferred_types() -> None:
    path = _write_consumer(
        temporary_directory(),
        """
        from typing import TYPE_CHECKING
        from hypothesis import Phase, settings, strategies as st
        from snektest import assert_eq, test_hypothesis

        if TYPE_CHECKING:
            Deferred = str

        def generated_once():
            return settings(max_examples=1, phases=[Phase.generate], database=None, deadline=None)

        @generated_once()
        @test_hypothesis(st.just(3))
        def test_positional_default(value: int, /, step: int = 2) -> None:
            assert_eq(value + step, 5)

        @generated_once()
        @test_hypothesis(*(st.just(n) for n in range(7)))
        def test_positional_tail(first: int, /, *rest: int) -> None:
            assert_eq((first, rest), (0, (1, 2, 3, 4, 5, 6)))

        @generated_once()
        @test_hypothesis(suffix=st.just("!"), raw=st.just("ada"), extra=st.just("?"))
        def test_named_defaults_and_extras(
            prefix: str = "hi ", raw: Deferred = "wrong", *, suffix: str, **extras: Deferred,
        ) -> None:
            assert_eq(prefix + raw + suffix, "hi ada!")
            assert_eq(extras, {"extra": "?"})
        """,
    )
    completed = _run(path, path.name, exit_code=0)
    assert_eq(completed["passed"], 3)


@test(mark="slow")
def test_collect_only_does_not_evaluate_property_annotation_expressions() -> None:
    directory = temporary_directory()
    path = _write_consumer(
        directory,
        """
        from pathlib import Path
        from hypothesis import strategies as st
        from snektest import assert_eq, test_hypothesis

        def annotation() -> type[int]:
            Path("annotation-was-evaluated").touch()
            return int

        @test_hypothesis(st.just(1))
        def test_annotation(value: annotation()) -> None:
            assert_eq(value, 1)
        """,
    )
    annotation_marker = directory / "annotation-was-evaluated"
    collected = _run(path, "--collect-only", path.name, exit_code=0)
    assert_eq(
        [item["name"] for item in collected["tests"]], [f"{path.name}::test_annotation"]
    )
    assert_eq(
        annotation_marker.exists(),
        False,
        msg="collect-only must not evaluate property annotations",
    )

    completed = _run(path, f"{path.name}::test_annotation", exit_code=0)
    assert_eq(completed["passed"], 1)
    assert_eq(
        annotation_marker.exists(),
        False,
        msg="running the property must not evaluate annotations either",
    )


@test(mark="slow")
def test_native_seed_and_generate_only_settings_both_decorator_orders() -> None:
    path = _write_consumer(
        temporary_directory(),
        """
        from hypothesis import Phase, example, seed, settings, strategies as st
        from snektest import test_hypothesis

        def generate_only():
            return settings(max_examples=8, phases=[Phase.generate], database=None, deadline=None)

        numbers = st.integers(min_value=0, max_value=10**12)

        @seed(1729)
        @generate_only()
        @example(value=-1)
        @test_hypothesis(numbers)
        def test_seed_above(value: int) -> None:
            print(value)

        @test_hypothesis(numbers)
        @seed(1729)
        @generate_only()
        @example(value=-1)
        def test_seed_below(value: int) -> None:
            print(value)

        @seed(42)
        @generate_only()
        @test_hypothesis(numbers)
        def test_different_seed(value: int) -> None:
            print(value)
        """,
    )
    run = _run(path, path.name, exit_code=0)
    assert_eq(run["passed"], 3)
    above, below, different = (
        [int(line) for line in result["captured_output"].splitlines()]
        for result in run["tests"]
    )
    assert_eq(len(above), 8)
    assert_eq(above, below)
    assert_ne(above, different)
    assert_true(all(value >= 0 for value in above))


@cases(mark="slow")
def test_invalid_property_declaration_fails_during_collection(
    strategies: str, parameters: str
) -> None:
    path = _write_consumer(
        temporary_directory(),
        f"""
        from hypothesis import strategies as st
        from snektest import test_hypothesis

        class PretendStrategy:
            def example(self) -> int:
                return 1

        @test_hypothesis({strategies})
        def test_bad({parameters}) -> None:
            raise AssertionError("collect-only must not run a body")
        """,
    )
    error = _run(path, "--collect-only", path.name, exit_code=2)
    assert_eq(error["kind"], "error")
    assert_eq(error["error"]["category"], "collection")


for case_id, strategies, parameters in (
    ("empty", "", ""),
    ("mixed", "st.just(1), second=st.just(2)", "first, *, second"),
    ("positional-not-strategy", "1", "value"),
    ("named-duck-strategy", "value=PretendStrategy()", "value"),
    ("positional-missing", "st.just(1)", "first, second"),
    ("positional-extra", "st.just(1), st.just(2)", "value"),
    ("positional-for-keyword-only", "st.just(1)", "*, value"),
    ("named-missing", "second=st.just(2)", "first, *, second"),
    ("named-extra", "value=st.just(1), extra=st.just(2)", "value"),
    ("named-for-positional-only", "value=st.just(1)", "value, /"),
    ("no-xfail-option", 'value=st.just(1), xfail="known bug"', "value"),
):
    test_invalid_property_declaration_fails_during_collection.case(
        case_id, strategies, parameters
    )


@cases(mark="slow")
def test_generator_property_cannot_pass_without_executing_the_body(prefix: str) -> None:
    path = _write_consumer(
        temporary_directory(),
        f"""
        from hypothesis import Phase, settings, strategies as st
        from snektest import assert_eq, test_hypothesis

        @settings(max_examples=1, phases=[Phase.generate], database=None, deadline=None)
        @test_hypothesis(st.just(0))
        {prefix}def test_generator(value: int):
            assert_eq(value, 1)
            yield value
        """,
    )
    completed = _invoke(path, path.name)
    assert_in(completed.returncode, (1, 2), msg=completed.stdout + completed.stderr)
    document = json.loads(completed.stdout)
    if completed.returncode == 2:
        assert_eq(document["error"]["category"], "collection")
    else:
        assert_eq(document["passed"], 0)


test_generator_property_cannot_pass_without_executing_the_body.case("sync", "")
test_generator_property_cannot_pass_without_executing_the_body.case("async", "async ")
