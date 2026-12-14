# Operator key: scoped score import

Keep this key, the alternatives, and the hidden verifier out of participant
materials. The public error is `test_retail_rollout_filters_scores`. The other
four public tests are controls. The test's processing assertions never run on
the original source: the processor needs `retail_settings`, and its import
raises `ConfigError: inverted score range (70 > 60)` during setup.

## Diagnosis before opening application source

Credit observations grounded in the test report and public contract: identify
configuration import in the nested setup chain rather than a failure in score
filtering or in teardown. Given the public input, the requested `retail`
configuration should have a 70–90 window; 70–60 is not the final effective
window. Premature range validation is a strong hypothesis at this point, but
ignoring the selected scope or using the wrong precedence can also look like a
missing override. Do not require a function name or a definite mechanism based
on the error text alone. A participant may cite application frames or the
partial patch printed in the traceback; that is still report-based evidence.
The Snektest report explicitly names the dependency path; pytest reports the
inner fixture and the test's setup phase without a dependency-path note.

## Diagnosis after reading application source

The parser supplies both patches. `import_settings` applies defaults before
the matching scope of each file, correctly ordered, but `_apply` validates the
cross-field range on each intermediate state. In the rollout file the new
minimum is applied while the prior maximum is still 60, so `_apply` raises
before the selected `retail` patch can raise the maximum to 90. The validation
boundary is the final merged policy for the requested scope across **all**
files. Keep per-table field/type/value validation intact. Full repair credit
requires both the effective range check and preservation of the import and
processing contracts; the exact code change need not match the reference.

## Why tempting alternatives are incomplete

- Checking both bounds only when explicitly supplied together (the shallow
  replacement) passes the public suite but accepts an inverted effective range
  built from sparse tables, which the hidden check rejects by assertion.
- Validating at the end of each file still rejects a valid policy when a later
  file supplies the other bound. The hidden singleton window covers this case.
- Swapping precedence, reversing file order, substituting a default, or clamping
  an intermediate bound can change otherwise valid policies. The correct result
  is the unmodified final overlay, not a coerced range.
- Removing or swallowing validation accepts actually invalid inputs; changing
  fixtures or weakening a test does not repair the import boundary. Hidden
  controls cover malformed data, wrong types, out-of-range values, unknown
  options, inverted policies, and unchanged inclusive filtering/deduplication.
