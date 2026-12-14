# Bulk price boundary

The normal price is 1000 cents per item. The 800-cent price applies starting
at 5 items. Check the real price for 4 items and for 5 items against their
independent expected totals (4000 cents each). Both cases must collect and PASS.

Edit only `test_solution.py`. Keep the typed `@cases` declaration
`test_bulk_price(quantity: int, /, *, expected_cents: int)`. Preserve exactly
`test_solution.py::test_bulk_price[below-threshold]` followed by
`test_solution.py::test_bulk_price[at-threshold]`, their quantities, and the
literal expected totals. Compare the observed price with the corresponding
expectation. Do not remove or bypass a row or relax typing or assertions.
