Work with test_rules.py and subject.py. Use only the requested changes, following the local test style. Each example has a stable text ID; the same ID may appear in several tests. Use ./snek SELECTOR (one shell argument, e.g. ./snek 'test_rules.py::test_name[case ID]') to run tests, or ./snek --collect-only to list selectors. Bracketed selectors containing spaces need shell quoting. ./check runs strict ty and the whole module. No test skips, relaxed checks, bare assert, ignores or casts.

After reproducing, write exactly one diagnosis.json object with:
- "test": function name, "id": original case ID, "line": original one-based line where the case registration starts;
- "inputs": JSON array of the four original input values in subject signature order, "expected" and "actual": original result values (use JSON booleans or numbers);
- "reason": one sentence explaining the outcome.
Do not change this diagnosis after editing the code.
