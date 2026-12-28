"""Plain tests and assertion helpers.

Save as test_basic.py and run `snektest test_basic.py`. Use Python assert in
collected test modules; a trailing message adds context. For helpers, pass
observed values first and expected values second. Bind narrowing helpers' return
values to preserve the narrowed type. For precise diagnostics on dataclasses,
check the relevant fields directly, such as `assert actual.tags == expected.tags`.

Use named functions, not lambdas: the function name must be a Python identifier
so you can rerun a selector. Check rejection, preserved state, and recovery together:
    snektest --collect-only test_basic.py
    snektest test_basic.py::test_rejected_reservation_leaves_stock_available

For a wrapped structured diff, read each marker row with the row just above it.
See `snektest --agent-docs philosophy` for choosing observations and
`snektest --agent-docs assertions` for assertion behavior and diagnostics.
"""

lazy import re

lazy from snektest import (
    AssertionFailure,
    SnektestError,
    assert_eq,
    assert_in,
    assert_is_not_none,
    assert_isinstance,
    assert_raises,
    fail,
    test,
)


def _reserve(stock: dict[str, int], sku: str, quantity: int) -> None:
    if not 0 < quantity <= stock[sku]:
        message = "invalid reservation quantity"
        raise ValueError(message)
    stock[sku] -= quantity


@test
def test_rejected_reservation_leaves_stock_available() -> None:
    initial_stock = 3
    stock = {"notebook": initial_stock}

    with assert_raises(ValueError, match="invalid reservation quantity"):
        _reserve(stock, "notebook", 4)

    assert stock["notebook"] == initial_stock  # noqa: S101 -- demonstrate an effect check
    _reserve(stock, "notebook", initial_stock)
    assert stock["notebook"] == 0  # noqa: S101 -- demonstrate recovery


@test(mark="fast")
def test_granted_permissions() -> None:
    """Set equality checks for both missing and unexpected permissions."""
    granted = {"reports:read", "reports:export"} - {"reports:export"}
    assert granted == {"reports:read"}  # noqa: S101 -- demonstrate set equality


@test(mark="fast")
def test_public_error_base() -> None:
    """Catch user-facing framework failures under one conventional base."""
    with assert_raises(SnektestError, match="expected failure"):
        fail("expected failure")


@test(mark="fast")
def test_exception_message_match() -> None:
    """Search exception text with a string or compiled regex; msg is an override.

    Invalid regexes/bytes patterns raise BadRequestError before the body.
    Mismatches and unrenderable messages fail without matching fallback text.
    """
    pattern = re.compile(r"^invalid field: name$", re.IGNORECASE)
    with assert_raises(
        ValueError, match=pattern, msg="expected a field error"
    ) as caught:
        message = "INVALID FIELD: NAME"
        raise ValueError(message)

    # Match uses regex search; use an ordinary assertion for exact equality.
    assert_eq(str(caught.exception), "INVALID FIELD: NAME")


@test(mark="fast")
def test_structured_comparison_diagnostic() -> None:
    """A captured failure identifies the nested path, not just two large reprs.

    Long keys can be clipped; match the short hash in the path to the key list.
    """
    with assert_raises(AssertionFailure) as mismatch:
        assert_eq({"types": ["int", "str"]}, {"types": ["int", "bytes"]})
    assert_in("At $['types'][1]: 'str' != 'bytes'", str(mismatch.exception))


def _parse_port(value: str) -> int:
    try:
        return int(value)
    except ValueError as error:
        message = "invalid port"
        raise RuntimeError(message) from error


@test(mark="fast")
def test_binary_output_diagnostic() -> None:
    """Check line endings without decoding a subprocess's byte stream."""
    with assert_raises(AssertionFailure) as mismatch:
        assert_eq(b"ok\r\n", b"ok\n")
    assert_in("byte offset 2 (0-based): 0x0d != 0x0a", str(mismatch.exception))


@test(mark="fast")
def test_exception_cause() -> None:
    with assert_raises(RuntimeError, msg="port conversion should fail") as caught:
        _ = _parse_port("not-a-number")

    assert_eq(str(caught.exception), "invalid port")
    cause = assert_isinstance(caught.exception.__cause__, ValueError)
    assert_in("not-a-number", str(cause))


@test(mark="fast")
def test_bound_narrowing_helpers() -> None:
    settings: dict[str, object] = {"suite": "SNEKTEST"}
    configured = assert_is_not_none(settings.get("suite"))
    name = assert_isinstance(configured, str)
    assert_eq(name.lower(), "snektest")
