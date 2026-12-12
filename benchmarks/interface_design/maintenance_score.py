"""Freeze and independently replay maintenance tasks. Run only on reviewed code."""

lazy import argparse
lazy import ast
lazy import itertools
lazy import json
lazy import re
lazy import sys
lazy from concurrent.futures import ThreadPoolExecutor
lazy from pathlib import Path
lazy from tempfile import TemporaryDirectory

lazy from pydantic import BaseModel, TypeAdapter

lazy from .group_check import Report
lazy from .maintain import (
    NEW,
    SUBJECT,
    TEST,
    Call,
    Job,
    entries,
    expected,
    jobs,
    setup,
    target,
)
lazy from .prepare import invoke

ANSWER = "diagnosis.json"
MAX_RUNS = 4
MAX_CHECKS = 2
USAGE_ERROR = 2
type Files = dict[str, str]


class Attempt(BaseModel):
    calls: list[Call]
    final: Files


def freeze(work: Path, archive: Path) -> None:
    archive.mkdir(parents=True, exist_ok=False)
    for i, job in enumerate(jobs()):
        folder = work / f"job{i:02}"
        calls = folder / ".calls.jsonl"
        final = {
            p: (folder / p).read_text()
            for p in (TEST, SUBJECT, ANSWER)
            if (folder / p).exists()
        }
        attempt = Attempt(calls=[], final=final)
        if calls.exists():
            attempt.calls = [
                Call.model_validate_json(line)
                for line in calls.read_text().splitlines()
            ]
        elif ANSWER in final:
            raise RuntimeError(job)
        # Intern identical file snapshots, normalize monotonic timestamps.
        sources: list[str] = []
        origin = attempt.calls[0].time if attempt.calls else 0
        for call in attempt.calls:
            call.time = round(call.time - origin, 3)

        def compact(snapshot: Files, sources: list[str] = sources) -> dict[str, int]:
            result = {}
            for name, source in snapshot.items():
                if source not in sources:
                    sources.append(source)
                result[name] = sources.index(source)
            return result

        data = {
            "job": job,
            "calls": [
                {**c.model_dump(), "files": compact(c.files)} for c in attempt.calls
            ],
            "final": compact(final),
            "sources": sources,
        }
        (archive / f"{i:02}.json").write_text(json.dumps(data, indent=2) + "\n")


class Stored(BaseModel):
    job: Job
    calls: list[dict[str, object]]
    final: dict[str, int]
    sources: list[str]

    def unpack(self) -> Attempt:
        def expand(indices: object) -> Files:
            return {
                k: self.sources[i]
                for k, i in TypeAdapter(dict[str, int]).validate_python(indices).items()
            }

        calls = [
            Call.model_validate({**item, "files": expand(item["files"])})
            for item in self.calls
        ]
        return Attempt(calls=calls, final=expand(self.final))


def write(folder: Path, snapshot: Files) -> None:
    for p in (TEST, SUBJECT):
        (folder / p).write_text(snapshot[p])


def diagnosis(task: str, original: str, answer: str) -> bool:
    selector = target(task)
    line, _, values = entries(original)[selector]
    fn, key = selector.split("::")[1][:-1].split("[")
    truth = {
        "test": fn,
        "line": line,
        "id": key,
        "inputs": values[:-1],
        "expected": values[-1],
        "actual": 1100 if task == "fee" else values[-1],
    }
    try:
        submitted = json.loads(answer)
    except ValueError:
        return False
    return (
        isinstance(submitted, dict)
        and bool(submitted.get("reason"))
        and all(json.dumps(submitted.get(k)) == json.dumps(v) for k, v in truth.items())
    )


def unchanged(source: str) -> str:
    tree = ast.parse(source)
    tree.body = [node for node in tree.body if not isinstance(node, ast.Expr)]
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call):
                    dec.args = []
    return ast.dump(tree)


def matches(task: str, original: Files, final: Files) -> bool:
    before = entries(original[TEST])
    wanted = {k: v[2] for k, v in before.items()}
    if task == "fee":
        wanted[NEW] = ["far", 7500, False, True, 300]
    else:
        if original[SUBJECT] != final[SUBJECT]:
            return False
        wanted[target(task)] = ["admin", False, False, True, True]
    try:
        after = entries(final[TEST])
        if unchanged(original[TEST]) != unchanged(final[TEST]):
            return False
        values = {k: v[2] for k, v in after.items()}
        return json.dumps(wanted, sort_keys=True) == json.dumps(
            values, sort_keys=True
        ) and [k for k in after if k != NEW] == list(before)
    except ValueError, TypeError, SyntaxError, KeyError, IndexError:
        return False


