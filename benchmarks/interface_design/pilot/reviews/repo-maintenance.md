# repo — maintenance

- **A — 5/5.** Direct fixture calls make ownership easy to follow, and individually typed case arguments communicate intent. `create_user` establishes useful preconditions and postconditions, though repeating canonical addresses adds friction.
- **B — 3/5.** Explicit fixture loading and simple string parameters are clear. However, generic case names like `second-address` convey little, and checking an unrelated missing address doesn't establish that subsequent writes succeed.
- **C — 2/5.** Typed injected stores are helpful, but chained decorators, positional tuples, and manual `try/except/else` obscure intent. `except Duplicate` also accepts subclasses, missing the exact-type requirement.
- **D — 4/5.** Typed fixture injection makes ownership visible with little body-level ceremony. Separating normalization from otherwise identical email/query pairs is understandable but repetitive; the duplicate test omits a subsequent write.
- **E — 4/5.** Fixture dependencies and typed inputs are explicit despite the decorator machinery. Testing both duplicate variants and deleting the middle of three users gives strong coverage, though tuple positions require careful reading.
- **F — 5/5.** `Session` and `Case` annotations make lifetimes particularly visible. Context plumbing earns its place through centralized fixture composition, descriptive case names, and a convincing post-duplicate write check.
- **G — 2/5.** `transaction(ctx, store(ctx))` repeatedly delegates fixture composition to individual tests. Types are clear, but identical insertion and lookup inputs cannot establish normalization, and exact exception checking is absent.
- **H — 4/5.** Explicit injected `Store` parameters and consistent preconditions make tests readable. The chained row declaration and three-string tuple introduce indirection, but `inserted, canonical, lookup` restores clarity.
- **I — 4/5.** Explicit loading makes resource acquisition traceable, and meaningful tuple unpacking helps. Verbose `Param` construction and nested `assert_eq(assert_is_not_none(...), second)` add unnecessary ceremony.
- **J — 5/5.** Clear fixture names, compact typed pairs, and descriptive cases such as `apostrophe` make extension straightforward. The helper establishes isolation, while the duplicate test convincingly demonstrates continued usability.
- **K — 3/5.** Resource ownership and annotations are clear, but identical email/lookup pairs waste the tuple abstraction. The redundant survivor lookup also adds noise without improving coverage.
- **L — 4/5.** Typed contexts communicate lifetime well, and named case arguments avoid tuple unpacking. Repeatedly naming the store `value` weakens readability, particularly in the duplicate test.
- **M — 5/5.** Direct fixture composition, typed case arguments, and straightforward assertions keep framework mechanics unobtrusive. The duplicate test verifies both a later insert and continued access to the original.
- **N — 5/5.** Typed fixture injection and individually named normalization inputs make dependencies and expectations immediately apparent. The duplicate test clearly demonstrates recovery without helper indirection.
- **O — 4/5.** Excellent independently named duplicate variants and visible fixture ownership. The boolean-driven deletion branch introduces avoidable reasoning overhead, and helper assertions partially duplicate round-trip checks.

**My picks: M and N.** M offers the clearest explicit acquisition model with minimal ceremony; N offers the clearest declarative dependency model. Both keep domain behavior prominent, communicate parameter types directly, and make adding another case straightforward.

## Key (withheld until after review)

- A: direct/sol
- B: direct/luna
- C: plan/luna
- D: pytest/luna
- E: plan/sol
- F: context/sol
- G: context/luna
- H: plan/terra
- I: classic/terra
- J: classic/sol
- K: classic/luna
- L: context/terra
- M: direct/terra
- N: pytest/terra
- O: pytest/sol
