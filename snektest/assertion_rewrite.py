"""Compile test assertions at collection, without modifying ordinary imports or pycs."""

lazy import ast
lazy import re
lazy import sys
lazy from collections.abc import Generator, Sequence
lazy from contextlib import contextmanager
lazy from importlib.abc import MetaPathFinder
lazy from importlib.machinery import ModuleSpec, PathFinder, SourceFileLoader
lazy from types import CodeType, CoroutineType, ModuleType
lazy from typing import override

lazy from snektest.declarations import registering_cases
lazy from snektest.equality import describe_statement
lazy from snektest.models import AssertionFailure, CollectionError

# Not Python identifiers. In particular these cannot shadow a user's local,
# change a free variable into a local, or be exported by a star import.
_FAILURE = "_@snek_failure"
_IS_COROUTINE = "_@snek_is_coroutine"
_TYPE_ERROR = "_@snek_type_error"
_PREDICATE = "_@snek_predicate"
_LEFT = "_@snek_left"
_RIGHT = "_@snek_right"
_MAX_EXPRESSION_BYTES = 800
_MAX_CHECKS = 8
_OPERATORS: dict[type[ast.cmpop], str] = {
    ast.Eq: "==",
    ast.NotEq: "!=",
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Gt: ">",
    ast.GtE: ">=",
    ast.Is: "is",
    ast.IsNot: "is not",
    ast.In: "in",
    ast.NotIn: "not in",
}


def _failure(
    expression: str,
    operator: str,
    left: object,
    right: object,
    *context: object,
    clause: str | None = None,
) -> AssertionFailure:
    # Raise at the original statement, not inside this helper. The exception
    # needs only the finished text, not live operands for another renderer.
    return AssertionFailure(
        describe_statement(expression, operator, left, right, *context, clause=clause)
    )


def _is_native_coroutine(value: object) -> bool:
    return type(value) is CoroutineType


class _AssertionBuilder:
    def __init__(self, assertion: ast.Assert) -> None:
        self.assertion = assertion

    def _position[Node: ast.stmt | ast.expr | ast.keyword](self, node: Node) -> Node:
        # Position only new nodes. Reused operands, conditions and messages
        # already have their original source spans from the parser.
        assertion = self.assertion
        node.lineno = assertion.lineno
        node.col_offset = assertion.col_offset
        node.end_lineno = assertion.end_lineno
        node.end_col_offset = assertion.end_col_offset
        return node

    def _name(self, identifier: str) -> ast.Name:
        return self._position(ast.Name(id=identifier, ctx=ast.Load()))

    def _constant(self, value: str | None) -> ast.Constant:
        return self._position(ast.Constant(value=value))

    def _store(self, identifier: str, value: ast.expr) -> ast.Assign:
        target = self._position(ast.Name(id=identifier, ctx=ast.Store()))
        return self._position(ast.Assign(targets=[target], value=value))

    def _check(
        self,
        condition: ast.expr,
        expression: str,
        operator: str = "",
        *,
        clause: str | None = None,
    ) -> ast.If:
        args: list[ast.expr] = [self._constant(expression), self._constant(operator)]
        if operator:
            args.extend((self._name(_LEFT), self._name(_RIGHT)))
        else:
            args.extend((self._constant(None), self._constant(None)))
        if self.assertion.msg is not None:
            args.append(self.assertion.msg)
        keywords = (
            [self._position(ast.keyword(arg="clause", value=self._constant(clause)))]
            if clause is not None
            else []
        )
        failure = self._position(
            ast.Call(func=self._name(_FAILURE), args=args, keywords=keywords)
        )
        return self._position(
            ast.If(
                test=condition,
                body=[self._position(ast.Pass())],
                orelse=[self._position(ast.Raise(exc=failure))],
            )
        )

    def instrument_check(
        self,
        condition: ast.expr,
        expression: str,
        *,
        clause: str | None = None,
    ) -> ast.stmt:
        if isinstance(
            condition, (ast.Call, ast.Name, ast.Attribute, ast.Subscript, ast.Await)
        ):
            # Keep both the misuse error and ordinary truth testing at the assertion.
            # Only inspect the value's type; the coroutine might belong to the caller.
            is_coroutine = self._position(
                ast.Call(
                    func=self._name(_IS_COROUTINE),
                    args=[self._name(_PREDICATE)],
                    keywords=[],
                )
            )
            error = self._position(
                ast.Call(
                    func=self._name(_TYPE_ERROR),
                    args=[
                        self._constant(
                            "Cannot assert the truth of a coroutine; await it first"
                        )
                    ],
                    keywords=[],
                )
            )
            guard = self._position(
                ast.If(
                    test=is_coroutine,
                    body=[self._position(ast.Raise(exc=error))],
                    orelse=[],
                )
            )
            # Truth conversion can itself raise, at the predicate's original span.
            predicate = ast.copy_location(self._name(_PREDICATE), condition)
            return self._position(
                ast.Try(
                    body=[
                        self._store(_PREDICATE, condition),
                        guard,
                        self._check(predicate, expression, clause=clause),
                    ],
                    handlers=[],
                    orelse=[],
                    finalbody=[self._store(_PREDICATE, self._constant(None))],
                )
            )
        if not isinstance(condition, ast.Compare) or len(condition.ops) > _MAX_CHECKS:
            # Leave other predicates in Python's conditional context. In particular,
            # never materialize or replay the result of an or/not expression.
            return self._check(condition, expression, clause=clause)

        # a < b < c: evaluate b once, only reach c after the first check.
        # Compare with the original operator, not its supposed inverse.
        body: list[ast.stmt] = [self._store(_LEFT, condition.left)]
        for index, (op, operand) in enumerate(
            zip(condition.ops, condition.comparators, strict=True)
        ):
            if index:
                body.append(self._store(_LEFT, self._name(_RIGHT)))
            body.append(self._store(_RIGHT, operand))
            compare = self._position(
                ast.Compare(
                    left=self._name(_LEFT), ops=[op], comparators=[self._name(_RIGHT)]
                )
            )
            body.append(
                self._check(compare, expression, _OPERATORS[type(op)], clause=clause)
            )
        # Clear references before the next clause and even on cancellation, partial
        # evaluation, or a caught assertion failure.
        clear: list[ast.stmt] = [
            self._store(key, self._constant(None)) for key in (_LEFT, _RIGHT)
        ]
        return self._position(
            ast.Try(body=body, handlers=[], orelse=[], finalbody=clear)
        )


