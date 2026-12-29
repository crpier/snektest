"""Python-native contracts. Install with uv add --dev 'snektest[typing]'.

Run ty separately for ordinary code. It skips contract bodies; Snektest
checks them when you select these tests.
Use only a single bare decorator and direct imported markers. Same-file tests
reuse a bounded run-local report. --typing-config FILE selects native ty rules;
use a config without baseline so ty cannot hide contract errors.
Assertion/environment checks remain errors. Per-file overrides must explicitly
preserve protected rules at error when relaxing all other rules.
Native environment.python and
extra-paths select explicit checker environments/import roots; otherwise the
current interpreter is used. Only the framework package is staged; non-standard
runtime sys.path additions need explicit extra-paths, not host-package leakage.
"""

lazy from typing import assert_type

lazy from snektest import assert_type_error, test_typing


def takes_int(value: int) -> int:
    return value


@test_typing
def test_argument_types(symbolic: int) -> None:
    """Parameters are symbolic types, not runtime fixture inputs."""
    assert_type(takes_int(symbolic), int)
    with assert_type_error("invalid-argument-type"):
        takes_int("wrong")


async def length(value: str) -> int:
    return len(value)


@test_typing
async def test_async_argument_types() -> None:
    """Local imports and await expressions are checked without executing them."""
    from snektest import assert_type_error as reject  # noqa: PLC0415 -- demonstrate a static local import

    assert_type(await length("hello"), int)
    with reject("invalid-argument-type"):
        await length(42)
