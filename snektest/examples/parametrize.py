"""Register one named invocation per .case(...) call with @cases.

Register rows below the declaration. Pass a unique ID, then the test's normal
arguments. Prefer printable IDs for copyable Rerun: commands; a displayed tab
can look like spaces. Register data, not fixture calls: arguments run at import.
Use explicit loops for Cartesian products.

Save as test_parametrize.py. Find the loop's registration line with verbose
collection, then copy and quote one exact selector (keep any ./ prefix):
    snektest --collect-only -v test_parametrize.py::test_cartesian_product
    snektest 'test_parametrize.py::test_cartesian_product[hello-world]'

The rows share a Case: location, not a selector. Compare local run orders
without touching failure history, and preview the reordered selection:
    snektest --no-cache test_parametrize.py
    snektest --no-cache --shuffle 42 test_parametrize.py
    snektest --collect-only --shuffle 42 test_parametrize.py

Try --reverse in place of --shuffle 42. See `snektest --agent-docs cases` for
registration rules and `snektest --agent-docs cli` for order replay.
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
