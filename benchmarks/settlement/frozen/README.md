# Batch settlement service

A synthetic USD ledger for two small merchants. Submit an ordered batch of credits
and adjustments over loopback HTTP or by dropping a CSV. A booking worker posts the
entire batch in SQLite; an export worker runs a Python report subprocess and publishes
a downloadable CSV. There is no payment network or movement of real money.

## Start a local instance

Use Linux with a local filesystem, CPython 3.15, Flask, Celery with Redis transport
(Kombu, `redis`, and `packaging`), watchdog, and a Redis server binary. No external
services are needed. Use the verified disposable replay in [the benchmark README](../README.md) to
stage this application and run it without starting shared services. The archived
application source is unchanged. The setup example below assumes you are already
in the staged application directory, have a suitable `PY` and `REDIS` set, and
have a fresh private, short, absolute scratch directory `LAB`.

```sh
export PYTHONDONTWRITEBYTECODE=1
umask 077
export SETTLEMENT_STATE="$(mktemp -d "$LAB/s.XXXXXX")"
export SETTLEMENT_REDIS_SOCKET="$SETTLEMENT_STATE/redis.sock"
"$PY" -m settlement init
```

Keep the two `SETTLEMENT_*` variables identical across all processes. Both are
required; there is no default broker or state directory. State must be an absolute,
owner-only real directory owned by the service account. The short Unix socket path
must be directly inside it (Linux limit: 107 path bytes); an existing socket must
also be owned by the service account and private. Use paths containing only ASCII
letters, numbers, `/`, `.`, `_` and `-`. Keep Redis dedicated to this one state root.
The CLI clears inherited `CELERY_*`, `CELERYD_*`, `CELERYBEAT_*`,
`DJANGO_SETTINGS_MODULE`, and `REMAP_SIGTERM`; do not launch the service through the
raw `celery` or `flask` CLI.

Run Redis in the foreground with **no TCP listeners and no persistence**:

```sh
"$REDIS" --port 0 --unixsocket "$SETTLEMENT_REDIS_SOCKET" --unixsocketperm 700 \
  --save '' --appendonly no --dir "$SETTLEMENT_STATE" --daemonize no
```

Use a separate foreground process for each command below. In each terminal use the
same app directory, `PY`, and exported variables from setup; **do not** allocate
another state root. Each worker logs its queue and `ready` when it starts consuming.
The watcher is optional if you run `scan` periodically and don't need immediate intake.

```sh
"$PY" -m settlement worker book
"$PY" -m settlement worker export
"$PY" -m settlement watch
"$PY" -m settlement serve --port 8765
```

`serve` binds only `127.0.0.1`; there is no debugger or reloader. Stop intake
(HTTP and watcher) first, then terminate the workers with SIGTERM and wait for them
before stopping Redis. The foreground Celery workers use a solo pool; the export
worker owns at most one report subprocess at a time, with a 15-second deadline.

## HTTP contract

Send `Authorization: Bearer TOKEN`. The tokens are public **demo credentials**:

| Tenant | Submit and read | Read only |
| --- | --- | --- |
| `alpha` | `alpha-writer-demo` | `alpha-reader-demo` |
| `beta` | `beta-writer-demo` | `beta-reader-demo` |

Missing or invalid credentials get `401`; an authenticated read-only submission gets
`403`. Status, exports, drop receipts, balances, and ledger entries are tenant-scoped.
Looking up another tenant's ID returns the same `404` as a missing ID.

```sh
curl -i http://127.0.0.1:8765/v1/batches \
  -H 'Authorization: Bearer alpha-writer-demo' \
  -H 'Idempotency-Key: daily-001' -H 'Content-Type: application/json' \
  -d '{"amounts":[1250,-200,840]}'
```

`POST /v1/batches` takes exactly one JSON field, `amounts`: a list of 1–100 nonzero
integers between -10,000,000 and 10,000,000 cents, in posting order. No floats, booleans,
or decimal currency strings. The HTTP body and CSV intake are capped at 16 KiB.
Credits are positive and adjustments negative; the net ledger balance can be negative.
There is no overdraft check. A missing or malformed key or invalid payload gets `400`,
an unsupported content type `415`, and an oversized body `413`.

`Idempotency-Key` matches `[A-Za-z0-9][A-Za-z0-9_-]{0,63}` and is scoped to the tenant,
not the token or channel. An ordered list with the same integer values is the same
request regardless of JSON whitespace or channel. The first valid request claims the
key (`202`, `outcome: "accepted"`); the same list replays (`200`, `"replay"`); a different
list conflicts (`409`, `"conflict"`). Each of these responses includes `batch_id` and
`Location` for the batch that owns the key. Conflict does not replace or post anything.
Acceptance means the submission is durable, not that Redis accepted a message.

All endpoints below are `GET`. IDs are 32 lowercase hex characters.

