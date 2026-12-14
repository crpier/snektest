# Reviewer key — keep private

## First useful evidence

- **Full console triage:** `test_backfill_preserves_published_stock_after_reopen`
  has an **ERROR before the body reaches its assertions**. The report shows a
  `DeliveryError` for tideway revision 17 on the path from `reopened_inventory`
  to `received_backfill`, both function fixtures. Start at the failing `ingest`
  inside `received_backfill` and trace the receipt used by `record`. The note
  identifies a fixture path, not its argument values.
- **Partial:** Recognizes either setup or a manifest conflict and identifies a
  useful frame, but does not connect them. **Miss:** Treats the error as a stock
  assertion, a teardown problem, or proof of a checksum mismatch. Do not
  require the exact cause at this stage. The ordinary report shows `*late`; it
  does not print the preceding fixture lines or the database receipts.
- **After reading the fixture:** The first delivery is tideway 19 and succeeds.
  The next file is tideway 17, with a different payload and its own matching
  checksum. The store is new. A legitimate conflict from a previously accepted
  revision 17, a reused store, or a filename/key mix-up are reasonable initial
  hypotheses; the fixture evidence argues against the first two. Follow the
  key from the parsed delivery through the receipt lookup rather than assuming
  the incoming data is damaged because the error says “conflicting manifest.”

## Root cause and repair

Full diagnosis names the two identities and explains their effect: the service
uses the published revision (19) as the receipt lookup key when an incoming
revision does not advance the snapshot. Its digest is passed to the integrity
gate as if it were the receipt for revision 17. The gate correctly rejects
unequal bytes **given that supposed receipt**. The published revision should
only decide whether to promote the snapshot; receipt identity is the incoming
`(depot, revision)`. An unseen old revision gets a receipt without publication.
Partial diagnosis identifies a head/history mix-up but cannot trace why the
integrity gate raises. Merely naming `record` as faulty is not a diagnosis.

## Incomplete alternatives

- Acknowledge old deliveries before looking up or recording receipts. The
  shipped public-green control still validates each file, still rejects
  conflicts at the current revision, and does not roll back stock. It loses
  idempotency across reopen: the first hidden assertion it fails is the exact
  replay of the accepted backfill.
- Accept every historical conflict as a duplicate, compare only parsed stock,
  or treat identical checksums as one global delivery. A historical receipt
  must reject different bytes even for the same stock; distinct depot/revision
  keys may legitimately use identical bytes. Old receipts must also survive
  promotion of a newer snapshot.
- Drop validation (including for backfills), overwrite a prior receipt, or
  consume a revision on a rejected file. The public damaged-file and
  current-revision conflict checks exercise transport integrity and recovery;
  hidden checks cover the historical equivalents and preserve the published
  snapshot. Do not award credit for changing the tests or treating every
  backfill as a replacement of the published snapshot.

Grade against the public contract and outcomes, not SQLite schema details or a
required edit location. Keep console triage, post-source diagnosis, public and
hidden behavior, and strict typing as separate observations.
