# Marking Tests

Pass a single `mark=` to `@test`, `@cases` or `@test_hypothesis` to select
tests by resource use, not elapsed time. The `Marker` type accepts these
three string literals:

| Marker | Resources the test may use |
| --- | --- |
| `fast` | In-memory work only; no I/O, threads or subprocesses |
| `medium` | Local I/O or threads; no network I/O or subprocesses |
| `slow` | Network I/O, subprocesses or other expensive external resources |

```python
from snektest import test


@test(mark="slow")
def test_integration() -> None:
    pass


@test(mark="fast")
def test_unit() -> None:
    pass
```

Use `--mark fast`, `--mark medium`, or `--mark slow` to run one marker group.
