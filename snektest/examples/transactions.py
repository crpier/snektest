"""SQLite fixture cookbook. Save as test_transactions.py and run it with Snektest.

Use a rollback-only fixture to isolate test writes. If the transaction must
commit or roll back based on an exception, wrap the work and assertions in the
test itself. SQLite's `with db:` manages the transaction, not the connection;
use `closing` for ownership and savepoints for nested units of work.
"""

lazy import sqlite3
lazy from collections.abc import Generator
lazy from contextlib import closing
lazy from pathlib import Path

lazy from snektest import (
    AssertionFailure,
    assert_eq,
    assert_is_not,
    assert_raises,
    fixture,
    temporary_directory,
    test,
)


@fixture
def database_path() -> Generator[Path]:
    path = temporary_directory() / "orders.sqlite3"
    with closing(sqlite3.connect(path, autocommit=False)) as db, db:
        _ = db.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY)")
    try:
        yield path
    finally:
        # Example check: after connection teardown, a new connection sees no writes.
        with closing(sqlite3.connect(path, autocommit=False)) as observer:
            assert_eq(observer.execute("SELECT id FROM orders").fetchall(), [])


@fixture
def rollback_connection(path: Path) -> Generator[sqlite3.Connection]:
    with closing(sqlite3.connect(path, autocommit=False)) as db:
        try:
            # Keep setup inside the cleanup region, in case it fails before yield.
            _ = db.execute("SELECT id FROM orders LIMIT 0")
            yield db
        finally:
            db.rollback()  # Discard writes regardless of test outcome.


@fixture
def order_cursor(db: sqlite3.Connection) -> Generator[sqlite3.Cursor]:
    # The cursor needs the connection alive even when it closes.
    with closing(db.cursor()) as cursor:
        yield cursor


@test(mark="medium")
def test_share_transaction() -> None:
    path = database_path()
    # Load the owner first so it closes after its borrowers. Pass the same value
    # to both, rather than calling rollback_connection(path) for each borrower.
    db = rollback_connection(path)
    writer = order_cursor(db)
    reader = order_cursor(db)
    _ = writer.execute("INSERT INTO orders VALUES (1)")
    assert_eq(reader.execute("SELECT id FROM orders").fetchall(), [(1,)])

    # Same fixture and arguments, but a fresh connection per call, not per test.
    other = rollback_connection(path)
    assert_is_not(other, db)
    assert_eq(other.execute("SELECT id FROM orders").fetchall(), [])


@test(mark="medium")
def test_assertion_rolls_back() -> None:
    path = database_path()
    with closing(sqlite3.connect(path, autocommit=False)) as db:
        # Catch outside the transaction: `db` sees the assertion before the catcher.
        with assert_raises(AssertionFailure, match="order validation"), db:
            _ = db.execute("INSERT INTO orders VALUES (1)")
            rows = db.execute("SELECT id FROM orders").fetchall()
            assert_eq(rows, [(1,)])
            assert_eq(rows, [(2,)], msg="order validation")

        # Check while the same connection is still open, before close can roll back.
        assert_eq(db.execute("SELECT id FROM orders").fetchall(), [])
