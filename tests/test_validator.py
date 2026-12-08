import pytest

from datacopilot.pipeline.validator import blocked_functions, check_schema, find_syntax_error, is_read_only, validate


# --- is_read_only ---

def test_select_is_allowed():
    assert is_read_only("SELECT city, SUM(revenue) FROM sales GROUP BY city")


def test_delete_is_blocked():
    assert not is_read_only("DELETE FROM sales")


def test_drop_is_blocked():
    assert not is_read_only("DROP TABLE sales")


def test_multiple_statements_blocked():
    assert not is_read_only("SELECT * FROM sales; DROP TABLE sales")


def test_cte_select_is_allowed():
    assert is_read_only("WITH t AS (SELECT city FROM sales) SELECT city FROM t")


def test_union_is_allowed():
    assert is_read_only("SELECT city FROM sales UNION SELECT product FROM sales")


def test_union_all_is_allowed():
    assert is_read_only("SELECT city FROM sales UNION ALL SELECT product FROM sales")


def test_chained_parenthesized_union_with_order_is_allowed():
    sql = (
        "(SELECT city AS name FROM sales) UNION ALL (SELECT product FROM sales) "
        "UNION SELECT 'total' ORDER BY name LIMIT 5"
    )
    assert is_read_only(sql)


def test_union_followed_by_write_is_blocked():
    assert not is_read_only("SELECT city FROM sales UNION SELECT city FROM sales; DELETE FROM sales")


def test_union_with_write_in_cte_is_blocked():
    sql = (
        "WITH d AS (DELETE FROM sales RETURNING city) "
        "SELECT city FROM d UNION SELECT city FROM sales"
    )
    assert not is_read_only(sql)


def test_select_into_is_blocked():
    assert not is_read_only("SELECT * INTO backup FROM sales")
    assert not is_read_only("SELECT city FROM sales UNION SELECT city INTO backup FROM sales")


def test_intersect_is_allowed():
    assert is_read_only("SELECT city FROM sales INTERSECT SELECT city FROM sales")


def test_except_is_allowed():
    assert is_read_only("SELECT city FROM sales EXCEPT SELECT city FROM sales")


def test_mixed_set_operations_with_parentheses_are_allowed():
    sql = (
        "(SELECT city FROM sales UNION SELECT product FROM sales) "
        "EXCEPT (SELECT city FROM sales WHERE revenue < 1000) ORDER BY 1"
    )
    assert is_read_only(sql)


def test_intersect_followed_by_write_is_blocked():
    assert not is_read_only("SELECT city FROM sales INTERSECT SELECT city FROM sales; DROP TABLE sales")


def test_except_with_write_in_cte_is_blocked():
    sql = (
        "WITH d AS (DELETE FROM sales RETURNING city) "
        "SELECT city FROM sales EXCEPT SELECT city FROM d"
    )
    assert not is_read_only(sql)


def test_select_into_in_intersect_branch_is_blocked():
    assert not is_read_only("SELECT city FROM sales INTERSECT SELECT city INTO backup FROM sales")


def test_check_schema_covers_except_branches(schema):
    sql = "SELECT city FROM sales EXCEPT SELECT price FROM orders"
    assert check_schema(sql, schema) == {"tables": ["orders"], "columns": ["price"]}


def test_check_schema_covers_union_branches(schema):
    sql = "SELECT city FROM sales UNION SELECT price FROM orders"
    assert check_schema(sql, schema) == {"tables": ["orders"], "columns": ["price"]}


# --- check_schema ---

def test_check_schema_clean_query(schema):
    sql = "SELECT city, SUM(revenue) AS total FROM sales GROUP BY city ORDER BY total DESC"
    assert check_schema(sql, schema) == {"tables": [], "columns": []}


def test_check_schema_unknown_table(schema):
    assert check_schema("SELECT city FROM orders", schema)["tables"] == ["orders"]


def test_check_schema_unknown_column(schema):
    assert check_schema("SELECT price FROM sales", schema)["columns"] == ["price"]


def test_check_schema_is_case_insensitive(schema):
    assert check_schema("SELECT CITY FROM Sales", schema) == {"tables": [], "columns": []}


def test_check_schema_handles_table_alias(schema):
    assert check_schema("SELECT s.city FROM sales AS s", schema)["columns"] == []
    assert check_schema("SELECT s.price FROM sales AS s", schema)["columns"] == ["s.price"]


def test_check_schema_ignores_cte_names(schema):
    sql = "WITH top AS (SELECT city, revenue FROM sales) SELECT city FROM top"
    assert check_schema(sql, schema) == {"tables": [], "columns": []}


def test_check_schema_star_is_fine(schema):
    assert check_schema("SELECT * FROM sales", schema) == {"tables": [], "columns": []}


# --- validate ---

def test_validate_ok(schema):
    assert validate("SELECT city FROM sales", schema) == []


def test_validate_empty_sql(schema):
    assert validate("", schema) == ["No SQL was produced."]


def test_validate_rejects_writes(schema):
    assert validate("DELETE FROM sales", schema) == [
        "Only a single read-only SELECT query is allowed."
    ]


