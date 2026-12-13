"""Calibrate comparison scoring on trusted synthetic inputs and scenario witnesses."""

lazy import json
lazy import sys
lazy from pathlib import Path
lazy from tempfile import TemporaryDirectory
lazy from typing import Literal

lazy import snektest
lazy from benchmarks.interface_design.prepare import CONFIG, PYTEST, SCENARIOS, TEST
lazy from benchmarks.interface_design.subjects import variants

lazy from .guidance_checks import guidance_checks
lazy from .score import Trial, command, stable_reference

CONTROLS = Path(__file__).resolve().with_name("controls")
WITNESSES = (
    ("auth", "oracles", "witness", None),
    ("repo", "oracles", "oracles", None),
    ("pool", "oracles", "oracles", None),
    ("stockroom", "oracles", "positive", "test_transfers"),
    ("lanes", "oracles", "positive", "test_reservations"),
    ("updates", "oracles", "positive", "test_contract"),
    ("repo", "recovery", "recovery", None),
)
EXPECTED_MUTANTS = 26
WALL_TIMEOUT = 3.0

REFERENCE = "def actual() -> int: return 1\ndef touch() -> None: pass\n"
HIT = """\
lazy from pathlib import Path


def touch() -> None:
    with Path("hits").open("a", encoding="utf-8") as stream:
        stream.write("1\\n")
"""
MUTANT = HIT + "\ndef actual() -> int:\n    touch()\n    return 2\n"

type Framework = Literal["pytest", "snektest"]


def expect(label: str, observed: object, expected: object) -> None:
    if observed != expected:
        msg = f"{label}: expected {expected!r}, got {observed!r}"
        raise RuntimeError(msg)


def config(framework: Framework) -> bytes:
    return (CONFIG + (PYTEST if framework == "pytest" else "")).encode()


def witness_checks(scratch: Path) -> None:
    count = 0
    for task, group, name, test in WITNESSES:
        source = (SCENARIOS / task / f"{name}.py.txt").read_bytes()
        for variant, subject in variants(task, group).items():
            mutant = variant != "reference"
            count += int(mutant)
            with TemporaryDirectory(prefix="witness-", dir=scratch) as root:
                folder = Path(root)
                (folder / "subject.py").write_text(subject, encoding="utf-8")
                (folder / "witness.py").write_bytes(source)
                run = command(
                    folder,
                    [
                        sys.executable,
                        "-B",
                        "-m",
                        "benchmarks.comparison.controls.witness",
                        *([test] if test is not None else []),
                    ],
                    5.0,
                )
                hits = folder / "hits"
                markers = (
                    hits.read_text(encoding="utf-8").splitlines()
                    if hits.exists()
                    else []
                )
                label = f"{task}/{group}/{variant}"
                expect(label, run["timed_out"], expected=False)
                expect(label, run["exit_code"], int(mutant))
                expect(label, run["stdout"].strip(), "assertion" if mutant else "pass")
                expect(label, set(markers), {"1"} if mutant else set())
    expect("witness count", count, EXPECTED_MUTANTS)
    print(f"Witnesses: {count} mutants rejected after a hit; all 7 references clean.")


def classification_source(framework: Framework, *, classic: bool) -> bytes:
    parts = dict.fromkeys(
        ("test", "setup_arg", "teardown_arg", "register", "leak_test"), ""
    )
    if framework == "pytest":
        parts.update(
            imports="lazy import pytest\nlazy from pytest import raises, skip, xfail",
            check_def="def check(value: int) -> None:\n    assert value == 1",
            test="",
            fixture="pytest.fixture",
            setup_arg="broken_setup: None",
            teardown_arg="broken_teardown: None",
            setup_load="pass",
            teardown_load="pass",
            parameter_test='@pytest.mark.parametrize("value", [2], ids=["one"])\n',
        )
    else:
        parts.update(
            imports=(
                "lazy from snektest import assert_eq, assert_raises as raises, fixture, skip, test, xfail\n"
                + (
                    "lazy from snektest import Param, load_fixture"
                    if classic
                    else "lazy from snektest import cases"
                )
            ),
            check_def="def check(value: int) -> None:\n    assert_eq(value, 1)",
            test="@test()\n",
            fixture="fixture",
            setup_load="load_fixture(broken_setup())" if classic else "broken_setup()",
            teardown_load="load_fixture(broken_teardown())"
            if classic
            else "broken_teardown()",
            parameter_test='@test([Param(2, "one")])\n' if classic else "@cases\n",
            register="" if classic else '\ntest_param.case("one", 2)\n',
            leak_test="""\
@test()
async def test_task_leak() -> None:
    touch()
    asyncio.create_task(asyncio.sleep(50))
""",
        )
    return (
        (CONTROLS / "classification.py.txt")
        .read_text(encoding="utf-8")
        .format(**parts)
        .encode()
    )


