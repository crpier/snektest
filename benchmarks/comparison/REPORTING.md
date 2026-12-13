# Report a matched comparison

From the repository root, report an external run after [staging](STAGING.md) and
[scoring](SCORING.md):

```sh
uv run --locked --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \
  python -m benchmarks.comparison.report /tmp/study
uv run --locked --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \
  python -m benchmarks.comparison.report /tmp/study --json > /tmp/study/report.json
```

The report reads `RUN/jobs.json`, `RUN/scores/jobNN.json` (score schema 1), and
`RUN/work/jobNN`. It compares the score's source and config hashes with the
current `test_solution.py` and `pyproject.toml`. The report does not run code or
modify the run. `--json` writes report schema 1 to stdout, including per-job scores,
case counts, check exit codes, and available telemetry; it does not copy source,
transcripts or tracebacks. To summarize first checks instead of final submissions,
stage and score a **separate** run using `stage --frozen --first`. Its archived
usage still describes the original full author sessions, not first drafts.

## Fresh guidance provenance

The default `product` comparison gives Snektest its official Library Skill and
an `AGENTS.md` pointer. Pinned pytest 9.2.0 and pytest-asyncio 1.5.0 do not ship
a skill; the pytest pointer leads to the local ordinary guide. `matched` adds a
benchmark-authored pytest skill; `plain` leaves ordinary local docs without a
skill or pointer; `skill-only` is `product` without pointers; `docs-only` adds
pointers to ordinary local docs, without skills. A classic Snektest candidate
uses its benchmark-authored skill in the skill-enabled conditions.

Fresh staging marks assignments in `jobs.json` and writes `guidance.json` with
candidate versions, skill source, and SHA-256 digests of the local author inputs,
including prompts, pointers, guides, skills, frozen docs/examples, check wrappers,
subject, spec and config. Scoring and reporting reject missing manifests, mixed
conditions and changed staged inputs. The submission, check attempts and caches
are not guidance inputs. Fresh scores carry the validated manifest fingerprint;
a score copied from a different manifest counts as stale, not as zero. Reports
show the condition, package versions, and skill availability; JSON also includes
the run and per-job fingerprints without copying staged file contents. Unmarked
legacy and frozen runs keep their original report format and scoring behavior.

Skill availability means a file was staged, not that an author or harness loaded
it. A comparison measures the combined effect of the assigned framework and its
guidance condition; it does not isolate a skill's effect.

## Reading the numbers

- A pair is one assignment to each framework for the same scenario and
  repetition. Overall totals and per-scenario subtotals use only complete
  score pairs. A missing, stale or failed scorer result is **not** a zero;
  its pair is listed as incomplete, and the CLI exits 1 after reporting.
  A scored nonresponse (`missing_submission`) or runtime-invalid suite is
  different: the author assignment is finished but earns zero detections.
  Malformed input is a CLI error (exit 2).
- A detection is a scorer-verified isolated assertion on a reached fault.
  The oracle totals cover auth, repo, pool, stockroom, lanes, and updates.
  Repo recovery is reported separately and also included in the descriptive
  `all_faults` tally. Wins/losses/ties compare counts within a pair from
  Snektest's perspective, not individual faults as independent trials.
  A full sweep detects every fault for the assignment. Counts do not establish
  a universal framework ranking.
- Case-count summaries use suites with stable reference runs. Strict ty and
  the lifecycle audit are separate from detection. A usable suite passes
  runtime, strict ty and the audit where applicable (auth, repo, pool).
  `both_usable_paired` restricts the sensitivity comparison to pairs where both
  suites are usable.
- Author checks cover all assigned jobs, not just scored pairs. Each
  `.attemptN/` needs only `source.txt` and `status` (typing and runtime exit
  codes in that order). Two zeros pass, any nonzero fails, and failures of both
  stages count as one failed check. Missing or malformed attempt records are
  counted separately. A voluntary second check is a completed recheck after a
  passing first check; that describes its recorded timing, not the author's
  motivation. A repair is a failed first check followed by a passing second
  check. A final checked pass/fail must match the submitted source bytes.

## Optional author telemetry

Frozen staging copies the original numeric `usage.json`. For a fresh run, omit
telemetry or opt in using one explicitly known, finished Pi JSONL author session
per job (with the authors' permission):

```sh
uv run --locked --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \
  python -m benchmarks.comparison.usage /tmp/study \
  --session job00=/path/to/first-author.jsonl \
  --session job01=/path/to/second-author.jsonl
```

The collector verifies the staged run inputs. It does not discover sessions,
read session environment variables, or follow a mapped session's history.
It will not overwrite `usage.json`. It records numeric aggregates,
flags, and model identifiers, never prompts, replies, tool arguments, session
identifiers or file paths. Use a single independent author session per mapping
and keep raw sessions out of the run and repository. Missing mappings are fine.

For a fresh run, if the mapped session is complete and its recorded working
directory matches the job, JSON also reports counts for recognized requests:
Pi `read` of the staged skill, docs, or examples, and simple `bash` invocations
of the staged `./snektest` docs and example actions. These counts do not record
successful access, activation, or use. They miss automatic loading, aliased or
compound commands, and other tool paths. Zero means no recognized request in
that observation; `null` means no observation. The request counts are tied to
the guidance fingerprint and do not affect scoring or paired usage metrics.

Elapsed time runs from the first user entry to the final assistant reply and
includes tool/provider waits, not framework runtime. Calls are persisted
assistant messages and their emitted tool calls, not successful tool executions
or provider-side retries. Output tokens include reasoning where reported;
reasoning is not added again. Cost is Pi's estimate in USD, not a bill.

The report gives sample counts alongside totals and medians. A missing field or
partial counter is unavailable, not zero. A missing metric does not prevent
using other complete metrics from a finished session, but structurally
incomplete sessions are excluded. Paired differences are **Snektest minus
pytest** and use only pairs with both observations for that metric, regardless
of score completeness. Author telemetry does not affect scores or the report's
exit status for incomplete scores.
