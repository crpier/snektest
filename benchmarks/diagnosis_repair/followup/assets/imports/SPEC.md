# Partner stock import

A logistics partner drops complete stock snapshots for each depot. Transport can
retry a file or deliver an older revision after a newer one. The receiver
publishes the highest accepted revision for each depot and keeps a receipt for
each accepted revision, including backfills that never become current.

- Open or reopen a local store with `Inventory(database: Path)` from `app`.
  Submit a regular file with `ingest(path, checksum)`, where the checksum is the
  partner's lowercase hexadecimal SHA-256 of the exact file bytes.
- Filenames are `stock-<depot>-<revision>.csv`: a depot is a lowercase ASCII
  letter followed by up to 23 lowercase letters or digits; revisions are
  canonical decimal integers from 1 to 999999999. Files are UTF-8 CSV up to 1 MiB
  with header `sku,units`. SKUs are unique within a file and start with an
  uppercase ASCII letter followed by up to 23 uppercase letters, digits or
  hyphens. Units are canonical decimal integers from 0 to 999999999. A header
  with no rows is a valid empty snapshot.
- For a previously unseen depot/revision, return `"applied"` if it is newer
  than the current revision (or the first for this depot), replacing the
  complete published stock. Otherwise record the receipt and return `"stale"`
  without changing published stock.
- For an accepted depot/revision, return `"duplicate"` for the same bytes,
  even after a later revision has become current. Different bytes for the same
  depot/revision, a bad checksum or a malformed file raise `DeliveryError`
  (also importable from `app`), without changing stock or consuming a receipt.
- `snapshot(depot)` returns `None` if nothing has been published for that depot,
  or a snapshot with `revision` and a `stock` mapping from SKU to unit count.
  Stock and receipts survive reopening; depot histories are independent.