def classification_checks(
    scratch: Path, framework: Framework, *, classic: bool
) -> None:
    native_groups = framework == "pytest" or not classic
    statuses = {
        "plain": "assertion",
        "missing": "assertion",
        "regex": "assertion",
        "wrong_type": "assertion",
        "incidental": "incidental",
        "group": "assertion" if native_groups else "incidental",
        "group_wrong_type": "assertion" if native_groups else "incidental",
        "mixed": "incidental",
        "timeout_in_raises": "timeout",
        "setup": "incidental",
        "teardown": "incidental",
        "skipped": "skipped",
        "xfail": "skipped",
        "param[one]": "assertion",
    }
    if framework == "snektest":
        statuses["task_leak"] = "incidental"
    evidence = {"missing": "assert_raises", "regex": "assert_raises"}
    if framework == "pytest":
        evidence.update(
            missing="pytest_fail",
            regex="raises_match_or_check",
            wrong_type="raises_wrong_type",
        )
    if native_groups:
        evidence.update(group="pure_group", group_wrong_type="pure_group")
    trial = Trial(
        scratch,
        framework,
        config(framework),
        classification_source(framework, classic=classic),
        REFERENCE,
    )
    collected = trial.observe(REFERENCE, collect=True)
    expect(f"{framework} collection", collected["status"], "collected")
    selectors = [f"{TEST}::test_{name}" for name in statuses]
    expect(
        f"{framework} collected selectors", set(collected["selectors"]), set(selectors)
    )
    for (name, status), selector in zip(statuses.items(), selectors, strict=True):
        observed = trial.observe(MUTANT, selector)
        label = f"{framework}/{name}"
        expect(label, observed["selectors"], [selector])
        expect(label, observed["status"], status)
        if (token := evidence.get(name)) is not None:
            actual = observed["cases"][0]["evidence"]
            expect(f"{label} evidence {actual}", token in actual, expected=True)
    print(f"{framework}: {len(selectors)} isolated classifications verified.")


def probe_checks(scratch: Path, framework: Framework, *, classic: bool) -> None:
    imports = "lazy from subject import actual\n"
    decorator = ""
    if framework == "snektest":
        imports += "lazy from snektest import assert_eq, assert_in, test\n"
        decorator = "@test()\n" if classic else "@test\n"
    plain = (
        "assert_eq(actual(), 1)" if classic and decorator else "assert actual() == 1"
    )
    broad = (
        "assert_in(actual(), (1, 2))"
        if classic and decorator
        else "assert actual() in (1, 2)"
    )
    later = "assert_eq(prior, 1)" if classic and decorator else "assert prior == 1"
    header = f"{imports}\n{decorator}def test_behavior() -> None:\n"
    probes = {
        "meaningful": (plain, MUTANT, "assertion"),
        "vacuous": (broad, MUTANT, "survived"),
        "no_marker": (plain, REFERENCE.replace("return 1", "return 2"), "unreached"),
        "application_error": (
            plain,
            HIT
            + "\ndef actual():\n    touch()\n    raise ValueError('not an assertion')\n",
            "incidental",
        ),
        "application_assertion": (
            plain,
            HIT
            + "\ndef actual():\n    touch()\n    raise AssertionError('application invariant')\n",
            "incidental",
        ),
        "wall_timeout": (
            plain,
            HIT
            + "\nlazy import time\ndef actual():\n    touch()\n    time.sleep(30)\n    return 2\n",
            "timeout",
        ),
        "suite_only": (
            f"global prior\n    prior = actual()\n\n{decorator}def test_after() -> None:\n    {later}",
            MUTANT,
            "not_reproduced",
        ),
    }
    for name, (body, mutant, signal) in probes.items():
        label = f"{framework}/{name}"
        trial = Trial(
            scratch,
            framework,
            config(framework),
            f"{header}    {body}\n".encode(),
            REFERENCE,
            mutant_timeout=WALL_TIMEOUT,
        )
        first = trial.observe(REFERENCE)
        stable, reason = stable_reference(first, trial.observe(REFERENCE))
        expect(f"{label} stable reference ({reason})", stable, expected=True)
        observed = trial.probe(mutant, first["selectors"])
        expect(label, observed["signal"], signal)
        exact = f"{TEST}::test_behavior" if signal == "assertion" else None
        expect(f"{label} witness", observed["witness"], exact)
        if name == "wall_timeout":
            expect(
                label,
                observed["reached"] and observed["full"]["command"]["timed_out"],
                expected=True,
            )
    print(f"{framework}: {len(probes)} mutation probe controls verified.")


