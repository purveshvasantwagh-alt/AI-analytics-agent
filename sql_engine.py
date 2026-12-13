"""Core text-to-SQL engine.

No Streamlit code lives here, so app.py, eval.py and the tests can all import it.

What this file does:
  1. create_connection  - builds the DuckDB table and locks the database down
  2. validate_sql       - lets through ONE read-only SELECT and nothing else
  3. generate_sql_with_retry - asks the LLM for SQL, validates, runs, and feeds
                          errors / empty results back for up to N attempts
"""
import re
import threading
import time

import duckdb
import pandas as pd

MAX_ROWS = 500            # never return more rows than this
QUERY_TIMEOUT_S = 10      # a query running longer than this is interrupted
DEFAULT_MAX_ATTEMPTS = 3  # 1 first try + 2 retries


# --------------------------------------------------------------------------
# Database
# --------------------------------------------------------------------------
def lock_down_connection(conn):
    """Stop queries from reading files and stop anyone changing the settings."""
    conn.execute("SET enable_external_access=false")
    conn.execute("SET lock_configuration=true")


def create_connection(csv_path):
    """Load the CSV into an in-memory DuckDB table, then lock the database."""
    df = pd.read_csv(csv_path)
    conn = duckdb.connect(database=":memory:", read_only=False)
    conn.register("subscriptions_input", df)
    conn.execute("CREATE TABLE subscriptions AS SELECT * FROM subscriptions_input")
    conn.unregister("subscriptions_input")
    lock_down_connection(conn)  # must come AFTER the table is created
    return conn


def get_db_schema(conn):
    schema_info = conn.cursor().execute("DESCRIBE subscriptions;").fetchall()
    schema_str = "Table: subscriptions\nColumns:\n"
    for col in schema_info:
        schema_str += f"- {col[0]} ({col[1]})\n"
    return schema_str


# --------------------------------------------------------------------------
# Cleaning and validation
# --------------------------------------------------------------------------
def clean_sql_output(raw_text):
    """Strips thinking tags, markdown fences and conversational boilerplate."""
    cleaned = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL)
    sql_match = re.search(r"```(?:sql)?\s*(.*?)\s*```", cleaned, re.DOTALL | re.IGNORECASE)
    if sql_match:
        cleaned = sql_match.group(1)
    cleaned = cleaned.replace("```sql", "").replace("```", "").strip()
    return cleaned


_FORBIDDEN_KEYWORDS = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|attach|detach|copy|export|"
    r"import|install|load|pragma|set|call|use|vacuum|checkpoint|grant|merge|"
    r"begin|commit|rollback)\b",
    re.IGNORECASE,
)
# table functions / helpers that can read files or inspect the system
_FORBIDDEN_FUNCTIONS = re.compile(
    r"\b(read_\w+|\w+_scan|glob|sniff_csv|query_table|query|duckdb_\w+|"
    r"pragma_\w+|current_setting)\s*\(",
    re.IGNORECASE,
)


def _blank_comments_and_literals(sql):
    """Remove comments and string contents in ONE pass.

    One pass matters: a '--' inside a string must not be treated as a comment,
    otherwise `SELECT '--'; DROP TABLE x` could hide the DROP from the checks.
    """
    pattern = re.compile(
        r"(--[^\n]*)|(/\*.*?\*/)|('(?:[^']|'')*')|(\"(?:[^\"]|\"\")*\")", re.DOTALL
    )

    def _sub(match):
        if match.group(1) or match.group(2):
            return " "
        return "''" if match.group(3) else '""'

    return pattern.sub(_sub, sql)


def validate_sql(sql):
    """Return (ok, reason). Only a single read-only SELECT / WITH query passes."""
    if not sql or not sql.strip():
        return False, "The SQL was empty."

    # Layer 1: DuckDB's own parser. One statement, and it must be a SELECT.
    try:
        statements = duckdb.extract_statements(sql)
    except Exception as exc:  # syntax error etc.
        return False, f"SQL could not be parsed: {exc}"
    if len(statements) != 1:
        return False, "Only a single SQL statement is allowed."
    if statements[0].type != duckdb.StatementType.SELECT:
        return False, "Only read-only SELECT queries are allowed."

    # Layer 2: text checks on the query with comments and string contents removed.
    stripped = _blank_comments_and_literals(sql)
    if _FORBIDDEN_KEYWORDS.search(stripped):
        return False, "The query contains a forbidden keyword."
    if _FORBIDDEN_FUNCTIONS.search(stripped):
        return False, "The query uses a function that is not allowed."
    return True, ""


