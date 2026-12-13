"""Nominal access and traversal for built-in exception group storage."""

lazy from collections.abc import Iterator
lazy from typing import cast


def group_children(
    group: BaseExceptionGroup[BaseException],
) -> tuple[BaseException, ...]:
    """Read the stored children without using a subclass's attribute view."""
    return cast(
        "tuple[BaseException, ...]",
        BaseExceptionGroup.__dict__["exceptions"].__get__(group),
    )


def walk_group_members(
    group: BaseExceptionGroup[BaseException],
) -> Iterator[BaseException]:
    """Yield descendants without recursion or revisiting shared subgroups."""
    pending = [iter(group_children(group))]
    seen_groups = {id(group)}
    while pending:
        member = next(pending[-1], None)
        if member is None:
            pending.pop()
        elif issubclass(type(member), BaseExceptionGroup):
            key = id(member)
            if key in seen_groups:
                continue
            seen_groups.add(key)
            yield member
            subgroup = cast("BaseExceptionGroup[BaseException]", member)
            pending.append(iter(group_children(subgroup)))
        else:
            yield member
