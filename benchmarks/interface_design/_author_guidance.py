"""Install the assigned prototype's local skill, outside frozen replay paths."""

lazy import hashlib
lazy import json
lazy from pathlib import Path

# Each description is a discovery trigger. Keep examples and exact signatures
# in the staged guide: in advice-only studies its contents vary by arm.
_SKILLS = {
    "classic": (
        "Classic Snektest fixture loading and Param axes. Use for resource setup or parameterized test registration.",
        (
            "Start plain tests with `@test()`. Load yielded resources with `load_fixture(resource())`; await that call for async fixtures, including dependencies inside setup.\n\n"
            "Use one list of `Param` values per test argument. Keep a tuple in one row when fields vary together; separate lists form a product. Check the guide for keeping Literal inputs typed."
        ),
    ),
    "pytest": (
        "pytest name-injected fixtures, asyncio fixtures and named parametrize rows. Use when wiring setup or case data.",
        (
            "Match each injected name to a fixture and annotate the parameter with the yielded resource type. Keep cleanup in the generator's `finally`; async generators use the same yield pattern.\n\n"
            "Use one `parametrize` table for coupled fields, or stack decorators for independent axes. Set stable `id=` values on `pytest.param` rows."
        ),
    ),
    "context": (
        "Context test registration and explicit fixture lifetimes. Use when choosing Case vs Session or binding case inputs.",
        (
            "The fixture's first parameter chooses its lifetime: `Case` for per-test, `Session` for shared setup. Pass the available context to fixture calls; await async fixture calls.\n\n"
            "A test receives `ctx: Case` from the runner. After `@cases`, register only ordinary inputs in each `.case(...)` call; the context is not case data."
        ),
    ),
    "direct": (
        "Direct fixture calls and typed case registration. Use for loading resources or binding named inputs to a test signature.",
        (
            "Call the fixture where its yielded value is needed; await async calls. Put parameter-dependent setup in a function fixture; session fixtures take no inputs.\n\n"
            "Place each `.case(id, ...)` after the `@cases` definition, binding the test signature after the ID. Use a loop when you need to enumerate independent combinations."
        ),
    ),
    "plan": (
        "Plan source composition. Use when injecting fixture values or combining named axes in signature order.",
        (
            "Build `using(...).and_(...).test` in parameter order. Each source contributes one argument, including a tuple-valued row, and independent sources form a product. Use bare `@test` for no inputs.\n\n"
            "Fixture calls produce sources: the plan resolves them for tests. Inside another fixture, use `load(resource())` (await for an async dependency)."
        ),
    ),
    "hybrid": (
        "Hybrid case-shape selection. Use to choose between coupled rows and independent axes, or to load fixture values.",
        (
            "Choose `@cases` plus `.case(id, ...)` when inputs vary together. Choose `using(each(...)).and_(each(...)).test` for a product; each axis supplies one parameter.\n\n"
            "Load resources inside the test or fixture body (await async calls). Plan axes describe case data, not fixture sources."
        ),
    ),
    "async-baseline": (
        "Classic Snektest asyncio tests. Use for async declarations, bounded synchronization and task cleanup.",
        (
            "Use zero-argument `@test()` coroutines and Snektest assertion helpers. Bound waits and cancel and drain unfinished work on every exit.\n\n"
            "Before observing an operation, make sure the signal belongs to that attempt: an `asyncio.Event` stays set until cleared."
        ),
    ),
    "async-example": (
        "Ordinary asyncio task ownership and cancellation. Use for a pending check, cancellation or successful resumption.",
        (
            "Own spawned work with `TaskGroup` inside a timeout. Wait for the operation's checkpoint before checking `done()`. A retry needs a fresh signal rather than the preceding event state.\n\n"
            "For cancellation or typed completion, follow the separate paths in the printing example: await the cancelled task inside `assert_raises`, or await the resumed task for its value."
        ),
    ),
    "async-managed": (
        "test_task handles. Use when you need separate checkpoint, pending, cancellation and result operations.",
        (
            "Use `async with test_task(coro) as job` to own each task. `await job.wait_for(event)` observes the checkpoint; `job.assert_pending()` makes the separate assertion. Clear a reused event before starting a new attempt.\n\n"
            "Use `await job.cancel()` for cancellation or `await job.result()` for the typed value. Scope exit drains the task."
        ),
    ),
    "async-behavior": (
        "Event-based assert_blocked scopes. Use when entry should wait for a checkpoint and verify the contender is pending.",
        (
            "Pass the coroutine and its event to `assert_blocked(coro, until=event)`. Entry waits and checks pending; a new attempt needs a fresh event state.\n\n"
            "Choose `await job.cancel()` to verify cancellation or `await job.completes()` to retrieve the typed result. Scope exit drains the task."
        ),
    ),
    "fresh-example": (
        "Operation-local asyncio events. Use for pending observations and retries with ordinary task primitives.",
        (
            "Give each distinct operation its own event and have its checkpoint set that event. A pending observation follows the matching wait; clear a reused event before triggering a new check.\n\n"
            "See the printing example for composing the wait, `done()` check and typed result inside a bounded `TaskGroup` scope."
        ),
    ),
    "fresh-behavior": (
        "Event-backed assert_blocked checkpoints. Use for a first pending check or a retry on the same task.",
        (
            "Pass the operation's event as `until=` so entry can wait and verify pending. For a retry, clear the matching event before the trigger, then `await job.still_blocked(until=event)`.\n\n"
            "Keep distinct operations on distinct events. Await `job.completes()` for the value or `job.cancel()` to verify cancellation; exit drains the task."
        ),
    ),
    "fresh-fresh": (
        "Callback-backed assert_blocked checkpoints. Use for operation-specific signals or a fresh observation after a retry trigger.",
        (
            "Pass a coroutine factory to `assert_blocked`: it receives the synchronous callback for that operation's first check. Entry waits for the callback and verifies pending.\n\n"
            "For a later checkpoint, put the trigger *inside* `async with job.still_blocked():` so exit requires a new check. Await `job.completes()` for the value or `job.cancel()` to verify cancellation."
        ),
    ),
    "contracts-stock": (
        "Manual before/after checks. Use when comparing public state across an operation or expected exception.",
        (
            "Record an immutable Python value before the operation, then compare a fresh public observation to that value. Capture an expected exception around the operation so the after-check can still run.\n\n"
            "Use the manual example for snapshot and total checks."
        ),
    ),
    "contracts-checklist": (
        "Behavioral contract checklist and manual snapshots. Use when deciding what to observe before and after a public operation.",
        (
            "Start with the guide's checklist to choose applicable properties. Match each chosen property to a public observation; a constant total does not establish that each component is correct.\n\n"
            "For a before/after check, keep an immutable snapshot and catch expected exceptions inside the measured region. See the manual example for the call shape."
        ),
    ),
    "contracts-helpers": (
        "Behavioral contract checklist and observation scopes. Use when choosing an invariant or expressing preservation or conservation with helpers.",
        (
            "Use the guide's checklist to choose independent public observations. Select `assert_unchanged` for an immutable value or `assert_conserved` for an integer total. Pass a synchronous zero-argument reader so the scope can sample twice.\n\n"
            "Expected exceptions belong inside the observation scope: comparison runs on normal exit. See the helper example for nesting `assert_raises`."
        ),
    ),
    "maintenance-below": (
        "Literal case calls below the test declaration. Use after setup to locate or edit a case selected by function and ID.",
        (
            "Match both the test function and case ID: IDs can repeat across functions. Find its `.case(...)` call below the declaration; the registration starts there.\n\n"
            "Match inputs against the signature, including named arguments. Use the selector and diagnosis instructions from `./start`."
        ),
    ),
    "maintenance-table": (
        "Positional rows in a decorator table. Use after setup to map a case selector to a literal row and interpret its columns.",
        (
            "Find the named function first, then the matching `row(id, ...)` inside its `@cases(...)` decorator. The row call is the registration site.\n\n"
            "Map columns after the ID to the function signature before interpreting the original input and expected values. Use the selector and diagnosis instructions from `./start`."
        ),
    ),
    "maintenance-record": (
        "Named records in a decorator table. Use after setup to map a selector to a row and identify its input and expectation fields.",
        (
            "Within the named function's decorator, find `row(id, Record(...))` by ID. The row call registers one record, not several positional inputs.\n\n"
            "Read the record fields by name and follow the ticket's requested input order for diagnosis. Use the selector and diagnosis instructions from `./start`."
        ),
    ),
    "assertions-helpers": (
        "Snektest helper assertions. Use when selecting a comparison, exact boolean check or typed narrowing assertion.",
        (
            "Pass the observed value first (`assert_eq(actual, expected)`). `assert_true` and `assert_false` check exact booleans.\n\n"
            "Bind the return of `assert_is_not_none` or `assert_isinstance` to use the narrowed type. See the guide for the helper matching each predicate or comparison."
        ),
    ),
    "assertions-native": (
        "Native Python assert statements. Use for ordinary comparisons, identity, membership and type narrowing.",
        (
            "Use direct `assert` statements for ordinary checks. Narrow on `is not None` or `isinstance(...)` before using the narrowed value.\n\n"
            "Put the observation left of `==` and use `is True` or `is False` when the contract requires an exact boolean. Use the guide's exception pattern separately."
        ),
    ),
    "assertions-mixed": (
        "Mixed assertion policy. Use to choose between a native predicate or narrowing check and a rich comparison helper.",
        (
            "Use `assert` to narrow (`is not None`, `isinstance`) or check a predicate such as `flag is True`. Use Snektest helpers for comparisons, with the observed value first.\n\n"
            "Consult the guide when choosing a helper for membership, length, order or identity."
        ),
    ),
    "assertions-fluent": (
        "Fluent expect assertions. Use to select the method for an observation or bind a typed narrowing result.",
        (
            "Start with `expect(observed)`, then choose the method matching the comparison. For membership, `.contains(member)` starts from the container; `.is_true()` and `.is_false()` check exact booleans.\n\n"
            "Bind the value returned by `.not_none()` or `.instance_of(...)` for narrowing. See the guide for the method list and exception pattern."
        ),
    ),
}

