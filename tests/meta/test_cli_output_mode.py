"""Final report mode through the real CLI, including pre-config failures."""

import json
import os
import subprocess
import sys
from pathlib import Path

from snektest import (
    assert_eq,
    assert_in,
    assert_not_in,
    cases,
    temporary_directory,
    test,
)

_JSON_CONFIG = "[tool.snektest]\njson_output = true\n"
_BAD_CONFIG = _JSON_CONFIG + "unknown = true\n"


def _project(directory: Path, config: str) -> None:
    _ = (directory / "pyproject.toml").write_text(config, encoding="utf-8")
    _ = (directory / "test_sample.py").write_text(
        "from snektest import test\n\n@test\ndef test_sample_examples() -> None:\n"
        "    print('sample output')\n",
        encoding="utf-8",
    )


def _cli(
    directory: Path, *args: str, embedded: bool = False, runner_error: bool = False
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["UV_CACHE_DIR"] = env.get("UV_CACHE_DIR", str(directory / "uv-cache"))
    env["XDG_CACHE_HOME"] = str(directory / "cache")
    launcher = ["-m", "snektest"]
    if embedded or runner_error:
        runner = "asyncio.run"
        setup = ""
        if runner_error:
            setup = "def fail_before_await(coroutine):\n    raise RuntimeError('runner failed')\n"
            runner = "fail_before_await"
        launcher = [
            "-c",
            "import asyncio, sys\nfrom snektest.cli import main_inner\n"
            + setup
            + f"sys.exit(main_inner(async_runner={runner}, argv=sys.argv[2:]))",
            "--no-json-output",  # Not part of argv passed to main_inner.
        ]
    return subprocess.run(
        [sys.executable, *launcher, "--no-cache", *args],
        cwd=directory,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )


@cases(mark="slow")
def test_existing_progress_sidecar_keeps_original_error(
    config: str, flags: tuple[str, ...], *, json_mode: bool, embedded: bool = False
) -> None:
    directory = temporary_directory()
    _project(directory, config)
    sidecar = directory / "progress.jsonl"
    _ = sidecar.write_text("existing evidence\n", encoding="utf-8")

    completed = _cli(
        directory, *flags, "--progress-output", sidecar.name, embedded=embedded
    )

    assert_eq(completed.returncode, 2)
    assert_eq(sidecar.read_text(encoding="utf-8"), "existing evidence\n")
    message = "Could not create lifecycle progress output"
    if json_mode:
        document = json.loads(completed.stdout)
        assert_eq(document["kind"], "error")
        assert_eq(document["error"]["category"], "configuration")
        assert_in(message, document["error"]["message"])
        assert_eq(completed.stderr, "")
    else:
        assert_in(message, completed.stdout + completed.stderr)
        assert_not_in('"schema_version"', completed.stdout)


test_existing_progress_sidecar_keeps_original_error.case(
    "configured-json", _JSON_CONFIG, (), json_mode=True
)
test_existing_progress_sidecar_keeps_original_error.case(
    "last-console", _JSON_CONFIG, ("--json-output", "--no-json-output"), json_mode=False
)
test_existing_progress_sidecar_keeps_original_error.case(
    "last-json", "", ("--no-json-output", "--json-output"), json_mode=True
)
test_existing_progress_sidecar_keeps_original_error.case(
    "invalid-config", _BAD_CONFIG, (), json_mode=False
)
test_existing_progress_sidecar_keeps_original_error.case(
    "embedded-argv", _JSON_CONFIG, (), json_mode=True, embedded=True
)


@cases(mark="slow")
def test_usage_error_uses_effective_output_mode(
    config: str, args: tuple[str, ...], message: str, *, json_mode: bool
) -> None:
    directory = temporary_directory()
    _project(directory, config)
    sidecar = directory / "progress.jsonl"

    completed = _cli(directory, "--progress-output", sidecar.name, *args)

    assert_eq(completed.returncode, 2)
    assert_eq(sidecar.exists(), False)
    if json_mode:
        document = json.loads(completed.stdout)
        assert_eq(document["kind"], "error")
        assert_eq(document["error"]["category"], "usage")
        assert_in(message, document["error"]["message"])
        assert_eq(completed.stderr, "")
    else:
        assert_in(message, completed.stdout + completed.stderr)
        assert_not_in('"schema_version"', completed.stdout)


test_usage_error_uses_effective_output_mode.case(
    "configured", _JSON_CONFIG, ("--unknown",), "Invalid option", json_mode=True
)
test_usage_error_uses_effective_output_mode.case(
    "last-console",
    _JSON_CONFIG,
    ("--json-output", "--unknown", "--no-json-output"),
    "Invalid option",
    json_mode=False,
)
test_usage_error_uses_effective_output_mode.case(
    "after-separator", "", ("--", "--json-output"), "Invalid option", json_mode=False
)
test_usage_error_uses_effective_output_mode.case(
    "backend-value", "", ("--backend", "--json-output"), "backend", json_mode=False
)
test_usage_error_uses_effective_output_mode.case(
    "invalid-info-action",
    _BAD_CONFIG,
    ("--version", "--json-output"),
    "Cannot combine informational commands",
    json_mode=True,
)
test_usage_error_uses_effective_output_mode.case(
    "info-after-unknown",
    _BAD_CONFIG,
    ("--unknown", "--no-json-output", "examples", "--json-output"),
    "Invalid option: `--unknown`",
    json_mode=True,
)
test_usage_error_uses_effective_output_mode.case(
    "keyword-value-before-unknown",
    _JSON_CONFIG,
    ("-k", "examples", "--unknown"),
    "Invalid option: `--unknown`",
    json_mode=True,
)


test_usage_error_uses_effective_output_mode.case(
    "backend-double-dash",
    "",
    ("--backend", "--", "--json-output"),
    "Unsupported async backend '--'; choose 'asyncio' or 'trio'",
    json_mode=True,
)


@cases(mark="slow")
def test_preparse_runner_error_uses_effective_output_mode(
    config: str, flags: tuple[str, ...], *, json_mode: bool
) -> None:
    directory = temporary_directory()
    _project(directory, config)

    completed = _cli(directory, *flags, runner_error=True)

    assert_eq(completed.returncode, 1)
    if json_mode:
        document = json.loads(completed.stdout)
        assert_eq(document["error"]["category"], "unexpected")
        assert_eq(document["error"]["message"], "runner failed")
        assert_eq(completed.stderr, "")
    else:
        assert_in(
            "Unexpected error: runner failed", completed.stdout + completed.stderr
        )
        assert_not_in('"schema_version"', completed.stdout)


test_preparse_runner_error_uses_effective_output_mode.case(
    "backend-double-dash", "", ("--backend", "--", "--json-output"), json_mode=True
)
test_preparse_runner_error_uses_effective_output_mode.case(
    "after-separator", "", ("--", "--json-output"), json_mode=False
)
test_preparse_runner_error_uses_effective_output_mode.case(
    "info-ignores-config", _JSON_CONFIG, ("--version",), json_mode=False
)


@test(mark="slow")
def test_malformed_config_uses_explicit_mode_and_preserves_progress() -> None:
    directory = temporary_directory()
    _project(directory, _BAD_CONFIG)
    sidecar = directory / "progress.jsonl"

    completed = _cli(
        directory, "--json-output", "-k", "examples", "--progress-output", sidecar.name
    )

    assert_eq(completed.returncode, 2)
    assert_eq(completed.stderr, "")
    document = json.loads(completed.stdout)
    assert_eq(document["error"]["category"], "configuration")
    assert_in("Unknown `tool.snektest` key", document["error"]["message"])
    events = [
        json.loads(line) for line in sidecar.read_text(encoding="utf-8").splitlines()
    ]
    assert_eq(events[0]["event"], "run_started")
    assert_eq(events[-1]["event"], "run_finished")
    assert_eq(events[-1]["status"], "error")
    assert_not_in("collection_started", [record["event"] for record in events])


@test(mark="slow")
def test_info_action_bypasses_config_and_progress() -> None:
    directory = temporary_directory()
    _project(directory, _BAD_CONFIG)
    sidecar = directory / "progress.jsonl"

    completed = _cli(directory, "--version", "--progress-output", sidecar.name)

    assert_eq(completed.returncode, 0)
    assert_eq(completed.stderr, "")
    assert_eq(completed.stdout.startswith("snektest "), True)
    assert_eq(sidecar.exists(), False)


@cases(mark="slow")
def test_successful_run_keeps_progress_out_of_final_report(
    flags: tuple[str, ...], *, json_mode: bool
) -> None:
    directory = temporary_directory()
    _project(directory, _JSON_CONFIG)
    sidecar = directory / "examples"  # An option operand, not an info action.

    completed = _cli(
        directory, *flags, "-s", "-k", "examples", "--progress-output", sidecar.name
    )

    assert_eq(completed.returncode, 0)
    assert_eq(completed.stderr, "")
    if json_mode:
        document = json.loads(completed.stdout)
        assert_eq(document["kind"], "test_run")
        assert_in("sample output", document["uncaptured_output"])
    else:
        assert_in("sample output", completed.stdout)
        assert_in("1 passed", completed.stdout)
        assert_not_in('"schema_version"', completed.stdout)
    events = [
        json.loads(line) for line in sidecar.read_text(encoding="utf-8").splitlines()
    ]
    assert_eq(events[0]["event"], "run_started")
    assert_in("test_finished", [record["event"] for record in events])
    assert_eq(events[-1]["event"], "run_finished")
    assert_eq(events[-1]["status"], "completed")


test_successful_run_keeps_progress_out_of_final_report.case(
    "configured-json", (), json_mode=True
)
test_successful_run_keeps_progress_out_of_final_report.case(
    "last-console", ("--json-output", "--no-json-output"), json_mode=False
)


@cases(mark="slow")
def test_invalid_info_combination_resolves_report_mode(
    config: str,
    args: tuple[str, ...],
    message: str,
    *,
    json_mode: bool,
    embedded: bool = False,
) -> None:
    directory = temporary_directory()
    _project(directory, config)

    completed = _cli(directory, "--version", *args, embedded=embedded)

    assert_eq(completed.returncode, 2)
    if json_mode:
        document = json.loads(completed.stdout)
        assert_eq(document["kind"], "error")
        assert_eq(document["error"]["category"], "usage")
        assert_in(message, document["error"]["message"])
        assert_eq(completed.stderr, "")
    else:
        assert_in(message, completed.stdout + completed.stderr)
        assert_not_in('"schema_version"', completed.stdout)


test_invalid_info_combination_resolves_report_mode.case(
    "configured-embedded",
    _JSON_CONFIG,
    ("--shuffle", "0"),
    "Cannot combine --reverse or --shuffle with informational commands",
    json_mode=True,
    embedded=True,
)
test_invalid_info_combination_resolves_report_mode.case(
    "missing-progress-path",
    _JSON_CONFIG,
    ("--progress-interval", "1"),
    "--progress-interval requires --progress-output",
    json_mode=True,
)
test_invalid_info_combination_resolves_report_mode.case(
    "explicit-console-invalid-config",
    _BAD_CONFIG,
    ("--no-json-output", "--shuffle", "0"),
    "Cannot combine --reverse or --shuffle with informational commands",
    json_mode=False,
)
test_invalid_info_combination_resolves_report_mode.case(
    "invalid-config-without-override",
    _BAD_CONFIG,
    ("--shuffle", "0"),
    "Unknown `tool.snektest` key",
    json_mode=False,
)


@test(mark="slow")
def test_invalid_utf8_project_is_a_configuration_error() -> None:
    directory = temporary_directory()
    _ = (directory / "pyproject.toml").write_bytes(b"[tool.snektest]\n# \xff\n")
    _ = (directory / "test_sample.py").write_text(
        "raise RuntimeError('unexpected import')", encoding="utf-8"
    )
    completed = _cli(directory, "--json-output")
    assert_eq(completed.returncode, 2)
    error = json.loads(completed.stdout)["error"]
    assert_eq(error["category"], "configuration")
    assert_in("pyproject.toml", error["message"])