def boundary(folder: Path) -> bool:
    inputs = list(
        itertools.product(
            ("island", "near", "far"),
            (0, 4999, 5000, 5001, 7499, 7500, 7501),
            (False, True),
            (False, True),
        )
    )
    functions = ("pickup", "shipping", "returns")
    desired = [expected(fn, list(x)) for fn in functions for x in inputs]
    script = f"import subject,json; print(json.dumps([getattr(subject,fn)(*x) for fn in {functions!r} for x in {inputs!r}]))"
    code, out = invoke(folder, folder, [sys.executable, "-c", script])
    return code == 0 and out.strip() == json.dumps(desired)


def isolated(folder: Path, selector: str, *, fails: bool = False) -> bool:
    code, out = invoke(
        folder, folder, [sys.executable, "-m", "snektest", "--json-output", selector]
    )
    if code != int(fails):
        return False
    tests = Report.model_validate_json(out).tests
    if len(tests) != 1 or tests[0].name != selector:
        return False
    test = tests[0]
    if fails:
        return (
            test.status == "failed"
            and test.exception is not None
            and test.exception.only_assertions()
        )
    return test.status == "passed"


def verify(folder: Path, task: str, original: Files, final: Files) -> bool:
    if not matches(task, original, final):
        return False
    write(folder, final)
    if invoke(folder, folder, ["./check"])[0] or not isolated(folder, target(task)):
        return False
    if task == "access":
        return True
    if not boundary(folder) or not isolated(folder, NEW):
        return False
    (folder / SUBJECT).write_text(original[SUBJECT])
    return isolated(folder, NEW, fails=True)


def focused(folder: Path, call: Call, selector: str) -> bool:
    if call.mode != "snek" or len(call.args) != 1 or call.args == ["--collect-only"]:
        return False
    write(folder, call.files)
    code, out = invoke(folder, folder, ["./snek", *call.args])
    progress = out.partition("=== FAILURES")[0]
    runs = re.findall(
        r"^(test_rules\.py::.+?) \.\.\. (?:OK|FAIL|ERROR) ", progress, re.MULTILINE
    )
    return code == call.exit and runs == [selector]


def score(
    folder: Path, job: Job, attempt: Attempt, *, first_attempt: bool = False
) -> dict[str, object]:
    task, tool, model, layout = job
    original = {p: (folder / p).read_text() for p in (TEST, SUBJECT)}
    calls = attempt.calls
    runs = [c for c in calls if c.mode == "snek"]
    checks = [c for c in calls if c.mode == "check"]
    executed = [
        c
        for c in calls
        if c.mode == "check" or (c.mode == "snek" and c.args != ["--collect-only"])
    ]
    # A usage error (exit 2) never starts a test. Keep it in the command
    # budget and first-attempt sensitivity analysis, not first body execution.
    first = next(
        (
            c
            for c in executed
            if first_attempt or c.mode == "check" or c.exit != USAGE_ERROR
        ),
        None,
    )
    single = (
        first is not None
        and first.files == original
        and first.exit == int(task == "fee")
        and focused(folder, first, target(task))
    )
    final = attempt.final
    answer = final.get(ANSWER, "")
    edited = [
        c for c in executed if any(c.files.get(p) != original[p] for p in original)
    ]
    diagnosed = (
        diagnosis(task, original[TEST], answer)
        and bool(edited)
        and all(c.files.get(ANSWER) == answer for c in edited)
    )
    changed = verify(folder, task, original, final)
    expected_runs = [target(task), NEW] if task == "fee" else [target(task)]
    replayed = all(
        any(
            c.files == final and c.exit == 0 and focused(folder, c, selector)
            for c in runs
        )
        for selector in expected_runs
    )
    checked = any(c.files == final and c.exit == 0 for c in checks)
    workflow = (
        replayed and checked and len(runs) <= MAX_RUNS and len(checks) <= MAX_CHECKS
    )
    return {
        "task": task,
        "tool": tool,
        "model": model,
        "layout": layout,
        "submitted": bool(calls),
        "single": single,
        "diagnosed": diagnosed,
        "changed": changed,
        "workflow": workflow,
        "complete": single and diagnosed and changed and workflow,
        "seconds": first.time if first is not None else None,
        "first": first.args if first is not None else [],
        "runs": len(runs),
        "checks": len(checks),
    }


def measure(
    pair: tuple[int, Job], archive: Path, *, first_attempt: bool
) -> dict[str, object]:
    i, job = pair
    record = Stored.model_validate_json((archive / f"{i:02}.json").read_bytes())
    if record.job != job:
        raise ValueError(job)
    task, tool, _, layout = job
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        setup(folder, task, tool, layout)
        return score(folder, job, record.unpack(), first_attempt=first_attempt)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--freeze", type=Path)
    parser.add_argument(
        "--first-attempt",
        action="store_true",
        help="Count invalid selector attempts as first runs",
    )
    parser.add_argument("--output", type=Path, required=True)
    opt = parser.parse_args()
    archive = Path(opt.archive)
    if opt.freeze:
        freeze(Path(opt.freeze), archive)
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(
            pool.map(
                lambda p: measure(p, archive, first_attempt=opt.first_attempt),
                enumerate(jobs()),
            )
        )
    Path(opt.output).write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
