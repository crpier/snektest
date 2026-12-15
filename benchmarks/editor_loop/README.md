# Snektest editor loop: external Neovim prototype

No plugin, mappings, project auto-detection, or config installation. Load
`snektest.lua` explicitly in a **trusted** project. Tested with Snektest **0.17.0**
(release wheel, commit `4643400`) and **0.17.1.dev0** (local wheel), GIL-enabled
CPython 3.15.0, and Neovim 0.12.6 on Linux. Only those two Snektest versions are
accepted. The adapter targets Neovim 0.12+ on Linux and JSON schema 1; it is not a
sandbox. **Collection imports test code.** The selected Python executable,
project/config, imports, and `--failed` history must all be trusted.

## Run the demo

From a checkout containing this prototype, set `WHEEL` to the absolute path of the
`snektest-0.17.0-py3-none-any.whl` or the locally built
`snektest-0.17.1.dev0-py3-none-any.whl`. The setup reuses uv's download cache
but gives the demo a separate failure history and Neovim state. Run the rest in
this shell; nothing installs into the user's editor config.

```sh
export UV_CACHE_DIR="$(uv cache dir)"
export SNEK_ADAPTER="$PWD/benchmarks/editor_loop"
work=$(mktemp -d)
export XDG_CONFIG_HOME="$work/config" XDG_CACHE_HOME="$work/cache" XDG_STATE_HOME="$work/state"
export XDG_DATA_HOME="$work/data" XDG_RUNTIME_DIR="$work/runtime" TMPDIR="$work/tmp"
mkdir -m 700 "$XDG_RUNTIME_DIR" "$TMPDIR"
export SNEK_DEMO_CWD="$work/demo project"
mkdir -p "$SNEK_DEMO_CWD"
uv export --locked --no-dev --no-emit-project --no-hashes \
  --format requirements-txt --output-file "$work/locked-requirements.txt"
uv venv --python 3.15 "$work/venv"
export SNEK_DEMO_PYTHON="$work/venv/bin/python"
uv pip sync --python "$SNEK_DEMO_PYTHON" "$work/locked-requirements.txt"
uv pip install --no-deps --python "$SNEK_DEMO_PYTHON" "$WHEEL"
cp "$SNEK_ADAPTER/test_editor_demo.py.txt" "$SNEK_DEMO_CWD/test_editor demo.py"
printf '%s\n' '[tool.snektest]' 'mark = "slow"' 'capture_output = false' \
  'json_output = true' 'junit_output = "must-not-write.xml"' > "$SNEK_DEMO_CWD/pyproject.toml"
cd "$work"
```

Run the headless checks **outside** the fixture project (to exercise the explicit
job cwd). The `.py.txt` fixture stays outside repository test discovery; copy
it to `.py` only in the disposable project. The checks edit that copy, drive
real commands, press keys in the picker/report, and send `p actual` and `q` to
a real PDB terminal. Each run needs a fresh scratch directory and failure history:
repeat the setup above for each wheel. The checks cover:

- A saved edit to a still-plain test runs on `:SnekRerun`. Converting it to
  `@cases`, first with one row and then with two, refuses before any row writes
  its body marker. With the old adapter the single row wrote `only` to the marker
  before the post-run selection check could flag the mismatch.
- An exact `[id]` rerun works after an edit and imports the test module once;
  deleting the row produces a collection error without running a sibling.
- A real reversed pair fails in the console and emits `Replay order:`. Then
  `:SnekFailed` runs only the saved test, which passes alone. The hint is absent
  on empty history, SKIP, XFAIL, stale history, and a passing body with failed
  fixture teardown.
- `:SnekOutput` shows types even with blank messages and preserves nested cause
  and group details, including teardown notes. It omits hidden context and
  signals truncation. `f` refuses cleanly on a traceback-free pass or when all
  frames are outside the selected file; `d` still jumps to the declaration.
- The report and picker leave unrelated, unsaved file buffers with colliding
  names intact. The original picker freshness, history, and debugger checks
  still run.

```sh
mkdir -m 700 "$work/home"
HOME="$work/home" timeout -k 3s 45s nvim --headless -u NONE -i NONE -l "$SNEK_ADAPTER/headless.lua"
cp "$SNEK_ADAPTER/test_editor_demo.py.txt" "$SNEK_DEMO_CWD/test_editor demo.py"
export XDG_CACHE_HOME="$work/interactive-cache"
nvim -u NONE -i NONE "$SNEK_DEMO_CWD/test_editor demo.py"
```

In that Neovim session:

```vim
:lua dofile(vim.env.SNEK_ADAPTER .. '/snektest.lua').setup({ cwd = vim.env.SNEK_DEMO_CWD, python = vim.env.SNEK_DEMO_PYTHON, trusted = true })
```

For an existing project, substitute absolute `cwd` and Python executable paths;
install one of the tested versions in that environment. Set `cwd` once to the
project root and use the same cwd and environment for CLI history. `:cd`, window
cwd, and the current buffer don't change the runner cwd. The adapter takes no extra
launcher arguments. It forces asyncio, local execution, no marker filter, and
no JUnit writes. Explicit selectors override configured discovery paths; CLI
configuration is still validated and its async timeout applies. Normal runs
force capture and JSON, write normal CLI failure history, and do not write
progress files or benchmark baselines. History is **replacement**, not an
accumulating list: a passing subset can clear it.

## Controls

