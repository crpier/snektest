"""Skip unavailable environments and track known assertion defects.

An ExceptionGroup from a task group counts as one failure (or XFAIL) if
every leaf is a Snektest assertion failure. Mixed groups remain errors.

Use skip() for an unavailable environment, not SystemExit. SystemExit reaching
the CLI interrupts the run even with integer code 0; non-integers (including
None) give exit 2. For unexpected failures, use exception.add_note(text) to
provide context. Reporters read stored notes rather than custom properties.

JUnit retains captured passing output even during benchmark baseline updates
and comparisons. It preserves carriage returns, replaces XML-forbidden
characters with U+FFFD and numbers repeated teardown errors within a scope.
Use fixture teardown, not atexit, for output the JSON report should include.
JSON and programmatic outcomes retain the original strings.
"""

lazy import os

lazy from snektest import assert_eq, skip, test


@test(mark="fast")
def test_optional_payment_service() -> None:
    """Skip when this machine has no configured payment service."""
    if os.environ.get("PAYMENTS_URL") is None:
        skip("PAYMENTS_URL is not configured")


@test(mark="fast", xfail="comparison normalization is not fixed yet")
def test_known_comparison_defect() -> None:
    """Keep a known defect visible until its assertion starts passing."""
    assert_eq("snektest", "SNEKTEST")