# --------------------------------------------------------------------------
# Prompt, execution and the retry loop
# --------------------------------------------------------------------------
def build_prompt(question, schema_text, previous_sql=None, error=None):
    prompt = f"""
You are an expert SQL engineer. Convert the user's natural language question into a valid DuckDB SQL query.

{schema_text}

CRITICAL RULES:
1. Respond ONLY with the executable DuckDB SQL statement.
2. Do NOT write explanations, intros, or wrapping text.
3. Query the 'subscriptions' table.
4. The subscriptions table uses status values 'active' and 'cancelled' (two l's), never 'canceled'.
5. For percentages, use 100.0 * numerator / NULLIF(denominator, 0). Do not use integer division.
6. Write a single read-only SELECT query. Never modify data.

User Question: {question}
"""
    if error:
        prompt += f"""
Your previous SQL was:
{previous_sql}

It failed with this problem: {error}
Fix it using only the columns in the schema above. Return ONLY valid DuckDB SQL.
"""
    return prompt


def execute_query(conn, sql):
    """Run one query on its own cursor, with a time limit and a row cap."""
    cursor = conn.cursor()
    timer = threading.Timer(QUERY_TIMEOUT_S, cursor.interrupt)
    timer.start()
    try:
        return cursor.execute(sql).fetchdf().head(MAX_ROWS)
    finally:
        timer.cancel()
        cursor.close()


def generate_sql_with_retry(question, schema_text, conn, llm, max_attempts=DEFAULT_MAX_ATTEMPTS):
    """Ask the LLM for SQL; validate, run, and feed problems back until it works.

    Returns a dict:
      ok, df, sql, attempts, error, raw, seconds,
      trace  -> one entry per attempt: {attempt, sql, error, llm_s, exec_s}
    """
    started = time.perf_counter()
    trace = []
    last_sql, last_error, raw = None, None, ""

    for attempt in range(1, max_attempts + 1):
        step = {"attempt": attempt, "sql": None, "error": None, "llm_s": 0.0, "exec_s": 0.0}
        trace.append(step)

        # 1) ask the model
        t = time.perf_counter()
        try:
            raw = llm.invoke(build_prompt(question, schema_text, last_sql, last_error)).content
        except Exception as exc:  # API / rate-limit problem, not an SQL problem
            step["llm_s"] = time.perf_counter() - t
            step["error"] = f"LLM call failed: {exc}"
            continue
        step["llm_s"] = time.perf_counter() - t

        candidate = clean_sql_output(raw)
        step["sql"] = candidate

        # 2) validate (runs on EVERY attempt, including retries)
        ok, reason = validate_sql(candidate)
        if not ok:
            step["error"] = reason
            last_sql, last_error = candidate, reason
            continue

        # 3) execute
        t = time.perf_counter()
        try:
            df = execute_query(conn, candidate)
        except Exception as exc:
            step["exec_s"] = time.perf_counter() - t
            step["error"] = str(exc)
            last_sql, last_error = candidate, str(exc)
            continue
        step["exec_s"] = time.perf_counter() - t

        # 4) an empty table is suspicious: retry once if attempts remain
        if df.empty and attempt < max_attempts:
            message = (
                "The query ran but returned no rows. Check the filter values "
                "(status is 'active' or 'cancelled') and the columns you filtered on."
            )
            step["error"] = message
            last_sql, last_error = candidate, message
            continue

        return {
            "ok": True, "df": df, "sql": candidate, "attempts": attempt,
            "error": None, "raw": raw, "trace": trace,
            "seconds": time.perf_counter() - started,
        }

    return {
        "ok": False, "df": None, "sql": last_sql, "attempts": max_attempts,
        "error": last_error or trace[-1]["error"], "raw": raw, "trace": trace,
        "seconds": time.perf_counter() - started,
    }