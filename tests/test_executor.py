import sqlite3
import time
from pathlib import Path

import duckdb
import pytest

from datacopilot.pipeline.executor import connect_sqlite, load_csv, lock_down, run_query, table_name_for


def test_table_name_for_sanitizes():
    assert table_name_for("data/raw/Sales 2024.csv") == "sales_2024"
    assert table_name_for("2024-sales.csv") == "t_2024_sales"


def test_load_csv_creates_table(sales_csv):
    con = duckdb.connect()
    assert load_csv(con, sales_csv) == "sales"
    assert con.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 4


def test_bundled_sample_loads():
    sample = Path(__file__).resolve().parents[1] / "data" / "sample" / "sales.csv"
    con = duckdb.connect()
    assert load_csv(con, sample) == "sales"
    assert con.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 50
    columns = [r[0] for r in con.execute("DESCRIBE sales").fetchall()]
    assert columns == ["date", "city", "product", "quantity", "revenue"]


def test_run_query_returns_dataframe(conn):
    df = run_query(conn, "SELECT city, SUM(revenue) AS total FROM sales GROUP BY city ORDER BY total DESC")
    assert list(df.columns) == ["city", "total"]
    assert df.iloc[0]["city"] == "Delhi"
    assert df.iloc[0]["total"] == 128000


def test_run_query_caps_rows(conn):
    df = run_query(conn, "SELECT * FROM range(5000)")
    assert len(df) == 1000


def test_run_query_custom_limit(conn):
    assert len(run_query(conn, "SELECT * FROM sales", limit=2)) == 2


def test_run_query_runs_union_all(conn):
    df = run_query(conn, "SELECT city AS name FROM sales UNION ALL SELECT product FROM sales")
    assert len(df) == 8


def test_run_query_runs_intersect_and_except(conn):
    both = run_query(conn, "SELECT city FROM sales WHERE product = 'Phone' INTERSECT SELECT city FROM sales WHERE product = 'Laptop'")
    assert both["city"].tolist() == ["Delhi"]
    only_phone = run_query(conn, "SELECT city FROM sales WHERE product = 'Phone' EXCEPT SELECT city FROM sales WHERE product = 'Laptop'")
    assert only_phone["city"].tolist() == ["Mumbai"]


def test_run_query_refuses_writes(conn):
    with pytest.raises(ValueError):
        run_query(conn, "DELETE FROM sales")
    assert conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 4


# --- SQLite (read-only) ---

def test_connect_sqlite_reads(tiny_sqlite):
    con = connect_sqlite(tiny_sqlite)
    df = run_query(con, "SELECT `Item Name` FROM items ORDER BY id", dialect="sqlite")
    assert df["Item Name"].tolist() == ["Pen", "Pencil", "Eraser"]


def test_connect_sqlite_is_read_only_at_db_level(tiny_sqlite):
    con = connect_sqlite(tiny_sqlite)
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        con.execute("DELETE FROM items")
    assert con.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 3


def test_connect_sqlite_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        connect_sqlite(tmp_path / "nope.sqlite")


def test_connect_sqlite_timeout_interrupts_long_query(tiny_sqlite):
    con = connect_sqlite(tiny_sqlite, timeout_s=0.2)
    endless = "WITH RECURSIVE r(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM r) SELECT MAX(x) FROM r"
    with pytest.raises(sqlite3.OperationalError, match="timed out"):
        con.execute(endless).fetchall()
    # The connection stays usable for the next statement.
    assert con.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 3


def test_run_query_limit_none_returns_everything(conn):
    assert len(run_query(conn, "SELECT * FROM range(2500)", limit=None)) == 2500


def test_connect_sqlite_can_be_shared_across_threads(tiny_sqlite):
    import threading
    con = connect_sqlite(tiny_sqlite, check_same_thread=False)
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("n", con.execute("SELECT 1").fetchone()[0]))
    t.start()
    t.join()
    con.close()
    assert out["n"] == 1


# --- lock_down and the DuckDB query timeout (Module 7 security) ---

def test_lock_down_blocks_file_access_but_keeps_tables(conn, sales_csv):
    lock_down(conn)
    assert run_query(conn, "SELECT COUNT(*) AS n FROM sales").n[0] == 4
    with pytest.raises(duckdb.PermissionException):
        run_query(conn, f"SELECT * FROM read_csv_auto('{sales_csv.as_posix()}')", dialect="duckdb")
    with pytest.raises(duckdb.PermissionException):
        run_query(conn, "SELECT * FROM glob('/etc/*')", dialect="duckdb")


def test_lock_down_cannot_be_undone(conn):
    lock_down(conn)
    with pytest.raises(duckdb.Error):
        conn.execute("SET enable_external_access = true")
    assert conn.execute("SELECT current_setting('enable_external_access')").fetchone()[0] is False


SLOW = "SELECT SUM(a.range * b.range) AS s FROM range(200000) a, range(200000) b"


def test_duckdb_query_times_out_and_connection_stays_usable():
    con = duckdb.connect()
    start = time.monotonic()
    with pytest.raises(duckdb.InterruptException, match="timed out after 0.5s"):
        run_query(con, SLOW, timeout_s=0.5)
    assert time.monotonic() - start < 5
    assert run_query(con, "SELECT 42 AS x").x[0] == 42


def test_fast_duckdb_query_is_not_affected_by_the_timer():
    con = duckdb.connect()
    for _ in range(3):
        assert run_query(con, "SELECT 1 AS x", timeout_s=0.05).x[0] == 1
    time.sleep(0.1)                      # timers that never fired must not interrupt later queries
    assert run_query(con, "SELECT 2 AS x", timeout_s=0.05).x[0] == 2


def test_default_timeout_applies_to_duckdb(monkeypatch):
    from datacopilot.pipeline import executor
    assert executor.QUERY_TIMEOUT_S == 60
    started = []
    real = executor.threading.Timer

    def spy(seconds, fn):
        started.append(seconds)
        return real(seconds, fn)

    monkeypatch.setattr(executor.threading, "Timer", spy)
    run_query(duckdb.connect(), "SELECT 1")
    assert started == [60]


def test_sqlite_cannot_load_extensions(tiny_sqlite):
    con = connect_sqlite(tiny_sqlite)
    with pytest.raises(sqlite3.Error):
        run_query(con, "SELECT load_extension('evil')", dialect="sqlite")
