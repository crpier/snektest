lazy from io import StringIO

lazy from rich.console import Console

lazy from snektest import assert_eq, assert_in, cases, test
lazy from snektest.diagnostics import snapshot_exception
lazy from snektest.models import DiagnosticFrame, ExceptionDiagnostic
lazy from snektest.presenter.traceback import render_traceback


@cases(mark="fast")
def test_traceback_preserves_source_and_exception_lines(
    width: int, *, color: bool
) -> None:
    output = StringIO()
    console = Console(
        file=output,
        record=True,
        width=width,
        force_terminal=color,
        color_system="standard" if color else None,
        no_color=not color,
    )
    exception = ExceptionDiagnostic(
        frames=(
            DiagnosticFrame(
                filename="test_example.py",
                lineno=4,
                function_name="test_example",
                source_line="    invoke()",
            ),
            DiagnosticFrame(
                filename="test_example.py",
                lineno=8,
                function_name="invoke",
                source_line='    raise RuntimeError(f"[red] {exception_detail_with_a_long_name}")',
            ),
        ),
        type_name="RuntimeError",
        qualified_type_name="RuntimeError",
        message="[red] exception_detail_with_a_long_name\nsecond original line",
    )

    render_traceback(console, exception)

    expected = (
        "Traceback (most recent call last):\n"
        '  File "test_example.py", line 4, in test_example\n'
        "        invoke()\n"
        '  File "test_example.py", line 8, in invoke\n'
        '        raise RuntimeError(f"[red] {exception_detail_with_a_long_name}")\n'
        "RuntimeError: [red] exception_detail_with_a_long_name\n"
        "second original line\n"
    )
    assert_eq(console.export_text() if color else output.getvalue(), expected)
    if color:
        assert_in("\x1b[", output.getvalue().splitlines()[4])


test_traceback_preserves_source_and_exception_lines.case("wide-plain", 120, color=False)
test_traceback_preserves_source_and_exception_lines.case(
    "narrow-plain", 16, color=False
)
test_traceback_preserves_source_and_exception_lines.case("narrow-color", 16, color=True)


@test(mark="fast")
def test_traceback_keeps_chains_and_nested_group_titles_intact() -> None:
    output = StringIO()
    console = Console(file=output, width=28, force_terminal=False, color_system=None)
    root = ValueError("bad port")
    root.add_note("Read [bold] literally: :snake:")
    cause = RuntimeError("could not start")
    cause.__context__ = root
    leaf = TypeError("invalid member")
    group = ExceptionGroup("outer", [ExceptionGroup("inner", [leaf])])
    group.__cause__ = cause

    render_traceback(console, snapshot_exception(type(group), group, None))

    assert_eq(
        output.getvalue(),
        "ValueError: bad port\n"
        "Read [bold] literally: :snake:\n\n"
        "During handling of the above exception, another exception occurred:\n\n"
        "RuntimeError: could not start\n\n"
        "The above exception was the direct cause of the following exception:\n\n"
        "ExceptionGroup: outer (1 sub-exception)\n\n"
        "─ Exception group member 1 ─\n"
        "ExceptionGroup: inner (1 sub-exception)\n\n"
        "Exception group member 1.1\n"
        "TypeError: invalid member\n",
    )
