Example: after a rejected operation, prove what is still forbidden
and what still works. Use public behavior on the same resource,
then check the result of the next valid operation and the remaining state.

    queue = ["red", "blue"]
    with assert_raises(ValueError):
        queue.remove("absent")
    assert_eq(queue[0], "red")
    assert_eq(queue.pop(0), "red")
    assert_eq(queue, ["blue"])
