"""Exercise the candidate boundaries through real embedded collection."""

lazy from pathlib import Path
lazy from textwrap import dedent

lazy from snektest import (
    CollectionError,
    assert_eq,
    assert_in,
    assert_raises,
    assert_true,
    cases,
    temporary_directory,
    test,
)
lazy from snektest.runner import Targets, collect


def _write(path: Path, source: str) -> Path:
    _ = path.write_text(dedent(source), encoding="utf-8")
    return path


async def _miss(targets: Targets, message: str) -> CollectionError:
    with assert_raises(CollectionError) as caught:
        _ = await collect(targets, allow_empty=True)
    error = caught.exception
    assert_in(message, str(error))
    return error


@test(mark="medium")
async def test_hints_stay_in_the_requested_file_and_declaration() -> None:
    package = temporary_directory() / "consumers"
    package.mkdir()
    (package / "__init__.py").touch()
    other = _write(
        package / "test_other.py",
        """
        from snektest import cases

        @cases
        def test_checkout(value: int) -> None:
            pass

        test_checkout.case('selected', 1)
        """,
    )
    suite = _write(
        package / "test_primary.py",
        """
        from .test_other import test_checkout
        from snektest import cases

        @cases
        def test_check_out(value: int) -> None:
            pass

        test_check_out.case('selected', 1)

        @cases
        def test_checkouts(value: int) -> None:
            pass

        test_checkouts.case('discarded', 2)
        """,
    )
    # The imported function is nearer but belongs to another file. The other
    # local candidate is near in name but lacks the exact requested row.
    function = "test_checkotu"
    error = await _miss(
        [f"{other}::test_checkout[selected]", f"{suite}::{function}[selected]"],
        "No test named `test_checkotu`",
    )
    expected = f"{suite}::test_check_out[selected]"
    notes = getattr(error, "__notes__", [])
    assert_eq(len(notes), 1)
    assert_true(notes[0].startswith("Did you mean: "))
    assert_in("test_primary.py::test_check_out[selected]", notes[0])
    assert_eq((await collect(expected)).selectors, (expected,))

    error = await _miss(
        f"{suite}::test_checkouts[selecetd]", "No parameterized case `selecetd`"
    )
    notes = getattr(error, "__notes__", [])
    assert_eq(len(notes), 1)
    assert_true(notes[0].startswith("List cases: "))
    assert_in("test_primary.py::test_checkouts", notes[0])

    error = await _miss(
        f"{package}::{function}[selected]", "No test named `test_checkotu`"
    )
    assert_eq(getattr(error, "__notes__", []), [])


@test(mark="medium")
async def test_ambiguous_alias_has_no_correction() -> None:
    suite = _write(
        temporary_directory() / "test_alias.py",
        """
        from snektest import cases

        @cases
        def test_duplicate(value: int) -> None:
            pass

        test_duplicate.case('primary', 1)
        alias = test_duplicate
        """,
    )
    error = await _miss(
        f"{suite}::test_duplciate[primary]", "No test named `test_duplciate`"
    )
    notes = getattr(error, "__notes__", [])
    assert_eq(len(notes), 1)
    assert_true(notes[0].startswith("List tests: "))
    error = await _miss(
        f"{suite}::test_duplicate[primray]", "No parameterized case `primray`"
    )
    assert_eq(getattr(error, "__notes__", []), [])


@test(mark="medium")
async def test_bounded_search_does_not_hint_from_partial_matches() -> None:
    suite = _write(
        temporary_directory() / "test_large_table.py",
        """
        from snektest import cases

        @cases
        def test_rows(value: int) -> None:
            pass

        test_rows.case('x' * 92 + '009', 0)
        for index in range(260):
            test_rows.case('z' * 92 + f'{index:03d}', index)
        """,
    )
    selector = f"{suite}::test_rows"
    # A close row is registered first, but the comparable-length inventory is
    # too large to search completely within the diagnostics budget.
    error = await _miss(f"{selector}[{'x' * 92}099]", "No parameterized case")
    notes = getattr(error, "__notes__", [])
    assert_eq(len(notes), 1)
    assert_true(notes[0].startswith("List cases: "))
    assert_in("test_large_table.py::test_rows", notes[0])


@cases(mark="medium")
async def test_hints_add_no_user_hooks_to_ordinary_collection(*, indexed: bool) -> None:
    suite = _write(
        temporary_directory() / "test_probe.py",
        """
        from snektest import cases

        class Probe:
            @property
            def __class__(self):
                print('ordinary collection type check')
                return Probe

            def __getattr__(self, name):
                raise RuntimeError(f'unexpected lookup: {name}')

            def __repr__(self):
                raise RuntimeError('case arguments must not be formatted')

        value = Probe()

        @cases
        def test_probe(argument: Probe) -> None:
            pass

        test_probe.case('primary', value)
        """,
    )
    base = f"{suite}::test_probe"
    exact = f"{base}[primary]"
    prefix = [exact] if indexed else []
    ordinary = await collect([*prefix, exact])
    assert_in("ordinary collection type check", ordinary.output)
    missing = await _miss(
        [*prefix, f"{base}[primray]"], "No parameterized case `primray`"
    )
    assert_eq(missing.collection_output, ordinary.output)
    notes = getattr(missing, "__notes__", [])
    assert_eq(len(notes), 1)
    assert_true(notes[0].startswith("Did you mean: "))
    assert_in("test_probe.py::test_probe[primary]", notes[0])


test_hints_add_no_user_hooks_to_ordinary_collection.case("initial-miss", indexed=False)
test_hints_add_no_user_hooks_to_ordinary_collection.case("indexed-miss", indexed=True)
