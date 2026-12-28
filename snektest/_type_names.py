"""Read native class names without consulting a custom metaclass."""


def type_name(kind: type[object]) -> str:
    return str.__str__(type.__dict__["__name__"].__get__(kind))


def qualified_type_name(kind: type[object]) -> str:
    name = str.__str__(type.__dict__["__qualname__"].__get__(kind))
    try:
        module: object = type.__dict__["__module__"].__get__(kind)
    except AttributeError:
        return name
    # Unlike the name, __module__ need not be a string.
    if type(module) is not str or module == "builtins":
        return name
    return f"{module}.{name}"