class _Rewrite(ast.NodeTransformer):
    def __init__(self, source: str) -> None:
        # AST columns count UTF-8 bytes, including for non-UTF-8 source files.
        self.in_function = False
        self.source = source.encode()
        self.starts = [0, *(m.end() for m in re.finditer(b"\n", self.source))]

    def _expression(self, test: ast.expr) -> str:
        # Index once per module rather than rescanning the file per assertion.
        start = self.starts[test.lineno - 1] + test.col_offset
        end = self.starts[(test.end_lineno or test.lineno) - 1] + (
            test.end_col_offset or 0
        )
        limit = start + _MAX_EXPRESSION_BYTES
        if end > limit:
            return self.source[start:limit].decode(errors="ignore") + "..."
        return self.source[start:end].decode()

    @override
    def generic_visit(self, node: ast.AST) -> ast.AST:
        # An expression cannot contain an assert statement, even inside a lambda.
        if isinstance(node, ast.expr):
            return node
        outer = self.in_function
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            self.in_function = True
        elif isinstance(node, ast.ClassDef):
            self.in_function = False
        result = super().generic_visit(node)
        self.in_function = outer
        return result

    @override
    def visit_Assert(self, node: ast.Assert) -> ast.stmt | list[ast.stmt]:
        # Never introduce assignments in a class namespace (e.g. Enum)
        # or change module-level import guards.
        if not self.in_function:
            return node
        condition = node.test
        # A nonempty tuple with a fixed element cannot fail. Let Python
        # issue its normal SyntaxWarning for assert (condition, message).
        if isinstance(condition, ast.Tuple) and any(
            not isinstance(item, ast.Starred) for item in condition.elts
        ):
            return node
        expression = self._expression(condition)
        builder = _AssertionBuilder(node)
        if (
            isinstance(condition, ast.BoolOp)
            and isinstance(condition.op, ast.And)
            and len(condition.values) <= _MAX_CHECKS
            and sum(
                len(value.ops) if isinstance(value, ast.Compare) else 1
                for value in condition.values
            )
            <= _MAX_CHECKS
        ):
            # A false check raises, so later clauses run only after success.
            # Limit emitted checks (and copies of the lazy message) as a whole.
            return [
                builder.instrument_check(
                    value, expression, clause=self._expression(value)
                )
                for value in condition.values
            ]
        return builder.instrument_check(condition, expression)


class _TestSourceLoader(SourceFileLoader):
    @override
    def get_code(self, fullname: str) -> CodeType:
        # Always read source: a normal import may have cached uninstrumented
        # bytecode. Conversely, never write instrumented bytecode to that cache.
        source = self.get_source(fullname)
        if source is None:
            msg = f"No Python source for test module {fullname}"
            raise CollectionError(msg)
        filename = self.get_filename(fullname)
        if not re.search(r"\bassert\b", source):
            return compile(source, filename, "exec", dont_inherit=True)
        tree = ast.parse(source, filename=filename)
        _Rewrite(source).visit(tree)
        return compile(tree, filename, "exec", dont_inherit=True)

    @override
    def exec_module(self, module: ModuleType) -> None:
        vars(module)[_FAILURE] = _failure
        vars(module)[_IS_COROUTINE] = _is_native_coroutine
        vars(module)[_TYPE_ERROR] = TypeError
        with registering_cases(module):
            super().exec_module(module)


def ensure_instrumented(module: ModuleType) -> None:
    if not isinstance(module.__loader__, _TestSourceLoader):
        msg = f"Test module {module.__name__} was imported without assertion rewriting"
        raise CollectionError(msg)


def instrument_test(spec: ModuleSpec) -> SourceFileLoader:
    if not isinstance(spec.loader, SourceFileLoader):
        msg = f"Cannot instrument test module {spec.name}: expected a Python source loader"
        raise CollectionError(msg)
    loader = _TestSourceLoader(spec.name, spec.loader.get_filename(spec.name))
    spec.loader = loader
    return loader


class _SiblingFinder(MetaPathFinder):
    """Handle a relative import of another test before its own collection turn."""

    def __init__(self, namespace: str, prefix: str) -> None:
        self.namespace = namespace + "."
        self.prefix = prefix

    @override
    def find_spec(
        self,
        fullname: str,
        path: Sequence[str] | None,
        target: ModuleType | None = None,
    ) -> ModuleSpec | None:
        leaf = fullname.rpartition(".")[2]
        if not fullname.startswith(self.namespace) or not leaf.startswith(self.prefix):
            return None
        spec = PathFinder.find_spec(fullname, path, target)
        if (
            spec is None
            or spec.submodule_search_locations is not None
            or not isinstance(spec.loader, SourceFileLoader)
        ):
            return None
        _ = instrument_test(spec)
        return spec


@contextmanager
def instrument_siblings(namespace: str, prefix: str) -> Generator[None]:
    finder = _SiblingFinder(namespace, prefix)
    sys.meta_path.insert(0, finder)
    try:
        yield
    finally:
        sys.meta_path.remove(finder)
