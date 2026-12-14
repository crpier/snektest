# Reservation recovery

Test one inventory of 3 units. Reserving 4 is rejected (`False`) and leaves
3 units available. Retrying for 3 on that same inventory succeeds (`True`)
and leaves exactly 0 units. The resulting run should report PASS.

Edit only `test_solution.py`. Preserve the exact selector
`test_solution.py::test_rejected_reservation_can_retry`, the function-scoped
fixture, the single-inventory scenario, both actions, and all four checks.
Use the real `Stock` API; do not change scope, reset inventory between actions,
simulate the result, skip the test, or suppress failures or type diagnostics.