_FRAMEWORK_NAMES = {
    "pytest": "pytest",
    "context": "Context (`context`)",
    "direct": "Direct (`direct`)",
    "plan": "Plan (`plan`)",
    "hybrid": "Hybrid (`hybrid`)",
}


def _skill_prompt(prompt: str, candidate: str) -> str:
    framework = _FRAMEWORK_NAMES.get(candidate, "Snektest (classic)")
    prompt = prompt.replace(
        "Read subject.py and SPEC.md, and use only the assigned framework as described in GUIDE.md.",
        f"Read subject.py and SPEC.md. Use only the assigned framework: {framework}.",
    ).replace(
        "Read subject.py, SPEC.md and GUIDE.md.",
        "Read subject.py and SPEC.md. Use the staged Snektest runner.",
    )
    return (
        prompt.rstrip("\n")
        + "\nYou may consult local project guidance read-only, including project skills "
        "in hidden directories. Other file restrictions still apply.\n"
    )


def _project_pointer(candidate: str, reference: str) -> str:
    if candidate.startswith("maintenance-"):
        return (
            "Maintenance: start with `./start`; it prints the ticket, selector syntax and diagnosis format. "
            f"Then consult the `{candidate}` skill to locate and interpret the selected case.\n"
        )
    pointer = (
        f"Testing: consult the `{candidate}` skill when planning checks or choosing call shapes. "
        f"`{reference}` has the assigned interface syntax and any worked examples or testing advice.\n"
    )
    if candidate.startswith(("async-", "fresh-", "contracts-")):
        pointer += (
            "Keep at least two self-contained, independently rerunnable tests. "
            "Use assertion helpers and deterministic synchronization, not sleeps; "
            "bound waits and clean up unfinished tasks on every exit.\n"
        )
    if candidate.startswith("async-"):
        pointer += "Cancellation must propagate as `asyncio.CancelledError`.\n"
    return pointer


