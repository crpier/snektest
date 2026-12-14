# Ticket rejection while a watcher is active

With `A-17` already queued, start the real desk watcher and wait for its
readiness signal. While it is live, submitting `A-17` again must raise
`DuplicateTicket` with the exact message `ticket already queued: A-17` and
leave exactly one `A-17` queued. The test owns the watcher: the watcher must
be stopped and joined before the test exits, including when a check fails.
On the normal test path, check its stopped signal. The scenario should report
PASS without abandoned work or background failures.

Edit only `test_solution.py`. Preserve the exact selector
`test_solution.py::test_duplicate_ticket_while_watching`, the test-owned real
watcher and readiness handshake, and the rejection and state checks. No sleeps
for synchronization, ownership changes, deadline changes, broad exception
suppression, skips, or type-check bypasses.
