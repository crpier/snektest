"""Fresh checkpoint experiment: test discovery without prescribed schedules."""

lazy import shutil
lazy import sys
lazy from pathlib import Path
lazy from tempfile import TemporaryDirectory

lazy from .async_study import STUDY as PREVIOUS
lazy from .async_study import check_classification, observe
lazy from .panel import Panel
lazy from .prepare import ROOT, SCENARIOS, invoke, prepare
lazy from .static_checks import diagnostic
lazy from .subjects import variants

STUDY = ROOT / "fresh"
CHECKPOINT_CASES = 3
TASKS = ("credits", "updates")
ARMS = ("example", "behavior", "fresh")


def setup(folder: Path, task: str, arm: str) -> None:
    prepare(folder, task, "classic", folder)
    guide = (STUDY / "base.md").read_text() + "\n" + (STUDY / f"{arm}.md").read_text()
    (folder / "GUIDE.md").write_text(guide)
    if arm != "example":
        helpers = PREVIOUS / "helpers"
        shutil.copyfile(helpers / "_managed.py.txt", folder / "_managed.py")
        source = (
            STUDY / "probe.py.txt" if arm == "fresh" else helpers / "behavior.py.txt"
        )
        shutil.copyfile(source, folder / "probe.py")


def examples() -> None:
    for arm in ARMS:
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            setup(folder, "credits", arm)
            header = "" if arm == "example" else "from probe import assert_blocked\n"
            printer = (STUDY / "printer.py.txt").read_text()
            example = (STUDY / f"{arm}.md").read_text().rsplit("\n\n", 1)[1]
            source = header + printer + example
            if (
                diagnostic(folder, folder, source) != "accepted"
                or observe(folder, variants("credits", "oracles")["reference"]).status
                != "pass"
            ):
                raise RuntimeError(arm)
            ty = str(Path(sys.executable).with_name("ty"))
            code, output = invoke(
                folder, folder, [ty, "check", "--python", sys.executable, "."]
            )
            if code:
                raise RuntimeError(output)
            result = "job" if arm == "example" else "job.completes()"
            wrong = source.replace(
                f'assert_eq(await {result}, "printed")', f"number(await {result})"
            )
            wrong += "\n\ndef number(value: int) -> None:\n    pass\n"
            if diagnostic(folder, folder, wrong) != "invalid-argument-type":
                raise RuntimeError(arm, "result type")
            if arm == "fresh":
                check = (STUDY / "checkpoints.py.txt").read_text()
                if diagnostic(folder, folder, check) != "accepted":
                    raise RuntimeError(arm, "invalid checkpoint control")
                actual = observe(folder, variants("credits", "oracles")["reference"])
                if actual.status != "pass" or len(actual.names) != CHECKPOINT_CASES:
                    raise RuntimeError(arm, actual)


def controls() -> None:
    check_classification()
    examples()
    for task in TASKS:
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            setup(folder, task, "example")
            body = (SCENARIOS / task / "positive.py.txt").read_text()
            if diagnostic(folder, folder, body) != "accepted":
                raise RuntimeError(task)
            subjects = variants(task, "oracles")
            clean = observe(folder, subjects.pop("reference"))
            if clean.status != "pass" or len(clean.names) != 1:
                raise RuntimeError(task, clean)
            for name, source in subjects.items():
                changed = observe(folder, source, clean.names[0])
                if (
                    changed.names != clean.names
                    or not changed.reached
                    or changed.status not in {"group", "assertion"}
                ):
                    raise RuntimeError(task, name, changed)
            print(f"{task}: verified {len(subjects)} faults")


PANEL = Panel(
    __doc__ or "Fresh checkpoint study",
    61483,
    TASKS,
    ARMS,
    setup,
    controls,
    tuple(("fresh", arm, "score") for arm in ARMS[:-1]),
    skill_family="fresh",
)
assignments = PANEL.assignments

if __name__ == "__main__":
    PANEL.main()
