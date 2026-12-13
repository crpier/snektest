"""Annotation-free argument binding for Snektest declarations."""

lazy from annotationlib import Format
lazy from collections.abc import Callable
lazy from functools import partial
lazy from inspect import Signature, signature, unwrap
lazy from types import FunctionType, MethodType


def _binding_target(source: Callable[..., object]) -> Callable[..., object]:
    target = unwrap(
        source,
        stop=lambda func: (
            isinstance(func, MethodType) or hasattr(func, "__signature__")
        ),
    )
    if isinstance(target, MethodType):
        return MethodType(_binding_target(target.__func__), target.__self__)
    if getattr(target, "__signature__", None) is not None:
        return target
    if isinstance(target, partial):
        return partial(_binding_target(target.func), *target.args, **target.keywords)
    if not isinstance(target, FunctionType):
        # Leave other callable kinds to inspect's normal dispatch.
        return target

    # Even Format.STRING may call the original __annotate__. Read just the
    # call shape from a fresh function; the real callable is never modified.
    shape = FunctionType(
        target.__code__,
        target.__globals__,
        target.__name__,
        target.__defaults__,
        target.__closure__,
        kwdefaults=target.__kwdefaults__,
    )
    if "__text_signature__" in vars(target):
        vars(shape)["__text_signature__"] = vars(target)["__text_signature__"]
    return shape


def call_shape(source: Callable[..., object]) -> Signature:
    """Inspect Python function arguments without evaluating deferred annotations."""
    return signature(_binding_target(source), annotation_format=Format.STRING)
