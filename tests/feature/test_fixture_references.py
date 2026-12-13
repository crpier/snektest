"""Fixture navigation uses only exact bindings and does not execute them."""

lazy from collections.abc import Generator
lazy from functools import wraps
lazy from pathlib import Path
lazy from types import FunctionType, ModuleType
lazy from typing import override

lazy from snektest import assert_eq, assert_gt, assert_isinstance, cases, fixture, test
lazy from snektest._fixture_references import FixtureReferences


def _must_not_run() -> None:
    msg = "reference scanning executed a consumer hook or body"
    raise AssertionError(msg)


@fixture
def _left() -> Generator[int]:
    _must_not_run()
    yield _nested() + _shared()


@fixture
def _right() -> Generator[int]:
    _must_not_run()
    yield _shared()


@fixture(scope="session")
def _shared() -> Generator[int]:
    _must_not_run()
    yield 2


@fixture
def _nested() -> Generator[int]:
    _must_not_run()
    yield _leaf()


@fixture
def _leaf() -> Generator[int]:
    _must_not_run()
    yield _left()  # A cycle that must not repeat the directly referenced root.


def _body(source: str, namespace: dict[str, object]) -> FunctionType:
    exec(source, namespace)  # noqa: S102 - compile a real consumer function
    return assert_isinstance(namespace["body"], FunctionType)


@test(mark="fast")
def test_exact_aliases_and_fixture_only_breadth_first_order() -> None:
    inner = ModuleType("inner")
    vars(inner)["alias"] = _left
    outer = ModuleType("outer")
    vars(outer)["inner"] = inner
    body = _body(
        "def body():\n    return outer.inner.alias, alias, right",
        {"outer": outer, "alias": _left, "right": _right},
    )
    scanner = FixtureReferences()
    hints = scanner.for_test(body)
    assert_eq(
        [(hint.name, hint.scope, hint.via) for hint in hints],
        [
            ("_left", "function", None),
            ("_right", "function", None),
            ("_nested", "function", "_left"),
            ("_shared", "session", "_left"),
            ("_leaf", "function", "_nested"),
        ],
    )
    for hint in hints:
        assert_eq(hint.path, Path(__file__))
        assert_gt(hint.line, 0)
    assert_eq(scanner.for_test(body), hints)


@cases(mark="fast")
def test_only_supported_global_loads_are_followed(source: str) -> None:
    module = ModuleType("probe_module")
    vars(module)["target"] = _shared

    @wraps(_shared)
    def copied() -> int:
        _must_not_run()
        return 0

    def helper() -> int:
        _must_not_run()
        return _shared()

    body = _body(
        source,
        {"target": _shared, "module": module, "copied": copied, "helper": helper},
    )
    assert_eq(FixtureReferences().for_test(body), ())


test_only_supported_global_loads_are_followed.case(
    "branch-join", "def body(flag):\n    return (flag or module).target"
)
test_only_supported_global_loads_are_followed.case(
    "local", "def body(target):\n    return target"
)
test_only_supported_global_loads_are_followed.case(
    "rebound",
    "def body():\n    global target\n    target = lambda: None\n    return target",
)
test_only_supported_global_loads_are_followed.case(
    "copied-marker", "def body():\n    return copied"
)
test_only_supported_global_loads_are_followed.case(
    "ordinary-helper", "def body():\n    return helper()"
)
test_only_supported_global_loads_are_followed.case(
    "nested-body", "def body():\n    return lambda: target"
)


@test(mark="fast")
def test_scanning_never_looks_up_user_attributes_or_equality() -> None:
    class ModuleSubclass(ModuleType):
        @override
        def __getattribute__(self, _name: str) -> object:
            _must_not_run()
            return None

    class Key(str):
        __slots__ = ()

        @override
        def __hash__(self) -> int:
            return str.__hash__(self)

        @override
        def __eq__(self, _other: object) -> bool:
            _must_not_run()
            return False

    def missing(_name: str) -> object:
        _must_not_run()
        return None

    module = ModuleType("probe_module")
    vars(module)[Key("colliding")] = _shared
    vars(module)["__getattr__"] = missing
    body = _body(
        "def body():\n    return module.colliding, module.missing, subclass.target",
        {"module": module, "subclass": ModuleSubclass("subclass")},
    )
    assert_eq(FixtureReferences().for_test(body), ())


@test(mark="fast")
def test_scanning_does_not_realize_lazy_globals_or_module_attributes() -> None:
    module = ModuleType("probe_module")
    body = _body(
        "lazy import _snektest_nonexistent_fixture_navigation_probe as deferred\n"
        "def body():\n    return deferred.fixture, module.deferred.fixture, target",
        {
            "__name__": "unrelated_fixture_navigation_probe",
            "module": module,
            "target": _shared,
        },
    )
    vars(module)["deferred"] = body.__globals__.get("deferred")
    assert_eq([hint.name for hint in FixtureReferences().for_test(body)], ["_shared"])


@test(mark="fast")
def test_disassembly_never_formats_objects_in_code_constants() -> None:
    class Constant:
        @override
        def __repr__(self) -> str:
            _must_not_run()
            return "unexpected"

    body = _body("def body():\n    return 'value', target", {"target": _shared})
    modified = FunctionType(
        body.__code__.replace(co_consts=(None, Constant())), body.__globals__
    )
    assert_eq(
        [hint.name for hint in FixtureReferences().for_test(modified)], ["_shared"]
    )


@test(mark="fast")
def test_many_direct_references_have_bounded_output() -> None:
    names = [f"ref_{index}" for index in range(24)]
    declarations = "".join(f"@fixture\ndef {name}():\n    yield 0\n" for name in names)
    body = _body(
        declarations + "def body():\n    return " + ", ".join(names),
        {"fixture": fixture},
    )
    assert_eq([hint.name for hint in FixtureReferences().for_test(body)], names[:16])
