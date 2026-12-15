"""Build copyable console commands from an allowlist of invocation arguments."""

lazy import os
lazy from dataclasses import dataclass
lazy from shlex import join as shell_join
lazy from subprocess import list2cmdline


def _powershell_literal(value: str) -> str:
    # PowerShell also recognizes typographic single quotes as delimiters.
    quotes = "'\u2018\u2019\u201a\u201b"
    escaped = "".join(char * 2 if char in quotes else char for char in value)
    return f"'{escaped}'"


def _powershell_arg(value: str) -> str:
    if value and all(
        char.isascii() and (char.isalnum() or char in "./_-") for char in value
    ):
        return value
    literal = _powershell_literal(value)
    if value and '"' not in value:
        return literal
    # Windows PowerShell's legacy native binder expects embedded double quotes
    # already escaped for the Windows executable's argument parser. PowerShell
    # 7.3+ normally performs that escaping itself, unless opted into Legacy.
    legacy = _powershell_literal(list2cmdline([value]))
    return (
        "$(if ($PSVersionTable.PSVersion -lt [version]'7.3' -or "
        "$PSNativeCommandArgumentPassing -eq 'Legacy') "
        f"{{ {legacy} }} else {{ {literal} }})"
    )


def _shell_command(argv: tuple[str, ...]) -> str:
    if os.name == "nt":
        return " ".join(map(_powershell_arg, argv))
    return shell_join(argv)


def selector_command(prefix: tuple[str, ...], selector: str) -> str:
    """Quote a selector argument, optionally following a command prefix."""
    if selector.startswith("-"):
        selector = f"./{selector}"  # Disambiguate from a CLI flag.
    return _shell_command((*prefix, selector))


_ORDER_REPLAY_LIMIT = 4096
_ORDER_REPLAY_ADVICE = "[rerun the original invocation with --no-cache]"


def order_replay_command(argv: tuple[str, ...], filters: tuple[str, ...]) -> str:
    """Quote a complete ordered selection, or advise when it cannot be shown safely."""
    if len(argv) + len(filters) > _ORDER_REPLAY_LIMIT:
        return _ORDER_REPLAY_ADVICE
    remaining = _ORDER_REPLAY_LIMIT
    for arg in (*argv, *filters):
        remaining -= len(arg) + 1
        if remaining < 0 or (arg and not arg.isprintable()):
            return _ORDER_REPLAY_ADVICE

    positionals = tuple(
        f"./{item}" if item.startswith("-") or item in {"example", "examples"} else item
        for item in filters
    )
    command = _shell_command((*argv, *positionals))
    return command if len(command) <= _ORDER_REPLAY_LIMIT else _ORDER_REPLAY_ADVICE


@dataclass(frozen=True)
class RerunInvocation:
    """Immutable command prefix, chosen before collecting any tests."""

    argv: tuple[str, ...] = ("snektest",)

    def command(self, selector: str) -> str:
        """Quote an exact selector, or advise when it cannot be shown safely."""
        # Shell quoting alone cannot stop console rendering from changing tabs
        # or breaking the command across lines.
        if any(arg and not arg.isprintable() for arg in (*self.argv, selector)):
            return "[rerun manually: nonprintable arguments]"
        return selector_command(self.argv, selector)


DEFAULT_RERUN_INVOCATION = RerunInvocation()