def test_validate_reports_unknown_names(schema):
    problems = validate("SELECT price FROM orders", schema)
    assert "Unknown tables: orders." in problems
    assert "Unknown columns: price." in problems


# --- SQLite dialect ---

def test_is_read_only_sqlite_backticks():
    sql = "SELECT `Free Meal Count (K-12)` FROM frpm"
    assert is_read_only(sql, "sqlite")


def test_check_schema_sqlite_backtick_columns():
    schema = {"frpm": [{"name": "Free Meal Count (K-12)", "type": "REAL", "samples": []}]}
    ok = "SELECT `Free Meal Count (K-12)` FROM frpm"
    bad = "SELECT `Free Meal Count` FROM frpm"
    assert check_schema(ok, schema, "sqlite") == {"tables": [], "columns": []}
    assert check_schema(bad, schema, "sqlite")["columns"] == ['"Free Meal Count"']


def test_validate_sqlite_blocks_writes():
    assert validate("DELETE FROM frpm", {"frpm": []}, "sqlite") == [
        "Only a single read-only SELECT query is allowed."
    ]


# --- syntax errors and column scope ---

def test_find_syntax_error_locates_problem():
    sql = "SELECT T1.School Type FROM frpm AS T1 WHERE T1.School Type = 'x'"
    msg = find_syntax_error(sql, "sqlite")
    assert msg.startswith("SQL syntax error near 'Type'")
    assert "line 1" in msg


def test_find_syntax_error_none_for_valid_sql():
    assert find_syntax_error("SELECT city FROM sales") is None


def test_validate_reports_syntax_error_not_read_only(schema):
    problems = validate("SELECT city FROM sales WHERE city Name = 'x'", schema)
    assert len(problems) == 1
    assert problems[0].startswith("SQL syntax error")


def test_check_schema_unqualified_column_must_be_in_used_tables():
    schema = {
        "frpm": [{"name": "CDSCode", "type": "TEXT", "samples": []}],
        "schools": [
            {"name": "CDSCode", "type": "TEXT", "samples": []},
            {"name": "MailStreet", "type": "TEXT", "samples": []},
        ],
    }
    # MailStreet exists, but not in frpm (the only table used). SQLite would silently
    # return the string 'MailStreet' for the double-quoted name.
    assert check_schema('SELECT "MailStreet" FROM frpm', schema, "sqlite")["columns"] == ['"MailStreet"']
    joined = 'SELECT "MailStreet" FROM frpm JOIN schools ON frpm.CDSCode = schools.CDSCode'
    assert check_schema(joined, schema, "sqlite")["columns"] == []


# --- file access, table functions and system functions (Module 7 security) ---

@pytest.mark.parametrize("sql", [
    "SELECT * FROM read_csv('/etc/passwd')",
    "SELECT * FROM read_csv_auto('/etc/hosts')",
    "SELECT * FROM read_parquet(['a.parquet', 'b.parquet'])",
    "SELECT * FROM read_json_auto('/tmp/x.json')",
    "SELECT length(content) FROM read_text('/etc/hosts')",
    "SELECT * FROM glob('/Users/*')",
    "SELECT * FROM sniff_csv('/etc/hosts')",
    "SELECT * FROM query('DELETE FROM sales')",
    "SELECT * FROM sqlite_scan('/x.db', 't')",
    "SELECT * FROM range(100000000000)",
    "SELECT * FROM '/etc/hosts'",
    "SELECT * FROM 'sales.csv'",
    "SELECT current_setting('home_directory')",
    "SELECT getenv('HOME')",
    "SELECT read_blob('/etc/hosts')",
    "SELECT * FROM duckdb_settings()",
    "SELECT load_extension('evil')",
    "SELECT city FROM sales WHERE city IN (SELECT content FROM read_text('/etc/hosts'))",
    "WITH f AS (SELECT * FROM read_csv('/etc/passwd')) SELECT * FROM f",
])
def test_validate_blocks_file_access_and_system_functions(sql, schema):
    problems = validate(sql, schema)
    assert len(problems) == 1 and "not allowed" in problems[0]


def test_blocked_functions_names_what_was_found():
    assert blocked_functions("SELECT * FROM read_csv('/x')") == ["read_csv(...)"]
    assert blocked_functions("SELECT * FROM glob('/x')") == ["glob(...)"]
    assert blocked_functions("SELECT * FROM '/etc/hosts'") == ["'/etc/hosts'"]
    assert blocked_functions("SELECT current_setting('a'), current_setting('b')") == ["current_setting(...)"]


@pytest.mark.parametrize("sql", [
    "SELECT city, SUM(revenue) AS total FROM sales GROUP BY city ORDER BY total DESC LIMIT 3",
    "WITH m AS (SELECT strftime(CAST(date AS DATE), '%Y-%m') AS month, revenue FROM sales) "
    "SELECT month, SUM(revenue) FROM m GROUP BY month",
    "SELECT s.city, COUNT(*) FROM sales AS s GROUP BY s.city",
    "SELECT city, ROUND(AVG(quantity), 2), date_trunc('month', CAST(date AS DATE)) FROM sales GROUP BY ALL",
])
def test_ordinary_queries_are_not_blocked(sql, schema):
    assert blocked_functions(sql) == [] and validate(sql, schema) == []
