lazy from rich.console import Console
lazy from rich.syntax import Syntax
lazy from rich.text import Text

lazy from snektest.models import ExceptionDiagnostic


def _render_source_line(console: Console, source: str) -> None:
    expanded = Text(source)
    expanded.expand_tabs(4)
    if console.color_system is not None and not console.no_color:
        # Use the lexer and theme without the width-dependent Syntax layout.
        text = Syntax(expanded.plain, "python", theme="ansi_dark").highlight(
            expanded.plain
        )
        text.remove_suffix("\n")  # The lexer adds a final newline.
    else:
        text = expanded
    text.pad_left(4)
    console.print(text, soft_wrap=True)


def _render_single_traceback(
    console: Console,
    exception: ExceptionDiagnostic,
    *,
    show_exception_line: bool,
) -> None:
    if exception.frames:
        console.print(
            "[bold]Traceback[/bold] [dim](most recent call last):[/dim]",
            soft_wrap=True,
        )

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
            _render_source_line(console, frame.source_line)

    if show_exception_line:
        console.print(
            Text.assemble((exception.type_name, "red bold"), ": ", exception.message),
            soft_wrap=True,
        )
        render_exception_notes(console, exception)


def render_exception_notes(console: Console, exception: ExceptionDiagnostic) -> None:
    """Print exception notes literally, including Hypothesis's shrunk example."""
    for note in exception.notes:
        console.print(
            note,
            style="red",
            markup=False,
            emoji=False,
            highlight=False,
            soft_wrap=True,
        )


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
            "The above exception was the direct cause of the following exception:",
            style="dim",
            soft_wrap=True,
        )
        console.print()
    elif exception.context is not None and not exception.suppress_context:
        _render_traceback(console, exception.context, member_path=member_path)
        console.print()
        console.print(
            "During handling of the above exception, another exception occurred:",
            style="dim",
            soft_wrap=True,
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
        title = f"Exception group member {path}"
        # A centered Rich rule reserves four columns outside its title.
        if len(title) + 4 <= console.width:
            console.rule(title, style="dim red")
        else:
            console.print(title, style="dim red", soft_wrap=True)
        _render_traceback(console, grouped_exception, member_path=path)
