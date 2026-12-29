# Parameterized Tests

Use `@cases` for example-based tests that run with multiple inputs. At module
level, register one invocation per `.case("id", ...)` call. The ID is
positional-only; the remaining arguments follow the test's signature, including
keywords and defaults. Use `@test` instead for a single invocation that needs no
arguments. Both decorators accept `mark`, `mutex`, and `xfail`. Runtime binding
checks the function's call shape, not its annotated types, and leaves deferred
annotations unevaluated.

```python
from snektest import cases


@cases(mark="fast")
def test_price(name: str, amount: int, *, expected: str, currency: str = "USD") -> None:
    result = f"{name}: {amount} {currency}"
    assert result == expected


test_price.case("small", name="notebook", amount=2, expected="notebook: 2 USD")
test_price.case("large", "shelf", 200, expected="shelf: 200 EUR", currency="EUR")


@cases(mark="fast")
def test_cartesian_product(greeting: str, target: str) -> None:
    assert f"{greeting} {target}".split() == [greeting, target]


for greeting in ("hello", "hi"):
    for target in ("world", "there"):
        test_cartesian_product.case(f"{greeting}-{target}", greeting, target)
```

Use a row per specific example or an explicit loop for every combination; there
is no implicit product. Register during import in the declaring module. Python
evaluates case arguments then, so register inputs as data and acquire fixtures
inside the body. Use immutable row data and create mutable state in the body
or a function fixture; registered arguments aren't copied. The declaration is
a registrar, not a function to call.
Collection freezes cases in registration order. Each `@cases` declaration needs
1 to 10,000 registrations, even with `--allow-empty`. Invalid, duplicate, or late
registrations are errors. IDs must be nonempty and cannot contain `, `, `[`, or `]`.
Choose stable IDs without relying on value representations.

When the console shows a `Rerun:` command for a case, `Case:` points to
its registration. A loop can register many cases at one line. The selector uses
the ID, so it still works if you move the registration.

Save the block as `test_parametrize.py`. Use verbose collection to find the
`.case(...)` call in the loop, then copy and shell-quote the exact selector:

```bash
snektest --collect-only -v test_parametrize.py::test_cartesian_product
snektest 'test_parametrize.py::test_cartesian_product[hello-world]'
```

The `Case:` line can be the same for every row in the loop. Copy the selector,
not the source location.

Print the bundled example with `snektest --example parametrize`, including a test
whose argument is typed as a `Literal` union.

## Static Type Checking

`@cases` preserves the full test signature for the checker. For example, the
checker rejects a string in the fourth argument of an invocation that expects
an integer there:

<!-- snektest-doc: expect-type-error=invalid-argument-type@9, skip-run -->
```python
from snektest import cases


@cases
def test_sum(a: int, b: int, c: int, *, expected: int) -> None:
    assert a + b + c == expected


test_sum.case("wrong-type", 1, 2, 3, expected="6")
```

Fixture decorators preserve input parameters and expose the yielded value type
(awaited for async fixtures). The checker does not verify ambient fixture
lifetimes. See [property testing](properties.md#property-based-testing-with-hypothesis) for
`@test_hypothesis` typing limits.