def auth_source(framework: Framework, *, classic: bool) -> bytes:
    if framework == "pytest":
        imports = "lazy import pytest"
        decorator = '@pytest.mark.parametrize("row", rows, ids=[f"row-{i}" for i in range(len(rows))])\n'
        check = "assert observed is wanted"
        register = ""
    elif classic:
        imports = "lazy from snektest import Param, assert_is, test"
        decorator = '@test([Param(row, f"row-{i}") for i, row in enumerate(rows)])\n'
        check = "assert_is(observed, wanted)"
        register = ""
    else:
        imports = "lazy from snektest import cases"
        decorator = "@cases\n"
        check = "assert observed is wanted"
        register = (
            '\nfor i, row in enumerate(rows):\n    test_auth.case(f"row-{i}", row)\n'
        )
    return (
        (CONTROLS / "auth.py.txt")
        .read_text(encoding="utf-8")
        .format(
            imports=imports,
            test=decorator,
            check=check,
            register=register,
        )
        .encode()
    )


def workspace_snapshot(work: Path) -> dict[Path, bytes]:
    return {
        path.relative_to(work): path.read_bytes()
        for path in work.rglob("*")
        if path.is_file()
    }


def cli_check(scratch: Path, *, classic: bool) -> None:
    jobs = [
        ("job00", "pytest", auth_source("pytest", classic=classic)),
        ("job01", "snektest", auth_source("snektest", classic=classic)),
        (
            "job02",
            "pytest",
            b'invalid: int = "strict ty rejects this"\n\ndef test_vacuous() -> None: pass\n',
        ),
        ("job03", "pytest", b"def test_unrequested() -> None: pass\n"),
    ]
    plan = [
        {"id": job, "task": "auth", "framework": framework, "rep": i + 1}
        for i, (job, framework, _) in enumerate(jobs)
    ]
    (scratch / "jobs.json").write_text(json.dumps(plan), encoding="utf-8")
    work = scratch / "work"
    for job, framework, source in jobs:
        workspace = work / job
        workspace.mkdir(parents=True)
        (workspace / TEST).write_bytes(source)
        (workspace / "pyproject.toml").write_bytes(
            CONFIG.encode() + (PYTEST.encode() if framework == "pytest" else b"")
        )
        # Fresh replays must not import these files from submissions.
        for name in ("subject.py", "conftest.py"):
            (workspace / name).write_text(
                'raise RuntimeError("replayed in submission workspace")\n',
                encoding="utf-8",
            )
    before = workspace_snapshot(work)
    with TemporaryDirectory(prefix="score-cli-", dir=scratch) as root:
        for batch in (["job00", "job01"], ["job02"]):
            result = command(
                Path(root),
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "benchmarks.comparison.score",
                    str(scratch),
                    *batch,
                ],
                60.0,
            )
            expect(f"score {batch} deadline", result["timed_out"], expected=False)
            expect(
                f"score {batch} ({result['stderr']} {result['stdout']})",
                result["exit_code"],
                0,
            )
    expect(
        "submission workspace unchanged",
        workspace_snapshot(work) == before,
        expected=True,
    )
    scores = scratch / "scores"
    expect(
        "explicit score IDs",
        {p.stem for p in scores.glob("*.json")},
        {"job00", "job01", "job02"},
    )
    for job, expected in (
        ("job00", ("scored", 36, 1, "pass", "pass")),
        ("job01", ("scored", 36, 1, "pass", "pass")),
        ("job02", ("scored", 1, 0, "diagnostics", "fail")),
    ):
        score = json.loads((scores / f"{job}.json").read_bytes())
        actual = (
            score["status"],
            score["case_count"],
            score["score"],
            score["strict_ty"]["status"],
            score["lifecycle_audit"]["status"],
        )
        expect(f"score {job}", actual, expected)
    print(
        "Score CLI: explicit batches, both frameworks, type/audit independence, work unchanged."
    )


def main() -> None:
    classic = not hasattr(snektest, "cases")
    with TemporaryDirectory(prefix="comparison-check-") as temporary:
        scratch = Path(temporary)
        witness_checks(scratch)
        for framework in ("pytest", "snektest"):
            classification_checks(scratch, framework, classic=classic)
            probe_checks(scratch, framework, classic=classic)
        cli_check(scratch, classic=classic)
        guidance_checks(scratch, classic=classic)


if __name__ == "__main__":
    main()
