"""Normalize real CLI outcomes without treating every failure as an assertion."""

lazy import ast
lazy from collections import defaultdict
lazy from pathlib import Path
lazy from typing import Any, cast

lazy from benchmarks.interface_design.prepare import TEST

REPORT_VERSION = 1
TEST_FAILURE = 1
SNEK_ASSERTION = "snektest.models.AssertionFailure"
SNEK_MODULES = {
    "snektest",
    "snektest.fixtures",
    "snektest.decorators",
    "snektest.assertions",
}
type Record = dict[str, Any]
type Case = tuple[str, list[str]]


def timeout_diagnostic(exception: Record) -> bool:
    kind = exception.get("qualified_type")
    return kind in {"TimeoutError", "snektest.models.TestTimeoutError"} or any(
        timeout_diagnostic(child) for child in exception.get("exceptions", ())
    )


class SourceSites:
    """Recover fixture/with provenance from JSON's user-only traceback frames."""

    def __init__(self, source: bytes) -> None:
        self.fixtures: set[tuple[str, int, int]] = set()
        self.raises: set[int] = set()
        self.withs: set[int] = set()
        self.modules: set[str] = set()
        self.imported: dict[str, set[str]] = defaultdict(set)
        try:
            nodes = tuple(ast.walk(ast.parse(source)))
        except SyntaxError, ValueError:
            return  # the real CLI reports the syntax error
        self._resolve_imports(nodes)
        for node in nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                self._matches(d, "fixture") for d in node.decorator_list
            ):
                self.fixtures.add(
                    (node.name, node.lineno, node.end_lineno or node.lineno)
                )
            if isinstance(node, (ast.With, ast.AsyncWith)):
                # The reported line may be anywhere in a multiline header.
                header = range(
                    node.lineno,
                    1
                    + max(i.context_expr.end_lineno or node.lineno for i in node.items),
                )
                self.withs.update(header)
                if any(
                    self._matches(i.context_expr, "assert_raises") for i in node.items
                ):
                    self.raises.update(header)

    def _resolve_imports(self, nodes: tuple[ast.AST, ...]) -> None:
        for node in nodes:
            if isinstance(node, ast.Import):
                self.modules.update(
                    a.asname or "snektest"
                    for a in node.names
                    if a.name.startswith("snektest.") or a.name == "snektest"
                )
            if (
                isinstance(node, ast.ImportFrom)
                and node.level == 0
                and node.module in SNEK_MODULES
            ):
                for name in node.names:
                    self.imported[name.name].add(name.asname or name.name)

    def _matches(self, expr: ast.expr, target: str) -> bool:
        func = expr.func if isinstance(expr, ast.Call) else expr
        if isinstance(func, ast.Name):
            return func.id in self.imported[target] or "*" in self.imported
        if not isinstance(func, ast.Attribute) or func.attr != target:
            return False
        namespace = func.value
        while isinstance(namespace, ast.Attribute):
            namespace = namespace.value
        return isinstance(namespace, ast.Name) and namespace.id in self.modules

    def in_fixture(self, frame: Record) -> bool:
        return Path(frame["file"]).name == TEST and any(
            name == frame["function"] and first <= frame["line"] <= last
            for name, first, last in self.fixtures
        )


def _snek_assertion(exception: Record, sites: SourceSites) -> Case:
    # The runner classified the original (not its bounded snapshot). Require a
    # visible assertion somewhere to rule out cancellation/leak pseudo-failures.
    todo = [exception]
    evidence: set[str] = set()
    while todo:
        leaf = todo.pop()
        if members := leaf.get("exceptions"):
            todo.extend(members)
            continue
        if leaf.get("qualified_type") != SNEK_ASSERTION:
            continue
        frames = leaf.get("traceback", [])
        if any(
            f["function"] == "_task_leak_result" or sites.in_fixture(f) for f in frames
        ):
            return "incidental", []
        if not frames or Path(frames[-1]["file"]).name != TEST:
            continue
        origin = frames[-1]["line"]
        if (
            origin in sites.withs
            and not leaf.get("cause")
            and timeout_diagnostic(leaf.get("context") or {})
        ):
            # Wrong-type rejection wrapping a timeout is not a detection. A
            # regex mismatch on an expected timeout has an explicit cause.
            return "timeout", []
        evidence.add("assert_raises" if origin in sites.raises else "assertion_failure")
    if not evidence:
        return "incidental", []
    if exception.get("exceptions"):
        evidence.add("pure_group")
    return "assertion", sorted(evidence)


def snek_case(item: Record, sites: SourceSites) -> Case:
    if item.get("fixture_teardown_failures") or item.get("background_failures"):
        return "incidental", []
    status = item["status"]
    if status == "passed":
        return "pass", []
    if status in {"skipped", "expected_failure", "unexpected_pass"}:
        return "skipped", []
    exception = item.get("exception") or {}
    if timeout_diagnostic(exception):
        return "timeout", []
    if status == "failed":
        return _snek_assertion(exception, sites)
    return "incidental", []


