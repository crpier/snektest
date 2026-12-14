# Receipt credits

`ReceiptLedger(receipt_id, lines)` tracks credits against one sale. Each
`ReceiptLine(sku, units, unit_price_cents, tax_cents)` has a distinct nonempty
SKU, a positive quantity, a net price per unit, and the total tax charged for
that line. Amounts are nonnegative integer cents; a receipt has at least one
line.

`post_credit(reference, quantities)` records a nonempty SKU-to-units request
under a new, nonempty reference. Unknown SKUs, nonpositive quantities and
quantities beyond the units remaining raise `ValueError`, as do empty requests
and empty or reused references. Rejection leaves the ledger unchanged.

Each credit records net price times units. For each SKU, the tax credited to
date must equal the original line tax prorated to all units credited to date,
rounded to the nearest cent (half a cent rounds up). A full credit therefore
refunds all of the original line tax.

`snapshot()` returns a detached dictionary with the receipt ID, remaining units
by SKU, and the itemized credit history. It preserves posting order and the
SKU order of each request. `await export(path)` writes that view as UTF-8 JSON.
