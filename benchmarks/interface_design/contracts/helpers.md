Use from probe import assert_unchanged, assert_conserved for applicable before/after checks. Pass a synchronous no-argument function returning an immutable scalar or nested tuple (integer total for assert_conserved). Both with and async with work. They compare on normal exit; put expected exceptions inside. For example, on an unrelated game board:

    with assert_unchanged(board.score):
        with assert_raises(ValueError):
            board.illegal_move()

    with assert_conserved(lambda: board.red + board.blue):
        board.swap_colors()
