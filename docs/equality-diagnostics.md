# Equality diagnostics (#94)

In collected test modules, `assert actual == expected` shares bounded failure
explanations with `assert_eq(actual, expected)`. The statement still evaluates
`==` and the helper still tests `!=`, each once. Comparison exceptions and
interruptions propagate; there is no SQL normalization or coercion. Passing
comparisons do not trigger the formatter.

## Explanations

- Single-line strings longer than 160 characters: first differing **zero-based
  Python character index** (not byte offset) and up to 40 characters of context
  on each side. The end of either string also counts as a difference.
- Multiline strings, including those nested in containers: a unified diff from
  `expected` (`-`) to `actual` (`+`), with the key/index path when nested.
  Quoted lines expose trailing whitespace and nonstandard line endings. A
  moved line break or added blank line changes the diff. A change only in
  line endings uses escaped character context; a content diff
  can also show a separate final line ending note.
- Exact built-in bytes: first differing **zero-based byte offset**, including
  hexadecimal byte values or `<end>` and up to 40 bytes of escaped context on
  either side. Nested byte comparisons retain their key/index path.
- Exact built-in dictionaries: missing keys (expected only), extra keys (actual
  only), and proven differences at paths such as `$['types'][1]['name']`. Keys
  retain insertion order. An opaque value doesn't hide differences at safe
  sibling keys.
- Exact built-in lists and tuples: first differing index and nested details. If
  the shorter sequence is a known matching prefix, the diagnostic shows the
  first missing or extra item at its end, with lengths and a bounded preview.
  Tuple/list type distinctions remain significant.
- Exact built-in `set` and `frozenset`: missing (expected only) and extra (actual
  only) members, including at a nested key/index path. Detail is available for
  small exact primitives (`str`, `bytes`, `int`, `float`, `bool`, and `None`)
  and one level of `frozenset` bundles of those primitives. Unsupported members
  or sets over the inspection limits yield no partial membership claims.

A native assert message adds context. A nonempty helper `msg=` is used verbatim,
including any embedded newlines; an empty message uses the default. Direct
`assert_eq` callers still get the original operands and operator on
`AssertionFailure`.

## Bounds and conservative inspection

Generated output is at most **8,000 characters**. Inspection is also bounded:

| Work | Limit |
| --- | ---: |
| Common string/byte prefix scan | 100,000 characters/bytes per pair; 400,000 units shared across long prefixes |
| Multiline input | Per operand: first 100,000 characters, 200 lines, 256 characters per line body |
| Multiline work per explanation | 200,000 input characters shared across comparisons, up to 4 unified diff calls |
| Unified diff output | 80 lines per diff (also subject to the total text cap) |
| Container comparison | 50 keys/items per mapping, set, or bundle; 50 paired prefix items per sequence |
| Nested set members | 100 primitive members across bundles per outer set |
| Comparison traversal | 1,000 nodes, depth 8 (root at depth 0) |
| General previews | 100 nodes, depth 5, 6 items/container, first 160 string/byte units |
| Set previews | 6 items per missing/extra list or bundle, bounded member text |
| Dictionary keys and primitive set members | Exact built-ins; at most 256 string/byte units or 2,048 integer bits |

Key lists and paths use the same preview (up to 96 characters per key).
Bundles over six members prioritize members absent from the opposing changed
bundles. Short hashes help distinguish clipped keys, members and bundles,
including changes beyond the six displayed members. These are display hints,
not unique identifiers: distinct values with the same representation (such as
separate NaNs) can still look alike.

Limit notices explicitly say that comparison detail was truncated. They do not
turn a failure into a pass, claim a later index is the first mismatch when an
unexamined prefix remains, or attempt a complete scan of large mappings.

Diagnostics don't invoke user `repr`, additional custom equality, iteration,
indexing, or metaclass name hooks. Custom objects and built-in subclasses are
opaque. An unknown value stops sequence localization but does not by itself
prove a difference. Mappings skip opaque values and still report proven sibling
differences when their keys are safe. Unsupported keys prevent mapping lookup:
even a primitive key could collide with a custom key. Set membership is compared
on validated snapshots, not by looking up members in the original sets.

For dataclasses, assert the specific fields you need (for example,
`assert actual.tax_cents == expected.tax_cents`) rather than using `asdict`.
The diagnostic does not read dataclass fields, and a field comparison does not
assert equality of the whole object.

Previews mark cycles and show large integers by bit length rather than decimal
value. Unexpected inspection errors (for example, concurrent dictionary
mutation) can fall back to a fixed message without replacing the assertion
failure. Interruptions are not suppressed. These bounds do not apply to the
original comparison or a nonempty helper `msg=` and are not hard CPU deadlines.
Escaping and truncation are not redaction: assertion details may reveal values
in console and saved reports.

## Reporting ownership

`equality.py` builds the explanation only after a mismatch, using `_text_diff.py`
for strings and `_set_diff.py` for sets. Native assert failures carry the finished
message without live operands. For the helper, snapshots recognize
`operator="=="` and keep the message without re-inspecting the operands. Local
and worker console, JSON, and JUnit reporting reuse the explanation; JSON schema
version 1 is unchanged.

## Historical validation (initial #94 implementation)

Before the refinements above, the complete local Linux release gate passed
**935 tests in normal mode** and **935 in forced-lazy mode**, including inherited
subprocess mode. Core coverage was **94%** (the equality module itself: **92%**).
Ruff formatting/lint, strict ty, production dependency audit, independently
built/installed wheel and source archives, and documentation block checks passed.
The bundled basic example also passed as a discoverable `test_basic.py` file.

Using the isolated downstream environment, fifth-snekql at
`0411c036b680c04a6c7f679db5985da21d0dfa7a` passed all **680** selected query,
identifier-quoting property, and schema-compilation property cases in each mode,
without modifying tracked downstream files or its existing environment. This is
not a full downstream acceptance run; the earlier unrelated limitations remain
recorded in `docs/python315-migration.md` and `docs/lazy-imports.md`.

These historical figures are Linux-only and do not measure the later refinements.
