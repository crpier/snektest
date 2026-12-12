"""Register one named invocation per .case(...) call with @cases.

Register cases in the declaring module at import time. The first argument is
an explicit selector ID, followed by the test's normal arguments. You can use
keywords, defaults, and any number of arguments. Use a loop when you want a
Cartesian product; nothing multiplies implicitly.

IDs must be nonempty and unique within the test and cannot include ", ", "[",
or "]". Register at least one case and at most 10,000 per test. Register data,
not fixture calls: Python evaluates the arguments during import. On failure,
the Case line points to the registration and Rerun selects the exact ID.

Save this example as test_parametrize.py, then inspect and run its selectors:
    snektest test_parametrize.py --collect-only
    snektest 'test_parametrize.py::test_price[small]'
    snektest 'test_parametrize.py::test_cartesian_product[hello-world]'
    snektest test_parametrize.py -k 'uppercase or mixed' --collect-only
    snektest test_parametrize.py -k 'fast and not uppercase' --workers 2

`-k` searches names, bracketed case IDs, markers, and project-relative
file/directory components using case-insensitive substrings. Lowercase `not`,
`and`, `or`, and parentheses combine terms. It intersects with `--mark`;
an empty final selection needs `--allow-empty`, but an empty case table is
always an error. Syntax errors precede imports; matching still requires
collection. Exact selectors remain the precise rerun interface.
"""

lazy from typing import Literal

lazy from snektest import cases


@cases(mark="fast")
def test_string_length(value: str) -> None:
    expected_length = 5
    assert len(value) == expected_length  # noqa: S101 -- demonstrate a test statement


test_string_length.case("lowercase", "hello")
test_string_length.case("uppercase", "WORLD")
test_string_length.case("mixed", "MiXeD")


@cases(mark="fast")
def test_price(name: str, amount: int, *, expected: str, currency: str = "USD") -> None:
    result = f"{name}: {amount} {currency}"
    assert result == expected  # noqa: S101 -- demonstrate a test statement


# The positional-only case ID does not conflict with the test's `name` keyword.
test_price.case("small", name="notebook", amount=2, expected="notebook: 2 USD")
test_price.case("large", "shelf", 200, expected="shelf: 200 EUR", currency="EUR")


@cases(mark="fast")
def test_cartesian_product(greeting: str, target: str) -> None:
    combined = f"{greeting} {target}"
    assert combined.split() == [greeting, target]  # noqa: S101 -- demonstrate a test statement


for greeting in ("hello", "hi"):
    for target in ("world", "there"):
        test_cartesian_product.case(f"{greeting}-{target}", greeting, target)


type Backend = Literal["sqlite", "mariadb"]


@cases
def test_literal_backend(backend: Backend) -> None:
    assert backend.islower()  # noqa: S101 -- demonstrate a test statement


test_literal_backend.case("sqlite", "sqlite")
test_literal_backend.case("mariadb", "mariadb")
