# What a Snektest user needs to learn

Review of the installed 0.17.0 wheel. The [declaration audit](interface-audit.md)
covers call shapes and the [architecture review](architecture-review.md) covers
internals. Here the question is what decisions a user must make **before the
next useful result**. This is a walkthrough, not usage telemetry.

## Start with one behavior

A named `@test` function, an action and a native assertion suffice. An async
operation changes the function to `async def` and adds `await`; it doesn't
require another decorator or a backend decision. Run the file. Preview with
`--collect-only` if the selection is in doubt. Copy an exact selector when a
single example matters. Everything below should pay for a specific need.

| Need | First choice | Decision to defer |
| --- | --- | --- |
| A few concrete inputs | `@cases` and literal `.case()` rows | A generator and shrinking; use a property for a rule over many inputs. |
| Isolated state | Local values or an ordinary context manager | A fixture when setup and cleanup need an owner across calls. Broader scopes share a resource, not necessarily its mutable state. |
| Failure or recovery | `assert_raises`, then read back the effect | An exception group matcher unless membership itself is the contract. |
| Repeat a failure | `Rerun:` for one case | `--failed` is a saved selection; `Replay order:` restores the suite order. None restores external state. |
| Run async work | Await the operation and check its result | A worker process does not make operations within a test concurrent. Use tasks and explicit synchronization for overlap. |
| Integrate a tool | CLI JSON for a project command | `collect` and `run` for an application that owns the loop, settings and selection. |

## Walkthrough findings

- **First run.** With only the 0.17.0 README quick start saved in an empty
  directory, the unfiltered run passed. JSON collection showed `markers: []`.
  The next suggested command, `snektest --mark fast`, exited 2. Selecting by
  name worked. Fix the recipe and exercise the commands together; don't mark
  everything by default or weaken empty-selection errors.
- **Looking for a command.** The installed help listed 36 option rows. Its
  example commands were all informational, including three ways to access
  the guide. Group the existing flags by task and demonstrate actual runs.
  Keep inverse options: a caller needs to undo project defaults without
  editing shared configuration.
- **Ambiguous paths.** With the broken [ledger](../benchmarks/diagnosis_repair/assets/ledger/)
  suite in a directory called `examples`, `snektest examples` printed the
  bundled example index and exited 0. `snektest ./examples` ran all five
  tests and exposed the tax mismatch. The same ambiguity affects collection
  previews. Teach `--examples` for the index and `./examples` for a path.
  Tools should pass explicit paths, not turn arbitrary short names into CLI
  actions. Don't silently change an informational command into execution of
  local code based on which directories happen to exist.
- **Navigation.** On the printed `parametrize` example, JSON v1 collection of
  `test_price[small]` returned a name and markers. Verbose console collection
  showed a declaration and registration line; `collect()` returned both as
  structured values, plus an absolute selector. A loop can register many rows
  on one line. Keep the selector authoritative, and ask which row when the
  location isn't unique. Don't parse console formatting or infer an ID from
  the source text. The [Neovim prototype](../benchmarks/editor_loop/README.md)
  exercises this distinction. A previously plain `file::name` can become a
  **group** if the declaration changes to `@cases`. Revalidate that a saved
  selection still denotes the same test, not just that its filter matches.
- **Pasting a failure.** In a POSIX file name containing a tab, the 0.17.0
  console expanded the tab into spaces even inside the quoted `Rerun:`
  selector. Pasting that line exited 2 instead of reproducing the failure.
  A newline split the command across lines. More seriously, with two valid
  IDs differing only by a tab versus eight spaces, the pasted command changed
  a failure to a pass by running the **other** row. The [regression](../tests/meta/test_console_reruns.py)
  checks that the console gives advice in this case and `--failed` still
  selects the original row. Printable commands, including long Unicode IDs,
  remain copyable.

## What not to remove

`__all__` in the wheel has 60 names, 23 starting with `assert_`. They are not
60 lessons for a first test. The installed guide has 22 topics and 15 bundled
examples. A new alphabetical index would duplicate the problem.

As a check on the ordinary path, I printed `basic`, `async`, `fixtures`,
`parametrize`, `transactions` and `stateful` into separate `test_*.py` files
in one directory outside the checkout. With the core wheel, `ty check --error
all` passed and all 34 selected tests passed locally and with two workers.
Only 24 were marked `fast`. A marker is an explicit filter, not an estimate of
which tests are quick. This check covers those six examples, not optional
engines or downstream code.

- Prefer native `assert` in collected modules. Existing helpers still give
  support modules explicit failure classification without rewriting arbitrary
  imports. `assert_true` checks identity, not general truthiness. Narrowing
  helpers return a value. Removing these names or making them aliases for
  truth tests would break real distinctions. Don't add a second assertion DSL.
- Keep typed results and error classes accessible to integrations, but teach
  `status`, `exception`, `exit_code` and `rerun_selectors` before concrete
  result variants. Body success alone doesn't settle cleanup. A failed run
  can have no individual case to replay.
- Leave schema generation and static contracts opt-in. The former sends real
  requests and ignores declaration bodies; the latter analyzes bodies without
  running them. They need different instructions, not a generic `@test(mode=…)`.
  Keep performance and allocation budgets separate from ordinary correctness
  checks: warmup, sample ownership and machine identity are additional contracts.
- Keep specialized engines behind optional installs. Moving an integration to
  another distribution would also move responsibility for type stubs, compatible
  versions, collection and reporting. Require evidence of an actual dependency
  conflict or measurable common-path cost before making users coordinate those.

No frequency data supports deprecating names. The immediate simplification is
fewer prerequisites in the first example, clearer routes through help, and
fewer opportunities to run the wrong thing. A new option or abstraction should
identify a concrete behavior the existing choices cannot express safely.