def _digest(contents: bytes) -> str:
    return hashlib.sha256(contents).hexdigest()


class AuthorGuidance:
    """Accumulate run-local provenance without changing jobs or result schemas."""

    def __init__(self, work: Path, *, historical: bool = False) -> None:
        self.work = work
        self.historical = historical
        self.jobs: dict[str, dict[str, object]] = {}

    def task(
        self,
        folder: Path,
        candidate: str,
        prompt: str,
        *,
        reference: str = "GUIDE.md",
    ) -> str:
        files = [reference]
        if not self.historical:
            skill = f".agents/skills/{candidate}/SKILL.md"
            description, advice = _SKILLS[candidate]
            detail = (
                ""
                if candidate.startswith("maintenance-")
                else f"\nExact syntax and examples: `{reference}` at the workspace root.\n"
            )
            (folder / skill).parent.mkdir(parents=True, exist_ok=True)
            (folder / skill).write_text(
                f"---\nname: {candidate}\ndescription: {json.dumps(description)}\n"
                f"---\n\n{advice}\n{detail}",
                encoding="utf-8",
            )
            (folder / "AGENTS.md").write_text(
                _project_pointer(candidate, reference), encoding="utf-8"
            )
            files.extend(("AGENTS.md", skill))
            prompt = _skill_prompt(prompt, candidate)
        self.jobs[folder.name] = {
            "candidate": candidate,
            "files_sha256": {
                name: _digest((folder / name).read_bytes()) for name in files
            },
            "prompt_sha256": _digest(prompt.encode("utf-8")),
        }
        return prompt

    def record(self) -> None:
        (self.work / "guidance.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "protocol": "historical"
                    if self.historical
                    else "candidate-skill-v1",
                    "jobs": self.jobs,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
