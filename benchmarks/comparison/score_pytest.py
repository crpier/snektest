"""Observe live pytest call exceptions without modifying consumer tests."""

lazy import json
lazy import os
lazy import sys
lazy from collections.abc import Generator
lazy from importlib import import_module
lazy from pathlib import Path
lazy from types import CodeType
lazy from typing import Any

lazy from benchmarks.interface_design.prepare import TEST

# This plugin is loaded only by the optional, pinned pytest invocation. The
# repository's core development environment need not install pytest.
_pytest = import_module("pytest")
_RAISES_EXIT = import_module("_pytest.raises").RaisesExc.__exit__.__code__
_TEST_FILE = Path.cwd() / TEST
_MONITOR = sys.monitoring
_WRONG_TYPES: dict[int, BaseException] = {}
_PHASES: list[dict[str, Any]] = []
_COLLECTION_ERRORS: list[dict[str, str]] = []
_TOOL_ID: int | None = None


def _observe_raises_exit(code: CodeType, _offset: int, result: object) -> None:
    # On a wrong type, RaisesExc returns False and leaves no CM traceback
    # frame. Observe that exact branch, including within a TaskGroup.
    if result is False:
        frame = sys._getframe(1)  # noqa: SLF001 -- callback's caller is the monitored function
        if frame.f_code is code and frame.f_locals["self"]._just_propagate:  # noqa: SLF001 -- pinned pytest branch
            exc = frame.f_locals["exc_val"]
            _WRONG_TYPES[id(exc)] = exc


def pytest_sessionstart(session: Any) -> None:
    global _TOOL_ID  # noqa: PLW0603 -- pytest session owns this process-local monitor
    _PHASES.clear()
    _COLLECTION_ERRORS.clear()
    _WRONG_TYPES.clear()
    if session.config.option.collectonly:
        return
    for tool_id in (4, 3):
        if _MONITOR.get_tool(tool_id) is None:
            _MONITOR.use_tool_id(tool_id, "head2head.raises")
            _TOOL_ID = tool_id
            _MONITOR.register_callback(
                tool_id, _MONITOR.events.PY_RETURN, _observe_raises_exit
            )
            return
    msg = "no sys.monitoring tool slot for pytest.raises evidence"
    raise RuntimeError(msg)


@_pytest.hookimpl(wrapper=True)
def pytest_runtest_call() -> Generator[None, Any, Any]:
    tool_id = _TOOL_ID
    if tool_id is None:
        msg = "missing pytest.raises monitor for call phase"
        raise RuntimeError(msg)
    _WRONG_TYPES.clear()
    _MONITOR.set_local_events(tool_id, _RAISES_EXIT, _MONITOR.events.PY_RETURN)
    try:
        return (yield)
    finally:
        _MONITOR.set_local_events(tool_id, _RAISES_EXIT, 0)


def _assertion_origin(exc: BaseException) -> str | None:
    tb = exc.__traceback__
    if tb is None:
        return None
    while tb.tb_next is not None:
        tb = tb.tb_next
    code = tb.tb_frame.f_code
    if code.co_filename == _RAISES_EXIT.co_filename:
        return "raises_match_or_check"
    if Path(code.co_filename).absolute() == _TEST_FILE:
        return "assertion_error"
    return None


def _exception(exc: BaseException) -> dict[str, Any]:
    pending = [exc]
    visited: set[int] = set()
    assertions: set[str] = set()
    others: set[str] = set()
    is_timeout = False
    while pending:
        member = pending.pop()
        if id(member) in visited:
            continue
        visited.add(id(member))
        if isinstance(member, BaseExceptionGroup):
            pending.extend(reversed(member.exceptions))
            continue
        cls = type(member)
        name = f"{cls.__module__}.{cls.__qualname__}"
        if isinstance(member, TimeoutError):
            is_timeout = True
            others.add(name)
        elif _WRONG_TYPES.get(id(member)) is member:
            assertions.add("raises_wrong_type")
        elif isinstance(member, _pytest.fail.Exception):
            assertions.add("pytest_fail")
        elif (
            isinstance(member, AssertionError)
            and (origin := _assertion_origin(member)) is not None
        ):
            assertions.add(origin)
        else:
            others.add(name)
    return {
        "type": f"{type(exc).__module__}.{type(exc).__qualname__}",
        "group": isinstance(exc, BaseExceptionGroup),
        "assertion_kinds": sorted(assertions),
        "other_leaf_types": sorted(others),
        "timeout": is_timeout,
    }


@_pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_makereport(call: Any) -> Generator[None, Any, Any]:
    report = yield
    try:
        exc = call.excinfo.value if call.excinfo is not None else None
        _PHASES.append(
            {
                "name": report.nodeid,
                "phase": report.when,
                "status": report.outcome,
                "xfail": hasattr(report, "wasxfail"),
                "exception": _exception(exc) if exc is not None else None,
            }
        )
        return report
    finally:
        if call.when == "call":
            _WRONG_TYPES.clear()


def pytest_collectreport(report: Any) -> None:
    if not report.passed:
        _COLLECTION_ERRORS.append({"name": report.nodeid, "status": report.outcome})


def pytest_sessionfinish(session: Any, exitstatus: int) -> None:
    global _TOOL_ID  # noqa: PLW0603 -- retire the process-local session monitor
    if _TOOL_ID is not None:
        _MONITOR.clear_tool_id(_TOOL_ID)
        _MONITOR.free_tool_id(_TOOL_ID)
        _TOOL_ID = None
    Path(os.environ["HEAD2HEAD_PYTEST_REPORT"]).write_text(
        json.dumps(
            {
                "schema_version": 1,
                "framework_version": _pytest.__version__,
                "exit_code": int(exitstatus),
                "selected": [item.nodeid for item in session.items],
                "collection_issues": _COLLECTION_ERRORS,
                "phases": _PHASES,
            }
        ),
        encoding="utf-8",
    )
