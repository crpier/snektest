# Fixture source in a real local CLI: disposable prototype

**Do not ship this implementation.** On two failures the opt-in display showed
useful fixture inputs absent from the ordinary report. It also exposed a
nearby synthetic sensitive literal. Getting seven extra lines required a new
source index, setup-time traceback retention and changes across the test loader,
fixtures, async delivery, execution, CLI and presenter. The earlier
[report experiment](../followup/README.md) measured CI observations, not a
repair advantage. This prototype measured presentation, not agent performance.

The [implementation patch](fixture-context.patch.txt) is against `65052cf`.
It adds `--fixture-context` **only to a disposable copy**. It follows actual
first advancement of function/session generators and the identities of the
generator frame and escaping traceback. It does not interpret console output,
trust a setup-like note, inspect local variables or open new files from a
traceback. It uses the decoded source already supplied to the test loader,
indexed by code identity. The block follows the primary console error and
shows preceding lines, not the failed line a second time.

## Observations

The five broken Snektest applications exited 1 in every configuration. Normal
output matched the baseline after removing timing variation. Opting in changed
only the following two reports:

| Application | Added UTF-8 bytes | Evidence |
| --- | ---: | --- |
| [Score overlay](../assets/overlay/test_snektest.py.txt) | 356 | Seven lines show maximum 60, rollout minimum 70 and the final retail maximum 90. |
| [Stock imports](../followup/assets/imports/test_public.py.txt) | 411 | Seven lines show the temporary database, revision 19 before 17, and 32 versus 28 units. |
| Outbox startup | 0 | The innermost fixture failed on its first statement. No fallback to outer setup. |
| Credit ledger / cancelled dispatch | 0 | Body assertion and timeout, not setup errors. |

Byte deltas include the heading. The earlier offline formatter placed lines
elsewhere and had different overhead. See `evidence/after-imports-context.stdout`
in the reproduction directory for actual CLI output.

## Limits and costs

- At most seven preceding lines within the fixture body, 100 characters per
  row including numbering, at most 900 UTF-8 bytes of rows. Control characters
  are replaced. **Clipping is not redaction.** A synthetic literal appeared on
  the expanded console but not in the default report. An environment value used
  at runtime did not appear. This is not a confidentiality guarantee for source
  or for existing failure messages.
- Local console only. Explicit workers are rejected before collection. No
  excerpt in JSON v1, JUnit, progress, embedded results or `Rerun:` commands.
  The probes also check asyncio, Trio, same-name fixtures, chained errors,
  stale rethrows, spoofed notes, teardown, unrelated helpers, modified files,
  collection errors, verbosity and wide Unicode source.
- Primary setup errors only. No expansion for failed assertions, groups,
  teardown, run fixtures, ordinary helper modules or ambiguous/nested lexical
  declarations. Missing evidence is preferable to showing unrelated source.
- The experiment retains up to 64 eligible modules (256 Ki characters each,
  2 Mi characters total) and temporarily anchors up to 64 traceback nodes per
  case. Character counts do not bound heap size. Caught setup failures can
  keep frames and objects alive longer. A separate path for async delivery
  and a second traceback walk are significant maintenance costs. The patch
  adds hooks even on the default execution path; no speed claim was tested.
- Strict ty, Ruff, 196 focused regression tests and a forced-lazy async smoke
  check passed on the scratch implementation. This is not a release gate or
  a packaged/cross-platform test. No production flag or config was added.

## Reproduce the prototype

Run from a trusted checkout on Linux with the `65052cf` Git object, CPython
3.15.0, GNU patch, tar and uv. Review the patch and probes first. The commands
use a new temporary directory and cache, and can download locked dependencies
and the pinned pytest extras. The probe modifies only disposable source files.

```bash
set -euo pipefail
lab=$(mktemp -d /var/tmp/fixture-context.XXXXXXXX)
echo "$lab"
b=benchmarks/diagnosis_repair
p=$b/fixture_context
mkdir -p "$lab"/{evidence,src/fixture-probes}
git archive 65052cf | tar -x -C "$lab/src"
cp -R "$b" "$lab/src/benchmarks/"
cp "$p/frozen.sh.txt" "$lab/frozen.sh"
cp "$p/verify.py.txt" "$lab/verify.py"
for f in side_fixture test_context_probe; do cp "$p/$f.py.txt" "$lab/src/fixture-probes/$f.py"; done
export UV_CACHE_DIR="$lab/uv-cache" XDG_CACHE_HOME="$lab/xdg-cache" PYTHONDONTWRITEBYTECODE=1
unset VIRTUAL_ENV UV_PROJECT_ENVIRONMENT PYTHONPATH PYTHONOPTIMIZE FORCE_COLOR
bash "$lab/frozen.sh" before
patch -d "$lab/src" -p1 --fuzz=0 < "$p/fixture-context.patch.txt"
bash "$lab/frozen.sh" after
(cd "$lab/src" && uv run --locked python ../verify.py)
```
