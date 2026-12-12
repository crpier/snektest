"""Keyword grammar and command-line validation."""

from snektest import assert_eq, assert_isinstance, assert_raises, cases, test
from snektest.cli import CliOptions, ParseError, parse_cli_args
from snektest.keywords import KeywordExpression
from snektest.models import BadRequestError


@cases(mark="fast")
def test_expression_matches_names(expression: str, *, expected: bool) -> None:
    actual = KeywordExpression(expression).matches(
        ("test_file.py", "test_alpha[red]", "fast", "café", "one/two", "a+b:c-d")
    )

    assert_eq(actual, expected)


for _case_id, _expression, _expected in (
    ("empty", "", True),
    ("whitespace", " \t", True),
    ("leading-whitespace", "\nalpha", True),
    ("blank-expression", "\n", True),
    ("case-insensitive", "ALPHA", True),
    ("substring", "alp", True),
    ("absent", "missing", False),
    ("and-precedence", "alpha or missing and absent", True),
    ("grouping", "(alpha or missing) and absent", False),
    ("not-precedence", "not missing and alpha", True),
    ("negated-group", "not (alpha or missing)", False),
    ("double-negation", "not not alpha", True),
    ("exclusion", "alpha and not absent", True),
    ("uppercase-is-name", "AND", False),
    ("marker", "fast", True),
    ("bracketed-case", "[red]", True),
    ("unicode", "café", True),
    ("module", "test_file.py", True),
    ("function-case", "alpha[red]", True),
    ("component-boundary", "pyalpha", False),
    ("slash", "one/two", True),
    ("punctuation", "a+b:c-d", True),
    ("single-quoted", "'alpha'", True),
    ("quoted-regex-is-literal", '"alpha.*"', False),
):
    test_expression_matches_names.case(_case_id, _expression, expected=_expected)


@cases(mark="fast")
def test_invalid_expression_is_request_error(expression: str) -> None:
    with assert_raises(BadRequestError):
        KeywordExpression(expression)


for name, value in (
    ("trailing-and", "alpha and"),
    ("leading-or", "or alpha"),
    ("bare-not", "not"),
    ("adjacent-names", "alpha beta"),
    ("empty-group", "()"),
    ("missing-close", "(alpha"),
    ("extra-close", "alpha)"),
    ("operator-before-close", "(alpha or)"),
    ("empty-quoted", "''"),
    ("unterminated-quoted", '"alpha'),
    ("adjacent-quoted-terms", "'alpha'\"beta\""),
    ("quoted-after-name", 'alpha "beta"'),
    ("regex", "alpha.*"),
    ("newline", "alpha\nbeta"),
    ("call", "alpha(beta)"),
    ("keyword-argument", "alpha(x=1)"),
    ("comma", "alpha,beta"),
):
    test_invalid_expression_is_request_error.case(name, value)


@test(mark="fast")
def test_quoted_terms_keep_spacing_operators_and_escaping_literal() -> None:
    names = (r"contains and", 'say "hello"', r"windows\folder", "Alice and Bob!")
    assert_eq(KeywordExpression('"and" and "Alice and Bob!"').matches(names), True)
    assert_eq(KeywordExpression('"Alice Bob"').matches(names), False)
    assert_eq(KeywordExpression(r'"say \"hello\""').matches(names), True)
    assert_eq(KeywordExpression(r'"windows\folder"').matches(names), True)
    assert_eq(KeywordExpression(r'"windows\\folder"').matches(names), True)


@test(mark="fast")
def test_deep_expression_does_not_recurse() -> None:
    expression = "(" * 2000 + "not " * 2000 + "alpha" + ")" * 2000

    assert_eq(KeywordExpression(expression).matches(("alpha",)), True)


@cases(mark="fast")
def test_cli_accepts_keyword(flag: str) -> None:
    options = assert_isinstance(
        parse_cli_args([flag, "alpha and not beta"]), CliOptions
    )

    assert_eq(options.keyword, "alpha and not beta")


test_cli_accepts_keyword.case("short", "-k")
test_cli_accepts_keyword.case("long", "--keyword")


@cases(mark="fast")
def test_cli_rejects_invalid_keyword_arguments(arguments: list[str]) -> None:
    _ = assert_isinstance(parse_cli_args(arguments), ParseError)


test_cli_rejects_invalid_keyword_arguments.case("missing-value", ["-k"])
test_cli_rejects_invalid_keyword_arguments.case(
    "flag-as-value", ["-k", "--collect-only"]
)
test_cli_rejects_invalid_keyword_arguments.case(
    "invalid-expression", ["-k", "alpha and"]
)
test_cli_rejects_invalid_keyword_arguments.case(
    "repeated", ["-k", "alpha", "--keyword", "beta"]
)
test_cli_rejects_invalid_keyword_arguments.case(
    "repeated-empty", ["-k", "", "-k", "alpha"]
)
test_cli_rejects_invalid_keyword_arguments.case(
    "informational", ["--help", "-k", "alpha"]
)