| Control | Behavior |
| --- | --- |
| `:SnekNearest` | Run the exact test enclosing the originally invoked line, or the case registered on that line. For multiple candidates, choose one with Enter; `q` cancels. No preceding-test, whole-function, or file fallback. |
| `:SnekRerun` | Rerun the last exact editor selection, independent of cursor and history. A named `[id]` goes straight to the CLI, which rejects a stale ID. A previous plain test is previewed before execution and must still select exactly the same bare selector. If it became `@cases`, use `:SnekNearest` to choose a row. `:SnekFailed` does not replace this selection. |
| `:SnekFailed` | Preview the project's real `--failed` list with `--collect-only`, then run `--failed`. Missing/stale history is an error; an empty history runs zero tests. If the confirmed, nonempty selection all passes and the command succeeds, the report explains what was rerun. |
| `:SnekOutput` | Focus the latest scratch report. Read status, captured output, and bounded exception types, messages, and notes. On a result, `f` jumps to a traceback frame in its test file if one exists, and `d` jumps to the declaration. `q` closes the view. |
| `:SnekDebug` | Resolve one exact target as for nearest, then open a real local `--pdb` PTY. Try the failing `test_price.case(...17...)` row. Enter `p actual` and `q` at `(Pdb)`. No JSON/debugger multiplexing and no history writes. |
| `:SnekStop` | Cancel a picker or stop the active job. JSON jobs have a 30-second process-group limit (`timeout_ms` at setup); the debugger job has a two-minute limit. These limits do not certify teardown or stop descendants that detach themselves. |

Declaring a test below a helper doesn't make the helper a test. Try running
from the helper in the demo; then try the shared `test_square.case` registration
line to see the explicit chooser. The price case ID includes `::`, quotes, a
backslash, Unicode, `$` and `;`; each process receives the exact selector as a
single argv element. The CLI requires a `test_` filename and does not accept a
bare `--` separator in either tested build, so normal editor targets are absolute.

Selection and single-file jumps require saved UTF-8 Python files inside `cwd`
(LF or CRLF, no BOM, at most 2 MiB). The adapter compares disk bytes with any
loaded target buffer; a clear modified flag alone is not enough. It checks the
selected source again before execution (including after a plain rerun preview
or at picker confirmation) and before jumping from the report. `--failed`
refuses unsaved/out-of-date loaded project Python files and checks previewed
targets before running. These checks are not a filesystem transaction: use
stable test declarations and do not edit sources or run concurrent CLI commands
that replace history during an operation. A preview is not an execution plan;
registration that changes between imports can still change selection. The
adapter disables navigation if a run's result selectors differ from the expected
selection. It does not track dependency-source changes or jump to external/library
frames.

A successful `:SnekFailed` report with only passing cases is not evidence that
those cases pass in their original suite or order. If the original console output
has `Replay order:`, use it to rerun that selection and order with the same
launcher and environment. The editor does not reconstruct or automatically
replay the original run; history only saves selectors.

## What the real interfaces showed

- CLI collection JSON v1 rows have `name` and `markers`, **not** declaration
  or registration line numbers. `--collect-only -v` has human-readable
  `Test:` and `Case:` hints, deliberately not parsed here. The small Python
  bridge wraps public `snektest.collect` and emits the relevant frozen snapshot
  fields. `collect` returns absolute discovery selectors, whereas `--failed`
  normalized the demo's saved selectors to relative names. Keep the CLI
  spelling when correlating preview and run; resolve relative paths using job
  cwd, not the editor cwd.
- `collect` can identify where the declaration starts but not where it ends.
  The bridge matches that location to the innermost Python AST declaration
  rather than choosing the closest previous test. Registration is a line hint,
  not a source range or identity: loop rows can share one line. Generated or
  wrapped tests without matching locations cannot always be selected by cursor.
- Run JSON supplies captured output and structured exception frames, not a row's
  own declaration/registration location. `d` uses the matching pre-run
  location when available; otherwise it collects the exact row on demand. A
  useful CLI addition would be structured discovery path, declaration span,
  and registration location alongside each exact selector, in collection and
  run results. That would remove the editor-specific bridge for typical source.
- Body execution recollects after cursor resolution, a plain rerun preview, or
  a `--failed` preview. There is no public token for a previously validated plan
  or a history snapshot. Import side effects can therefore occur twice, and an
  import-heavy project will pay twice. A bracketed rerun needs only the CLI run
  because its selector cannot expand to sibling rows.
- The report follows explicit causes and exception-group members. It omits
  implicit context from both display and traceback jumps: JSON v1 includes
  `context` but does not indicate whether Python suppressed it (`raise ... from
  None`). Fixture teardown details stay under their scope and fixture name.
  The view caps diagnostic depth, node and note counts, and message/note length;
  it does not display warnings, measurements, or live progress.

### Historical timings (original prototype, 0.17.0)

Measured over three headless runs before the plain-rerun preflight and the new
checks. Wall time is from command (or picker confirmation) to report/prompt,
including child startup and editor observation. These are not thresholds or
current measurements. In particular, the run-only rerun timing does not cover
plain reruns with preflight.

| Action | Observed range |
| --- | ---: |
| Nearest declaration (collect + run) | 222–241 ms |
| Exact registration (collect + run) | 227–234 ms |
| `--failed` (preview + run) | 242–256 ms |
| Confirm picker choice (run only) | 125–133 ms |
| Previous exact selection (run only) | 126–130 ms |
| `--pdb` prompt (collect + terminal startup) | 328–329 ms |
