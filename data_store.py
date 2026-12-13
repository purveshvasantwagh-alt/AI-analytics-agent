from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd


SCHEMA_DESCRIPTIONS = {
    "plan": "subscription contract category",
    "status": "whether the customer is active or cancelled",
    "monthly_price": "monthly subscription charge in the sample data",
    "tenure_months": "customer tenure in months",
}
IDENTIFIER_COLUMNS = {"id", "user_id", "customer_id", "email", "phone", "name", "address"}


def load_connection(csv_path: str | Path) -> duckdb.DuckDBPyConnection:
    """Load the trusted portfolio CSV, then disable DuckDB external access."""
    frame = pd.read_csv(csv_path)
    frame = frame.loc[:, [not str(column).lower().startswith("unnamed:") for column in frame.columns]]
    connection = duckdb.connect(database=":memory:")
    connection.register("_subscriptions_input", frame)
    connection.execute("CREATE TABLE subscriptions AS SELECT * FROM _subscriptions_input")
    connection.unregister("_subscriptions_input")
    connection.execute("SET enable_external_access = false")
    connection.execute("SET lock_configuration = true")
    return connection


def schema_context(connection: duckdb.DuckDBPyConnection) -> str:
    """Return schema and low-cardinality categories without exposing identifier samples."""
    columns = connection.execute("DESCRIBE subscriptions").fetchall()
    lines = [
        "Table: subscriptions",
        "Table grain: one row is one customer subscription record.",
        "For a generic customer or record count use COUNT(*); use COUNT(DISTINCT user_id) only when unique customers are explicitly requested.",
    ]
    for column_name, data_type, *_ in columns:
        name = str(column_name)
        line = f"- {name} ({data_type}): {SCHEMA_DESCRIPTIONS.get(name, 'dataset column')}"
        if name.lower() not in IDENTIFIER_COLUMNS:
            safe_name = name.replace('"', '""')
            try:
                rows = connection.execute(
                    f'SELECT DISTINCT "{safe_name}" FROM subscriptions WHERE "{safe_name}" IS NOT NULL LIMIT 9'
                ).fetchall()
                values = [row[0] for row in rows]
                if len(values) <= 8 and values and all(isinstance(value, (str, int, float, bool)) for value in values):
                    line += "; sample values: " + ", ".join(str(value) for value in values)
            except Exception:
                pass
        lines.append(line)
    return "\n".join(lines)
