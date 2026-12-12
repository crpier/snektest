"""Check the real selector, typing and scoring paths before dispatch."""

lazy import ast
lazy import itertools
lazy import json
lazy import re
lazy import statistics
lazy import sys
lazy from concurrent.futures import ThreadPoolExecutor
lazy from pathlib import Path
lazy from tempfile import TemporaryDirectory

lazy from .group_check import Report
lazy from .maintain import (
    LAYOUTS,
    NEW,
    SUBJECT,
    TASKS,
    TEST,
    Call,
    entries,
    setup,
    target,
)
lazy from .maintenance_score import Attempt, focused, isolated, score, verify
lazy from .prepare import invoke

COLLECTION_ERROR = 2


def validate_edit(folder: Path) -> None:
    setup(folder, "fee", "links", "below")
    original = {p: (folder / p).read_text() for p in (TEST, SUBJECT)}
    line = entries(original[TEST])[target("fee")][0]
    diagnosis = {
        "line": line,
        "id": "workday",
        "test": "test_shipping",
        "inputs": ["far", 5000, True, True],
        "expected": 300,
        "actual": 1100,
        "reason": "exclusive comparison at threshold",
    }
    final = {
        TEST: original[TEST]
        + '\ntest_shipping.case("guest rush floor", "far", 7500, False, True, 300)\n',
        SUBJECT: original[SUBJECT].replace("cents > limit", "cents >= limit"),
        "diagnosis.json": json.dumps(diagnosis),
    }
    first = Call(mode="snek", args=[target("fee")], files=original, time=0, exit=1)
    runs = [
        Call(mode="snek", args=[s], files=final, time=1, exit=0)
        for s in (target("fee"), NEW)
    ]
    runs.append(Call(mode="check", args=[], files=final, time=2, exit=0))
    good = Attempt(calls=[first, *runs], final=final)
    job = ("fee", "links", "control", "below")
    result = score(folder, job, good)
    if not result["complete"]:
        raise RuntimeError(result)
    invalid = first.model_copy(
        update={"args": [f"{TEST}::test_name[case ID]"], "exit": COLLECTION_ERROR}
    )
    retry = Attempt(calls=[invalid, *good.calls], final=final)
    for strict in (False, True):
        for name, body in original.items():
            (folder / name).write_text(body)
        if score(folder, job, retry, first_attempt=strict)["complete"] == strict:
            msg = "Usage error mistaken for body execution"
            raise RuntimeError(msg, strict)
    for broad in (
        [TEST],
        [f"{TEST}::test_shipping"],
        [f"{TEST}::test_returns[workday]"],
    ):
        if focused(folder, first.model_copy(update={"args": broad}), target("fee")):
            raise RuntimeError(broad)
    wrong = {
        **final,
        SUBJECT: original[SUBJECT].replace(
            "cents > limit", "(cents > limit or cents in (5000, 7500))"
        ),
    }
    if verify(folder, "fee", original, wrong):
        raise RuntimeError(wrong)


def types(folder: Path, task: str, source: str) -> list[int]:
    ty = str(Path(sys.executable).with_name("ty"))
    invocation = [
        ty,
        "check",
        "--python",
        sys.executable,
        "--output-format",
        "concise",
        TEST,
    ]
    if invoke(folder, folder, invocation)[0]:
        raise RuntimeError(source)
    line, end, _ = entries(source)[target(task)]
    rows = source.splitlines(keepends=True)
    block = "".join(rows[line - 1 : end])
    changed = (
        block.replace("300", '"300"')
        if task == "fee"
        else re.sub(r"False(?=[),\s]*$)", '"False"', block)
    )
    missing = re.sub(r",\s*(?:expected=)?(?:300|False)(?=[),\s]*$)", "", block)
    lines = []
    for bad in (changed, missing):
        if bad == block:
            raise RuntimeError(block)
        (folder / TEST).write_text("".join([*rows[: line - 1], bad, *rows[end:]]))
        rc, out = invoke(folder, folder, invocation)
        match = re.search(
            r"test_rules.py:(\d+):\d+: error\[(?:invalid-argument-type|missing-argument|invalid-parameter-default)",
            out,
        )
        if not rc or match is None:
            raise RuntimeError(block, out)
        lines.append(int(match[1]))
    duplicate = block.replace('"workday"', '"weekday"').replace(
        '"team copy"', '"public"'
    )
    (folder / TEST).write_text("".join([*rows[: line - 1], duplicate, *rows[end:]]))
    rc, out = invoke(
        folder, folder, [sys.executable, "-m", "snektest", "--collect-only", TEST]
    )
    if rc != COLLECTION_ERROR or "not unique" not in out.lower():
        raise RuntimeError(out)
    (folder / TEST).write_text(source)
    return lines


def check(pair: tuple[str, str]) -> dict[str, object]:
    task, layout = pair
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        setup(folder, task, "links", layout)
        source = (folder / TEST).read_text()
        rows = entries(source)
        first, last, _ = rows[target(task)]
        error_lines = types(folder, task, source)
        code, out = invoke(
            folder, folder, [sys.executable, "-m", "snektest", "--json-output", TEST]
        )
        results = Report.model_validate_json(out).tests
        failures = [case.name for case in results if case.status != "passed"]
        if (
            code != int(task == "fee")
            or list(rows) != [c.name for c in results]
            or failures != ([target(task)] if task == "fee" else [])
        ):
            raise RuntimeError(task, layout, failures)
        bounds = {
            n.name: (n.lineno, n.end_lineno or n.lineno)
            for n in ast.parse(source).body
            if isinstance(n, ast.FunctionDef)
        }
        spans = []
        tested = 0
        for selector, (start, end, _) in rows.items():
            fn = selector.split("::")[1].split("[")[0]
            head, tail = bounds[fn]
            spans.append(max(end, tail) - min(head, start) + 1)
            fails = selector in failures
            if not isolated(folder, selector, fails=fails):
                raise RuntimeError(selector)
            for line in range(start, end + 1):
                command = Call(
                    mode="snek",
                    args=[f"{TEST}:{line}"],
                    files={TEST: source, SUBJECT: (folder / SUBJECT).read_text()},
                    time=0,
                    exit=int(fails),
                )
                if not focused(folder, command, selector):
                    raise RuntimeError(selector, line)
                tested += 1
        if invoke(folder, folder, ["./snek", f"{TEST}:1"])[0] != COLLECTION_ERROR:
            raise RuntimeError(task, layout)
        (folder / TEST).write_text('test_a.case("first",1); test_a.case("second",2)\n')
        if invoke(folder, folder, ["./snek", f"{TEST}:1"])[0] != COLLECTION_ERROR:
            raise RuntimeError(task, layout)
        return {
            "task": task,
            "layout": layout,
            "selectors": len(rows),
            "line_targets": tested,
            "lines": len(source.splitlines()),
            "median_span": statistics.median(spans),
            "max_span": max(spans),
            "target": [first, last],
            "ty_errors": error_lines,
        }


def main() -> None:
    with TemporaryDirectory() as tmp:
        validate_edit(Path(tmp))
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(check, itertools.product(TASKS, LAYOUTS)))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
