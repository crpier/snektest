Example: use specific expected values and an exact exception type.
Keep each operation next to its assertion. Put only the expression
that should raise inside assert_raises, with other checks outside it.

    queue = ["red", "blue"]
    assert_eq(queue[0], "red")
    assert_eq(queue.pop(0), "red")
    assert_eq(queue, ["blue"])
    with assert_raises(ValueError):
        queue.remove("absent")
