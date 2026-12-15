# Settlement failure evidence: keep the assertion, add the boundary fact

**Recommendation:** Teach explicit failure evidence first. Use a lazy native
assertion message for one failed comparison, and `BaseException.add_note()`
via a narrow exception handler when an actual operation can raise. Keep this
prototype as a recipe for repeated, fallible, failure-only observations; do
not add a Snektest API or expand JSON v1 on the strength of this study.

Each fault was a separate verified copy of an archived settlement mutant. All
arms used the same strengthened assertions and app code. The baseline uses the
archived combined suite with routine process/log prints removed and a static
missing-outcome message (no full service log). `plain` uses a lazy message or
`try/except … add_note … raise`. `scoped` uses the disposable context manager,
which adds notes to the *same* escaping exception. The two enriched arms use
identical domain projections and bounded file reads. No app patch other than
the archived mutant, no changed assertion predicates, no changed recovery
steps, no mock or reclassification.

## What the failure content establishes by itself

| Fault / boundary | Baseline source evidence | Extra target evidence (plain and scoped) | Next place to look; what is not proved |
| --- | --- | --- | --- |
| `order-replay` / HTTP decision | `counts`: one 202, three 200, no 409; test says one owner, one replay, two conflicts. | Winning input order received `[202,200]`; reversed input received `[200,200]`. No auth headers, key, IDs or arbitrary reply text. | Compare request identity/matching for ordered inputs. The aggregate alone doesn't separate a duplicate-response bug from confusion about order. The evidence doesn't identify the implementation statement or prove duplicate ledger postings. |
| `file-retry` / worker task | `outcome["outcome"]` observed `'raised'`, expected `'retry'`; not a timeout. | First `settlement.export` outcome was `raised`; cause marker `IsADirectoryError`. A separate projection of the bounded log suffix yielded `traceback entered publish_report` and `terminal exception: IsADirectoryError`. | Inspect retry classification for a file publication error, not broker delivery, worker readiness, or a longer timeout. This is a task failure, not a dead worker process, and the two projections share a single log source. They do not prove future recovery on the fault. |
| `live-balance` / real nested report subprocess | Downloaded bytes differ at offset 95; first balance differs (`430` vs `600`). | Download `[430,430,430]`, expected `[600,425,455]`; published file also `[430,430,430]`. The plain message identifies the file explicitly; the scoped `nested report tail` label is less clear without the code. | Inspect the renderer/report publication, not just HTTP response serialization. This rules against an HTTP-only discrepancy for this sample; it does not prove which internal query caused it. Here the actual subprocess successfully ran and produced incorrect results. |

This is an evidence-only walkthrough by the experiment author (who knew the
mutants), not a blinded repair test or an estimate of time saved.

### Specific worker example

Baseline console, shortened to the actual failure:

```text
Blocked publication must schedule a retry
assert outcome["outcome"] == "retry"
'raised' != 'retry'
```

Both enriched arms added these same two v1 `tests[].exception.notes` entries
(shown as text, with real line breaks). The worker process stayed observable;
this was the first terminal **task** outcome, before removal of the obstacle.

```text
export worker:
first settlement.export outcome: raised
cause marker: IsADirectoryError
export worker tail:
(last 1024 bytes)
traceback entered publish_report
terminal exception: IsADirectoryError
```

For this boundary the scoped call cost four physical lines in addition to the
original checks:

```text
with failure_evidence(
    "export worker", lambda: worker_observation(outcome),
    tail=(export.log, worker_projection),
):
    assert outcome is not None, "No export task outcome observed"
    assert outcome["outcome"] == "retry", "Blocked publication must schedule a retry"
    assert "IsADirectoryError" in outcome[0], "Retry must be for the real file obstruction"
```

The `plain` equivalent uses `try` over the same checks, explicit
`error.add_note(...)` for each already-curated observation, and bare `raise`.
Same message, same notes, same status and assertion source in a differently
laid-out file. A context cannot turn a timeout into a meaningful worker error;
waiting for *any first outcome* before checking its kind supplies that evidence.

## Payload and effort

One JSON and one console run per arm/fault with `--workers 2`. `M+N` is UTF-8
exception message bytes plus UTF-8 note bytes (without JSON quoting or newlines
between notes). Console and JSON are whole-document bytes, including traceback,
report metadata and transient path spelling; offline editor bytes are from
Neovim's headless quickfix text. Sizes are examples, not budgets.

