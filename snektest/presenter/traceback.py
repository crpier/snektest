lazy from rich.console import Console
lazy from rich.syntax import Syntax
lazy from rich.text import Text

lazy from snektest.models import ExceptionDiagnostic


def _render_single_traceback(
    console: Console,
    exception: ExceptionDiagnostic,
    *,
    show_exception_line: bool,
) -> None:
    if exception.frames:
        console.print("[bold]Traceback[/bold] [dim](most recent call last):[/dim]")

    for frame in exception.frames:
        console.print(
            Text.assemble(
                '  File "',
                (frame.filename, "cyan"),
                f'", line {frame.lineno}, in ',
                (frame.function_name, "yellow"),
            ),
            soft_wrap=True,
        )
        if frame.source_line is not None:
            console.print(
                Syntax(
                    frame.source_line,
                    "python",
                    theme="ansi_dark",
                    line_numbers=False,
                    padding=(0, 0, 0, 4),
                    word_wrap=True,
                )
            )

    if show_exception_line:
        console.print(
            Text.assemble((exception.type_name, "red bold"), ": ", exception.message)
        )
        render_exception_notes(console, exception)


def render_exception_notes(console: Console, exception: ExceptionDiagnostic) -> None:
    """Print exception notes literally, including Hypothesis's shrunk example."""
    for note in exception.notes:
        console.print(note, style="red", markup=False, highlight=False, soft_wrap=True)


def render_traceback(
    console: Console,
    exception: ExceptionDiagnostic,
    *,
    show_exception_line: bool = True,
) -> None:
    """Render immutable exception chains and groups with captured source."""
    _render_traceback(console, exception, show_exception_line=show_exception_line)


def _render_traceback(
    console: Console,
    exception: ExceptionDiagnostic,
    *,
    show_exception_line: bool = True,
    member_path: str = "",
) -> None:
    if exception.cause is not None:
        _render_traceback(console, exception.cause, member_path=member_path)
        console.print()
        console.print(
            "[dim]The above exception was the direct cause of the following exception:[/dim]"
        )
        console.print()
    elif exception.context is not None and not exception.suppress_context:
        _render_traceback(console, exception.context, member_path=member_path)
        console.print()
        console.print(
            "[dim]During handling of the above exception, another exception occurred:[/dim]"
        )
        console.print()

    _render_single_traceback(
        console,
        exception,
        show_exception_line=show_exception_line,
    )
    for index, grouped_exception in enumerate(exception.exceptions, start=1):
        path = f"{member_path}.{index}" if member_path else str(index)
        console.print()
        console.rule(f"Exception group member {path}", style="dim red")
        _render_traceback(console, grouped_exception, member_path=path)
