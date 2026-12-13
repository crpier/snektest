"""Local order of selected occurrences, independent of collection and global RNG."""

lazy from dataclasses import replace
lazy from random import Random
lazy from typing import Literal

lazy from snektest.models import BadRequestError, TestCase

type CaseOrder = Literal["reverse"] | int
MAX_SHUFFLE_SEED = 4_294_967_295


def validate_order(order: CaseOrder | None) -> None:
    if order is None or order == "reverse":
        return
    if type(order) is not int or not 0 <= order <= MAX_SHUFFLE_SEED:
        msg = "order must be 'reverse', an integer seed from 0 to 4294967295, or None"
        raise BadRequestError(msg)


def apply_order(cases: list[TestCase], order: CaseOrder) -> None:
    if order == "reverse":
        cases.reverse()
    else:
        Random(order).shuffle(cases)
    for ordinal, case in enumerate(cases):
        if case.ordinal != ordinal:
            cases[ordinal] = replace(case, ordinal=ordinal)