| Fault | Arm | M+N | Console / JSON / editor bytes | Assertion line |
| --- | --- | ---: | ---: | ---: |
| order | baseline | 208+0 | 976 / 1597 / 416 | 109 |
| order | plain | 256+0 | 1040 / 1648 / 472 | 144 |
| order | scoped | 208+68 | 1049 / 1674 / 501 | 145 |
| worker | baseline | 98+0 | 882 / 1534 / 295 | 285 |
| worker | plain | 98+194 | 1082 / 1743 / 527 | 325 |
| worker | scoped | 98+194 | 1082 / 1743 / 527 | 330 |
| report | baseline | 348+0 | 1102 / 1729 / 555 | 239 |
| report | plain | 476+0 | 1257 / 1863 / 695 | 274 |
| report | scoped | 348+146 | 1254 / 1888 / 731 | 280 |

The assertions are in the same relative `settlement_suite/test_settlement.py`
functions; placement moved only with the overlays. Relative to the baseline
call-site blocks, plain added **0 / 5 / 4** lines (order / worker / report),
scoped added **1 / 4 / 5**. The domain projections are shared (~35 lines), as
are the file-reading primitives. The prototype is 76 physical lines total
(including the file reader and formatting guard). Plain evidence is inline
and precise for a single assertion; scoped notes keep a comparison's message
unchanged and keep otherwise repetitive failure-path glue out of a group of
checks. Neither form does the domain work for the author.

Whole CLI wall times overlapped: worker-mode orders 1.16–1.67 s, retry faults
3.55–4.04 s, report faults 3.65–3.86 s, healthy three-case selections 6.97–7.57 s.
Service startup, deadlines and scheduling dominate; these single observations
per arm/channel cannot establish a CLI overhead delta. A separate local
microbenchmark (median of five repeats, warm filesystem, not the runner) saw
plain/scoped **0.015/0.485 µs** on green (250,000 loops each) and
**1.825/8.202 µs** on red with one tiny regular file and two notes (10,000 loops).
The red difference includes formatting and escaping done by the wrapper that
wasn't required for the fixed plain strings, so it isn't a pure `with` cost.

## Failure preservation and controls

- Three fault witnesses failed by `AssertionFailure` at their original
  semantic checks in every arm with workers, in JSON and console. Healthy
  exact selections passed all three with no diagnostic text or captured
  output. The scoped arm repeated the results locally. Strict ty passed for
  every worker arm. Neovim 0.12.6 parsed native v1 JSON offline; its quickfix
  text retained newlines, test-file locations, note boundaries and verdicts.
- A separate, real subprocess control used `settlement.report` with a known
  invalid synthetic ID in a function fixture's setup. Both enriched forms
  retained `ERROR: CalledProcessError`, automatic `Fixture setup: report_child
  (function)` and the existing escaped stderr note (`ValueError: Invalid batch
  ID`). The extra note explained intent; it did not provide the underlying
  error. That stderr capture is not redaction and did contain local filenames.
- A missing optional file preserved the assertion and contributed only
  `(tail unavailable)`. Symlink and FIFO checks verified the projection wasn't
  invoked. A passing scope neither called its observation nor projected its
  existing file. Identity, original cause and bypass of a `KeyboardInterrupt`
  were checked directly. A throwing observation emitted a short fallback
  instead of replacing the error.
- A teardown-only nested group retained a **passed body + one fixture teardown
  failure**. A >1 MiB owned synthetic file yielded one ≤1,024-byte read; the
  rendered field hit its 480-char bound. The marker outside the sampled suffix
  did not appear; `[red]` was literal, ESC and NUL were escaped, invalid UTF-8
  became `�`, and line breaks and the nested leaf note survived. The note was
  attached in the fixture finalizer before file cleanup; a wrapper around a
  test body alone cannot see a later fixture teardown failure.
- The quickfix prototype does not pretend a log observation is an application
  frame. It did not navigate to removed temporary sources. It omits implicit
  `context`: the v1 JSON in the group control contained even a suppressed
  context without a visibility flag, and blindly showing it duplicated a child
  not displayed there by the console. That does not prevent useful v1 note
  consumption. No IDE plugin or live editor workflow was measured.

## Safety and scope

A tail is a single best-effort snapshot of an explicitly owned, known regular
file under a private directory. The scope reads it only while handling an
escaping `Exception`. It does not collect arbitrary file paths, raw HTTP
responses, environment, timings, global logs, or automatic attachments. In the
real worker arm the projection emits only fixed application-stage and error
labels. The binary control's simple decoder is for a known synthetic fixture,
not advice to dump real logs. Native equality output may still include a
synthetic batch identifier; do not assume any existing reporter redacts data.

A capped byte read isn't a latency bound for a bad filesystem or an arbitrary
supplier; this is trusted synchronous code in a bounded external lab. No
guarantee is made against untrusted parent directories, renames/rotation,
mutating writers, truncated/partial records, intentionally misleading logs,
or secrets placed into an allowlisted field. Diagnostic callbacks that raise
ordinary exceptions get a fallback; a new control signal during observation is
not suppressed. No aggregate nested-note budget was implemented. A safe
projection and a discriminating assertion are more valuable than a generic
attachment API.
