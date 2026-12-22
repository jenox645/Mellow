"""Security audit (#130), Analytics' custom SQL: one SELECT on MellowDLP's own tables, nothing else.

Every attack tried is kept here. Before #130 each of the refused queries below ran: a single
SELECT read any file the user can read, listed folders, showed the settings and the database's
path, or made DuckDB download an extension from the network and load it.
"""
import re
from pathlib import Path

import duckdb
import pytest

from mellow import analytics

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def secret(tmp_path):
    path = tmp_path / "token.csv"
    path.write_text("token,value\nhunter2,1\n", encoding="utf-8")
    analytics.init_db()
    return path.as_posix()


READS_OUTSIDE = [
    "SELECT * FROM read_text('{f}')",
    "SELECT * FROM read_blob('{f}')",
    "SELECT * FROM read_csv('{f}')",
    "SELECT * FROM read_csv_auto('{f}')",
    "SELECT * FROM sniff_csv('{f}')",
    "SELECT * FROM '{f}'",                                         # a replacement scan
    "SELECT * FROM \"{f}\"",
    "SELECT * FROM downloads, '{f}'",
    "SELECT * FROM downloads WHERE title IN (SELECT content FROM read_text('{f}'))",
    "SELECT (SELECT content FROM read_text('{f}'))",
    "SELECT * FROM (SELECT * FROM (SELECT * FROM read_text('{f}')))",
    "WITH x AS (SELECT * FROM read_text('{f}')) SELECT * FROM x",
    "WITH RECURSIVE x AS (SELECT * FROM '{f}') SELECT * FROM x",
    # A CTE named like the file is only a CTE inside its own WITH
    "SELECT * FROM (WITH \"{f}\" AS (SELECT 1) SELECT 1), '{f}'",
    "WITH a AS (SELECT * FROM '{f}'), \"{f}\" AS (SELECT 1) SELECT * FROM a",
    # ... and not in its own body: DuckDB read the file there (found after 2.17.0)
    "WITH \"{f}\" AS (SELECT * FROM \"{f}\") SELECT * FROM \"{f}\"",
    "WITH RECURSIVE \"{f}\" AS (SELECT * FROM \"{f}\") SELECT * FROM \"{f}\"",
    "WITH RECURSIVE \"{f}\" AS (SELECT * FROM \"{f}\" UNION SELECT * FROM \"{f}\") SELECT * FROM \"{f}\"",
    # ... nor by any other name than its own: \u212a is the Kelvin sign, which Python's lower() makes a k
    "WITH \"{K}\" AS (SELECT 1) SELECT * FROM \"{f}\"",
    "WITH pragma_database_list AS (SELECT 1) SELECT * FROM main.pragma_database_list",
    "WITH memory_limit AS (SELECT 1) SELECT * FROM (SHOW memory_limit)",
    "WITH \"pg_catalog.pg_settings\" AS (SELECT 1) SELECT * FROM (SHOW \"pg_catalog.pg_settings\")",
    # Plain functions: one that plans SQL given as text (its error quotes the file), one that reads settings
    "SELECT json_serialize_plan('SELECT nosuch FROM read_csv(''{f}'', header=true, all_varchar=true)')",
    "SELECT MAIN.\"Json_Serialize_Plan\"('SELECT nosuch FROM ''{f}''')",
    "SELECT list_transform([1], x -> json_serialize_plan('SELECT nosuch FROM ''{f}'''))",
    "SELECT current_setting('temp_directory')",
    "SELECT * FROM (DESCRIBE '{f}')",
    "SELECT * FROM (SUMMARIZE SELECT * FROM '{f}')",
    "SELECT * FROM glob('/*')",
    "SELECT * FROM query('SELECT * FROM read_text(''{f}'')')",
    "SELECT * FROM query_table('{f}')",
    "SELECT * FROM duckdb_settings()",
    "SELECT * FROM duckdb_databases()",
    "SELECT * FROM duckdb_extensions()",
    "SELECT * FROM pragma_database_list",
    "SELECT * FROM pg_catalog.pg_settings",
    "SELECT * FROM information_schema.tables",
    "SELECT * FROM system.main.duckdb_settings()",
    "SELECT * FROM temp.main.t",
    "SELECT * FROM mellow_dlp.main.downloads, read_text('{f}')",
    "SELECT * FROM 'https://example.invalid/x.csv'",
    "SELECT * FROM read_parquet('{f}')",
    "SELECT * FROM read_json('{f}')",
    "SELECT * FROM sqlite_scan('{f}', 't')",
]