| Path | Response |
| --- | --- |
| `/v1/batches/{batch_id}` | `batch_id`, `idempotency_key`, `status`, `created_at` (UTC), `count`, `net_cents`. |
| `/v1/batches/{batch_id}/export` | CSV attachment after export; `409` before export, `503` if recorded as exported but the file is absent or fails integrity checking. |
| `/v1/account` | `tenant`, `currency` (`USD`), `balance_cents`, `last_sequence` (zero initially). |
| `/v1/ledger?after=N` | Up to 100 `entries` with `sequence` greater than `N` (default 0), in tenant posting order. Use `next_after` for subsequent pages if not null. |
| `/v1/drops/{delivery_id}` | `delivery_id`, `idempotency_key`, `outcome`, `batch_id`, `error`; see below. |

Status progresses `pending` → `booked` → `exported`. Booking adds one ledger row per
amount in submission order, assigning consecutive tenant-local sequence numbers and
recording the running tenant balance after each posting. A whole batch is visible or
none of it is. Batches book in commit order, not necessarily acceptance order. The
export is UTF-8 CSV with LF line endings and columns
`batch_id,position,sequence,amount_cents,balance_cents`, in that order. `position` is
one-based within the batch; the `balance_cents` in a row is historical, not the current
account balance. Ledger entries have the same fields as the corresponding CSV rows.

## CSV drops

Use the private `drop/alpha/` or `drop/beta/` under the state root. The directory is the
tenant authority; the filesystem operator is trusted to place files under the correct
tenant. The final basename is `KEY.DELIVERY_ID.csv`, with the same key syntax as HTTP.
Choose a fresh delivery ID (32 lowercase hex characters) for **each** delivery and do
not overwrite a final file or reuse a delivery ID within a tenant. Write a temporary
file on the same filesystem, close it, then rename it into its final name. After the
rename the input is immutable. A valid file has the single header `amount_cents` and
one integer amount per record, in order (optional `-`, then 1–8 ASCII digits, no
surrounding spaces). For example:

```sh
delivery=$("$PY" -c 'from uuid import uuid4; print(uuid4().hex)')
tmp=$(mktemp "$SETTLEMENT_STATE/drop/beta/.sending.XXXXXX")
printf 'amount_cents\n421\n-21\n' > "$tmp"
mv -T "$tmp" "$SETTLEMENT_STATE/drop/beta/daily-001.$delivery.csv"
```

The Linux watcher observes rename arrivals and scans once at startup. `scan` is also
available independently. Names that don't match the grammar are ignored; matching
files are never followed through symlinks. Once processed, a file has a durable
receipt keyed by tenant and delivery ID. Its outcome is `accepted`, `replay`, or
`conflict` with the owning batch ID, or `invalid` with an error and no batch ID.
The receipt does not change on repeated scans. Use the tenant's token with
`GET /v1/drops/{delivery_id}` to read it. Leave final files in place until their receipt
exists; then you may remove or archive them. There is no automatic input cleanup.

## Reconcile and operate

Periodically run both commands from the app directory with the environment above,
for example as one cron job invoking `"$PY" -m settlement scan; "$PY" -m settlement reconcile`
with the paths and variables set in a local wrapper. There is no internal scheduler.

- `scan` checks final names in both tenant folders and records missing receipts. Files
  with read or storage errors are left for a later scan; these make `scan` exit nonzero.
- `reconcile` removes orphaned private staging files and queues booking for pending
  batches, export for booked batches, and repair for exported batches whose final files
  are missing or do not match their recorded SHA-256. A successful command means that
  redispatch finished, not that the queued jobs finished. Check worker logs or poll
  status. A failed dispatch exits nonzero; rerun when Redis and the workers are back.

SQLite WAL stores all accepted requests, ledger entries, balances, and receipts.
An immediate write transaction resolves duplicates and posts a batch only once, even
if requests race or a Celery message is delivered again. Booking sends export through
Redis only after its transaction commits. Booking and export tasks retry database,
file, subprocess, and broker operational errors with bounded backoff. Redis is
expendable: restart it, restart any stopped workers, then `scan` and `reconcile` from
the **same** state root. This also covers a process dying between commit and dispatch.

The report subprocess reads committed ledger rows, not request payloads or account
snapshots. The worker stages output under a unique temporary name, syncs it, atomically
renames it to `exports/{tenant}/{batch_id}.csv`, syncs the directory, then records the
hash and exported status. A crash before status commit can cause the report to be
rendered again, but it does not post again or create a second visible export. If the
final file is correct, repeated export delivery leaves it alone. Reconciliation can
rebuild a deleted or damaged CSV from the original postings. If it keeps failing,
inspect logs and correct the underlying storage or worker error before retrying.

This is a low-volume, single-host service: use a local filesystem, keep the state
and broker private, and do not expose the demo HTTP endpoint to other hosts. The
service account and anybody who can edit its files or publish to its broker are
trusted. There is no TLS, user management, FX, reporting across tenants, built-in
retention, or high availability. Full reconciliation reads the batch index and checks
all published reports, so its work grows with history. Keep SQLite if you want to keep
the ledger; Redis and the CSVs are replaceable, the database is not.