def pytest_case(phases: list[Record]) -> Case:
    if any(p["xfail"] or p["status"] == "skipped" for p in phases):
        return "skipped", []
    if any(p["status"] != "passed" for p in phases if p["phase"] != "call"):
        return "incidental", []
    call = next(p for p in phases if p["phase"] == "call")
    if call["status"] == "passed":
        return "pass", []
    ex = call["exception"] or {}
    if ex.get("timeout"):
        return "timeout", []
    if ex.get("assertion_kinds") and not ex.get("other_leaf_types"):
        evidence = cast("list[str]", ex["assertion_kinds"])
        return "assertion", [*evidence, "pure_group"] if ex["group"] else evidence
    return "incidental", []


class InvalidReportError(ValueError):
    """The report does not describe the requested plan or complete lifecycles."""


def _pytest_cases(names: list[str], report: Record) -> list[Case]:
    phases: dict[str, list[Record]] = defaultdict(list)
    for phase in report["phases"]:
        phases[phase["name"]].append(phase)
    if set(phases) != set(names):
        msg = "missing_or_extra_reports"
        raise InvalidReportError(msg)
    for name in names:
        stages = [p["phase"] for p in phases[name]]
        setup_ok = phases[name][0]["status"] == "passed"
        if stages != (
            ["setup", "call", "teardown"] if setup_ok else ["setup", "teardown"]
        ):
            msg = "incomplete_test_lifecycle"
            raise InvalidReportError(msg)
    return [pytest_case(phases[name]) for name in names]


def _selectors(report: Record, *, pytest: bool, collect: bool) -> list[str]:
    if pytest:
        names = report["selected"]
    else:
        if report["kind"] != ("collection" if collect else "test_run"):
            msg = (report.get("error") or {}).get("category", "report_kind")
            raise InvalidReportError(msg)
        names = [entry["name"] for entry in report["tests"]]
    if (
        not isinstance(names, list)
        or not names
        or not all(isinstance(n, str) and n.startswith(TEST + "::") for n in names)
    ):
        msg = "no_or_unrecognized_selectors"
        raise InvalidReportError(msg)
    return cast("list[str]", names)


def _classify_report(
    run: Record, report: Record, sites: SourceSites, *, pytest: bool, collect: bool
) -> None:
    code = run["command"]["exit_code"]
    names = _selectors(report, pytest=pytest, collect=collect)
    run["selectors"] = names
    if len(set(names)) != len(names):
        msg = "duplicate_selectors"
        raise InvalidReportError(msg)
    global_issue = (
        bool(report["collection_issues"])
        if pytest
        else not collect
        and bool(report["session_teardown_failed"] or report["run_teardown_failed"])
    )
    if collect:
        run.update(
            status="collected" if code == 0 and not global_issue else "invalid",
            reason="collection",
        )
        return
    if code not in (0, TEST_FAILURE):
        msg = "runner_exit"
        raise InvalidReportError(msg)
    if pytest:
        cases = _pytest_cases(names, report)
    else:
        if report["stopped_early"] or report["selected_tests"] != len(names):
            msg = "incomplete_selected_plan"
            raise InvalidReportError(msg)
        cases = [snek_case(entry, sites) for entry in report["tests"]]
    run["cases"] = [
        {"selector": name, "status": status, "evidence": evidence}
        for name, (status, evidence) in zip(names, cases, strict=True)
    ]
    if global_issue:
        run.update(
            status="invalid" if pytest else "incidental",
            reason="collection_issue" if pytest else "global_teardown",
        )
    else:
        _summarize(run, {status for status, _ in cases}, code)


def _summarize(run: Record, statuses: set[str], code: int) -> None:
    if "assertion" in statuses and code == TEST_FAILURE:
        run.update(status="assertion", reason="assertion_candidate")
    elif "timeout" in statuses:
        run.update(status="timeout", reason="reported_timeout")
    elif "skipped" in statuses and "incidental" not in statuses:
        run.update(status="skipped", reason="skip_or_xfail")
    elif code == 0 and statuses == {"pass"}:
        run.update(status="pass", reason="all_cases_passed")
    else:
        run.update(status="incidental", reason="non_assertion_failure")


def classify(
    run: Record, raw: object, sites: SourceSites, *, pytest: bool, collect: bool
) -> None:
    if run["command"]["timed_out"]:
        run.update(status="timeout", reason="wall_deadline")
        return
    if not isinstance(raw, dict) or raw.get("schema_version") != REPORT_VERSION:
        run.update(status="invalid", reason="missing_or_invalid_report")
        return
    report = cast("Record", raw)
    if report.get("exit_code") != run["command"]["exit_code"]:
        run.update(status="invalid", reason="report_exit_code_mismatch")
        return
    try:
        _classify_report(run, report, sites, pytest=pytest, collect=collect)
    except InvalidReportError as error:
        run.update(status="invalid", reason=str(error))
    except (
        AttributeError,
        KeyError,
        TypeError,
        IndexError,
        StopIteration,
        RecursionError,
        ValueError,
    ) as error:
        run.update(status="invalid", reason=f"malformed_report: {error}")
