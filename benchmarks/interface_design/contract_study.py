"""Compare stock observations, a behavioral checklist and typed contracts."""

lazy import shutil
lazy import sys
lazy from pathlib import Path
lazy from tempfile import TemporaryDirectory

lazy from .async_study import check_classification, observe
lazy from .panel import Panel
lazy from .prepare import ROOT, SCENARIOS, invoke, prepare
lazy from .static_checks import diagnostic
lazy from .subjects import variants

STUDY = ROOT / "contracts"
TASKS = ("stockroom", "lanes")
ARMS = ("stock", "checklist", "helpers")
CONTROL_CASES = 3


def setup(folder: Path, task: str, arm: str) -> None:
    prepare(folder, task, "classic", folder)
    parts = ["base"]
    if arm != "stock":
        parts.append("checklist")
    if arm == "helpers":
        shutil.copyfile(STUDY / "probe.py.txt", folder / "probe.py")
        parts.append("helpers")
    else:
        parts.append("manual")
    guide = "\n".join((STUDY / f"{part}.md").read_text() for part in parts)
    (folder / "GUIDE.md").write_text(guide)


def check_helpers() -> None:
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        setup(folder, "stockroom", "helpers")
        for arm in ("manual", "helpers"):
            header = (
                "from probe import assert_unchanged, assert_conserved\n"
                if arm == "helpers"
                else ""
            )
            example = (STUDY / f"{arm}.md").read_text().split("\n\n", 1)[1]
            program = header + (STUDY / "board.py.txt").read_text() + example
            if (
                diagnostic(folder, folder, program) != "accepted"
                or observe(folder, "").status != "pass"
            ):
                raise RuntimeError(arm)
        suite = (STUDY / "controls.py.txt").read_text()
        if diagnostic(folder, folder, suite) != "accepted":
            raise RuntimeError(STUDY / "controls.py.txt")
        ty = str(Path(sys.executable).with_name("ty"))
        code, output = invoke(
            folder, folder, [ty, "check", "--python", sys.executable, "."]
        )
        if code:
            raise RuntimeError(output)
        actual = observe(folder, "")
        if actual.status != "pass" or len(actual.names) != CONTROL_CASES:
            raise RuntimeError(actual)
        for expression in (
            "assert_unchanged(lambda: [1])",
            "assert_unchanged(lambda: (1, [2]))",
            "assert_unchanged(lambda arg: arg)",
            'assert_conserved(lambda: "two")',
            "assert_conserved(lambda: 0.25)",
        ):
            source = f"from probe import assert_unchanged, assert_conserved\nwith {expression}:\n    pass\n"
            if diagnostic(folder, folder, source) != "invalid-argument-type":
                raise RuntimeError(expression)


def controls() -> None:
    check_classification()
    check_helpers()
    for task in TASKS:
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            setup(folder, task, "stock")
            body = (SCENARIOS / task / "positive.py.txt").read_text()
            if diagnostic(folder, folder, body) != "accepted":
                raise RuntimeError(task)
            subjects = variants(task, "oracles")
            traces = variants(task, "oracles", activate=False)
            clean = observe(folder, subjects.pop("reference"))
            if clean.status != "pass" or len(clean.names) != 1:
                raise RuntimeError(task, clean)
            for name, source in subjects.items():
                trace = observe(folder, traces[name], clean.names[0])
                changed = observe(folder, source, clean.names[0])
                if (
                    trace.names != clean.names
                    or trace.status != "pass"
                    or not trace.reached
                    or changed.names != clean.names
                    or not changed.reached
                    or changed.status not in {"group", "assertion"}
                ):
                    raise RuntimeError(task, name, trace, changed)
            print(f"{task}: verified {len(subjects)} clean traces and faults")


PANEL = Panel(
    __doc__ or "Behavioral contract study",
    82017,
    TASKS,
    ARMS,
    setup,
    controls,
    tuple(
        (focus, reference, metric)
        for focus, reference in (
            ("checklist", "stock"),
            ("helpers", "checklist"),
            ("helpers", "stock"),
        )
        for metric in ("score", "discovery")
    ),
    skill_family="contracts",
    trace=True,
)


if __name__ == "__main__":
    PANEL.main()
