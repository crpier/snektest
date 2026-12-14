# Scoped score processing

`import_settings(scope, paths)` reads TOML files in the supplied order. A file
may contain `[defaults]` and named `[scopes.<name>]` tables. Within a file the
requested scope overrides its defaults; a later file overrides earlier files.
Omitted options retain their previous values. Other scopes never contribute
values to the requested scope.

Options are `minimum` and `maximum` (integer scores from 0 to 100, defaulting to
0 and 100), and `deduplicate` (boolean, defaulting to false). The requested
scope's effective range must have `minimum <= maximum`. Malformed TOML, unknown
options, invalid option values, and invalid effective ranges raise `ConfigError`.
Every supplied table must use valid option names and values, selected or not.

`Processor(settings).process(readings)` keeps readings within the inclusive
range, preserving their order. When deduplicating, it keeps the first in-range
reading for each source after trimming and case-folding the source name for
comparison. It returns the original readings, and each call starts a new batch.
