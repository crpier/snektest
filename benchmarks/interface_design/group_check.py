"""Post hoc check for isolated assertions hidden inside TaskGroup exceptions."""

lazy import json
lazy import sys
lazy from pathlib import Path
lazy from tempfile import TemporaryDirectory

lazy from pydantic import BaseModel

lazy from .evaluate import run
lazy from .guides import STUDY
lazy from .prepare import TEST, invoke, prepare
lazy from .subjects import variants

# JSON v1 doesn't indicate whether a group at the diagnostic cap was clipped.
# Fail closed: omitted siblings might not be assertions.
_GROUP_LIMIT = 100


class Failure(BaseModel):
    qualified_type: str
    exceptions: list[Failure]

    def only_assertions(self) -> bool:
        if self.qualified_type == "snektest.models.AssertionFailure":
            return True
        return (
            self.qualified_type in {"ExceptionGroup", "BaseExceptionGroup"}
            and 0 < len(self.exceptions) < _GROUP_LIMIT
            and all(child.only_assertions() for child in self.exceptions)
        )


class CaseResult(BaseModel):
    name: str
    status: str
    exception: Failure | None = None


class Report(BaseModel):
    tests: list[CaseResult]


class Session(BaseModel):
    task: str
    framework: str
    model: str
    arm: str
    checks: dict[str, dict[str, object]]


class Study(BaseModel):
    sessions: list[Session]


def grouped(folder: Path, extras: Path, source: str, selector: str) -> list[str]:
    (folder / "subject.py").write_text(source)
    (folder / "hits").unlink(missing_ok=True)
    code, stdout = invoke(
        folder, extras, [sys.executable, "-m", "snektest", "--json-output", selector]
    )
    if code != 1 or not (folder / "hits").exists():
        return []
    report = Report.model_validate_json(stdout)
    return [
        case.name
        for case in report.tests
        if case.status == "error"
        and case.exception is not None
        and case.exception.exceptions
        and case.exception.only_assertions()
    ]


def inspect_fault(session: Session, fault: str, extras: Path) -> str | None:
    name = f"{session.model}-{session.arm}.py.txt"
    source = STUDY / "attempts" / session.task / session.framework / name
    subjects = variants(
        session.task, "oracles" if session.task == "pool" else "recovery"
    )
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        prepare(folder, session.task, session.framework, extras)
        (folder / TEST).write_bytes(source.read_bytes())
        for selector in grouped(folder, extras, subjects[fault], TEST):
            clean = run(
                folder, extras, session.framework, subjects["reference"], selector
            )
            if (
                clean.status == "pass"
                and clean.names == [selector]
                and grouped(folder, extras, subjects[fault], selector) == [selector]
            ):
                return selector
    return None


def main() -> None:
    study = Study.model_validate_json((STUDY / "results.json").read_bytes())
    extras = Path(sys.argv[1]).resolve()
    for session in study.sessions:
        for fault, check in session.checks.items():
            if check["signal"] == "incidental":
                selector = inspect_fault(session, fault, extras)
                print(
                    json.dumps(
                        {
                            **session.model_dump(exclude={"checks"}),
                            "fault": fault,
                            "isolated_group": selector,
                        }
                    )
                )


if __name__ == "__main__":
    main()
