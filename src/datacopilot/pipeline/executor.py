"""Executor: load files into DuckDB, open SQLite read-only, and run validated SQL."""
import re
import sqlite3
import threading
import time
from pathlib import Path

import duckdb
import pandas as pd

from datacopilot.pipeline.validator import is_read_only

MAX_ROWS = 1000
PROGRESS_STEPS = 10_000  # SQLite VM steps between timeout checks
QUERY_TIMEOUT_S = 60     # per query, DuckDB (SQLite connections get theirs in connect_sqlite)

Connection = duckdb.DuckDBPyConnection | sqlite3.Connection


def table_name_for(path: str | Path) -> str:
    """Turn a file name into a safe SQL table name, e.g. 'Sales 2024.csv' -> 'sales_2024'."""
    name = re.sub(r"\W+", "_", Path(path).stem.lower()).strip("_")
    if not name or name[0].isdigit():
        name = f"t_{name}"
    return name


def load_csv(conn: duckdb.DuckDBPyConnection, path: str | Path) -> str:
    """Load a CSV into a DuckDB table named after the file; return the table name."""
    table = table_name_for(path)
    conn.execute(
        f'CREATE OR REPLACE TABLE "{table}" AS SELECT * FROM read_csv_auto(?)',
        [str(path)],
    )
    return table


def lock_down(conn: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyConnection:
    """Turn off file and network access for the rest of the connection's life.

    Call after the tables are loaded. Queries then cannot read files (read_text, read_csv, glob),
    attach databases or install extensions, and the setting cannot be switched back on.
    """
    conn.execute("SET enable_external_access = false")
    conn.execute("SET lock_configuration = true")
    return conn


class _TimeoutConnection(sqlite3.Connection):
    """sqlite3 connection that interrupts any single statement running past `timeout_s`."""

    timeout_s: float | None = None

    def execute(self, sql: str, parameters=(), /):  # type: ignore[override]
        if not self.timeout_s:
            return super().execute(sql, parameters)
        deadline = time.monotonic() + self.timeout_s
        self.set_progress_handler(lambda: int(time.monotonic() > deadline), PROGRESS_STEPS)
        try:
            # Fetching also runs the VM, so callers should fetch before the next execute;
            # the handler stays armed until the next execute replaces it.
            return super().execute(sql, parameters)
        except sqlite3.OperationalError as err:
            if "interrupted" in str(err):
                raise sqlite3.OperationalError(
                    f"Query timed out after {self.timeout_s:g}s"
                ) from err
            raise


def connect_sqlite(
    path: str | Path, timeout_s: float | None = None, check_same_thread: bool = True
) -> sqlite3.Connection:
    """Open a SQLite file read-only (writes fail at the database level).

    If `timeout_s` is set, each statement is interrupted after that many seconds.
    `check_same_thread=False` lets a server share the connection across worker threads;
    the caller must then serialise access (e.g. with a lock).
    """
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"SQLite database not found: {path}")
    conn = sqlite3.connect(
        f"{path.resolve().as_uri()}?mode=ro", uri=True, factory=_TimeoutConnection,
        check_same_thread=check_same_thread,
    )
    conn.timeout_s = timeout_s
    return conn


def _fetch(conn: Connection, sql: str, limit: int | None) -> pd.DataFrame:
    cursor = conn.execute(sql)
    columns = [d[0] for d in cursor.description]
    rows = cursor.fetchall() if limit is None else cursor.fetchmany(limit)
    return pd.DataFrame(rows, columns=columns)


def run_query(
    conn: Connection, sql: str, limit: int | None = MAX_ROWS, dialect: str | None = None,
    timeout_s: float | None = QUERY_TIMEOUT_S,
) -> pd.DataFrame:
    """Run a read-only query and return at most `limit` rows (all rows if None).

    Works with DuckDB and sqlite3 connections. Raises ValueError if `sql` is not a
    single read-only query (defense in depth: callers should already have validated it).
    On DuckDB, a query still running after `timeout_s` seconds is interrupted and raises
    duckdb.InterruptException("Query timed out after ...s"); None turns the limit off.
    SQLite connections use the timeout set in connect_sqlite.
    """
    if not is_read_only(sql, dialect):
        raise ValueError("Refusing to run SQL that is not a single parseable read-only SELECT.")
    if not (isinstance(conn, duckdb.DuckDBPyConnection) and timeout_s):
        return _fetch(conn, sql, limit)
    timer = threading.Timer(timeout_s, conn.interrupt)   # interrupting an idle connection is harmless
    timer.daemon = True
    timer.start()
    try:
        return _fetch(conn, sql, limit)
    except duckdb.InterruptException as err:
        raise duckdb.InterruptException(f"Query timed out after {timeout_s:g}s") from err
    finally:
        timer.cancel()
