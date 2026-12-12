For before/after checks take immutable snapshots with ordinary Python. Put expected exceptions inside the measured region. For example, on an unrelated game board:

    before = board.score()
    with assert_raises(ValueError):
        board.illegal_move()
    assert_eq(board.score(), before)

    total = board.red + board.blue
    board.swap_colors()
    assert_eq(board.red + board.blue, total)