@pytest.mark.parametrize("sql", READS_OUTSIDE)
def test_a_select_reads_nothing_but_mellows_own_tables(secret, sql):
    result = analytics.run_query(sql.format(f=secret, K=secret.replace("token", "to\u212aen")))
    assert result["error"], sql
    assert result["rows"] == []
    assert "hunter2" not in result["error"]


def test_the_refusal_names_what_was_read_and_what_may_be():
    analytics.init_db()
    error = analytics.run_query("SELECT * FROM read_text('/etc/hostname')")["error"]
    assert "read_text()" in error
    assert all(table in error for table in analytics.QUERY_TABLES)


def test_a_function_of_an_extension_is_never_downloaded(monkeypatch):
    # DuckDB fetched the spatial (or sqlite) extension from the network on first use and ran it
    analytics.init_db()
    result = analytics.run_query("SELECT st_point(1, 2)")
    assert result["error"]
    with analytics.get_conn() as con:
        settings = dict(con.execute(
            "SELECT name, value FROM duckdb_settings() WHERE name LIKE 'auto%_known_extensions'").fetchall())
    assert settings == {"autoinstall_known_extensions": "false", "autoload_known_extensions": "false"}


@pytest.mark.parametrize("sql", [
    "SELECT * FROM read_text('{f}')",
    "SELECT * FROM '{f}'",
    "SELECT json_serialize_plan('SELECT nosuch FROM read_csv(''{f}'', header=true)')",
    "ATTACH '{f}' AS other",
    "COPY downloads TO '{f}.out'",
    "SET enable_external_access = true",
])
def test_the_database_itself_reaches_no_other_file(secret, sql):
    """Behind the check: what a query would still find when one gets past it."""
    with analytics.get_conn() as con:
        try:
            answer = str(con.execute(sql.format(f=secret)).fetchall())
        except duckdb.Error as exc:
            answer = str(exc)
            assert "disabled by configuration" in answer or "Cannot" in answer, answer
        else:
            assert "json_serialize_plan" in sql and "disabled by configuration" in answer, answer
    assert "hunter2" not in answer
    assert not Path(secret + ".out").exists()


@pytest.mark.parametrize("sql", [
    "SELECT COUNT(*) FROM downloads",
    "SELECT COUNT(*) FROM main.downloads",
    "SELECT COUNT(*) FROM \"Downloads\"",
    "SELECT 1 + 1",
    "SELECT * FROM range(3)",
    "SELECT * FROM generate_series(1, 3)",
    "SELECT unnest([1, 2, 3])",
    "WITH d AS (SELECT * FROM downloads), e AS (SELECT * FROM d) SELECT COUNT(*) FROM e",
    "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 3) SELECT COUNT(*) FROM n",
    "WITH RECURSIVE n(i) AS (SELECT 1 UNION SELECT i + 1 FROM (SELECT * FROM N) WHERE i < 3) SELECT * FROM n",
    "WITH downloads AS (SELECT * FROM downloads) SELECT COUNT(*) FROM downloads",
    "WITH d AS (SELECT 1 AS x), e AS (WITH d AS (SELECT x + 1 AS x FROM d) SELECT * FROM d) SELECT * FROM e, d",
    "SELECT * FROM (WITH d AS (SELECT * FROM downloads) SELECT COUNT(*) FROM d)",
    "SELECT COUNT(*) FROM library l LEFT JOIN sync_log s ON s.library_id = l.id",
    "SELECT COUNT(*) FROM sync_reports WHERE folder IN (SELECT folder FROM library)",
    "SELECT * FROM (DESCRIBE downloads)",
    "SELECT * FROM (SHOW TABLES)",
    "SELECT * FROM (SUMMARIZE downloads)",
])
def test_queries_on_mellows_tables_still_run(sql):
    analytics.init_db()
    result = analytics.run_query(sql)
    assert result["error"] is None, (sql, result["error"])


def _presets() -> list[str]:
    source = (ROOT / "gui" / "pages" / "signal-logic.js").read_text(encoding="utf-8")
    found = re.findall(r"sql: \"((?:[^\"\\]|\\.)*)\"", source)
    assert len(found) >= 10
    return [s.encode().decode("unicode_escape") for s in found]


def test_every_preset_of_the_sql_terminal_still_runs():
    analytics.init_db()
    for sql in _presets():
        result = analytics.run_query(sql)
        assert result["error"] is None, (sql, result["error"])
