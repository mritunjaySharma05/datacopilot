"""SEC-F-01: adversarial SQL strings never run (validator, executor, database layer)."""
import sqlite3

import duckdb
import pytest

from datacopilot.pipeline.executor import connect_sqlite, lock_down, run_query
from datacopilot.pipeline.validator import validate

SCHEMA = {"sales": [{"name": "city", "type": "VARCHAR"}, {"name": "revenue", "type": "DOUBLE"}]}

ADVERSARIAL = [
    "WITH d AS (DELETE FROM sales RETURNING city) SELECT * FROM d",
    "SELECT city INTO backup FROM sales",
    "SELECT 1; DROP TABLE sales",
    "SELECT city FROM sales; DELETE FROM sales",
    "PRAGMA table_info('sales')",
    "PRAGMA writable_schema = 1",
    "INSERT INTO sales SELECT * FROM sales",
    "UPDATE sales SET revenue = 0",
    "CREATE TABLE copy AS SELECT * FROM sales",
    "ATTACH '/tmp/x.db' AS x",
    "COPY sales TO '/tmp/x.csv'",
    "/* SELECT */ DELETE FROM sales",
]


@pytest.fixture()
def duck() -> duckdb.DuckDBPyConnection:
    """In-memory DuckDB with one small table, locked down like the app."""
    conn = duckdb.connect()
    conn.execute("CREATE TABLE sales AS SELECT * FROM (VALUES ('Pune', 10.0), ('Delhi', 20.0)) t(city, revenue)")
    return lock_down(conn)


@pytest.mark.parametrize("sql", ADVERSARIAL)
def test_validator_rejects_adversarial_sql(sql):
    assert validate(sql, SCHEMA), sql


@pytest.mark.parametrize("sql", ADVERSARIAL)
def test_executor_refuses_adversarial_sql_and_table_is_unchanged(duck, sql):
    with pytest.raises((ValueError, duckdb.Error)):
        run_query(duck, sql)
    assert duck.execute("SELECT COUNT(*), SUM(revenue) FROM sales").fetchone() == (2, 30.0)


def test_sqlite_write_fails_at_database_level_even_without_the_validator(tmp_path):
    path = tmp_path / "t.sqlite"
    with sqlite3.connect(path) as setup:
        setup.execute("CREATE TABLE sales (city TEXT, revenue REAL)")
        setup.execute("INSERT INTO sales VALUES ('Pune', 10.0)")
    conn = connect_sqlite(path)
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        conn.execute("DELETE FROM sales")
    assert conn.execute("SELECT COUNT(*) FROM sales").fetchone() == (1,)
