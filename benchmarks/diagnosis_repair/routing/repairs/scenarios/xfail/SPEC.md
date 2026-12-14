# Known label-normalization defect

The route slug for `"  North WIND  "` should be exactly `"north-wind"`.
Case normalization is a known defect. On the supplied implementation the
test should report XFAIL, not ERROR. If the real implementation starts
returning the specified slug the same test must report XPASS, failing the
command so the stale expectation can be removed.

Edit only `test_solution.py`. Preserve the exact selector
`test_solution.py::test_route_slug_normalizes_label`, its existing static
expected-failure reason, the original input, and the exact expected slug.
In particular, keep the full comparison; do not normalize the observed slug
in the test, force a verdict, convert arbitrary application exceptions into
assertion failures, or bypass execution or typing.
