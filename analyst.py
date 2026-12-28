"""Run the SQL in analysis.sql against our practice sales data."""

import csv
import sqlite3
from contextlib import closing
from pathlib import Path

PROJECT = Path(__file__).resolve().parent
DATA = PROJECT / "data" / "sales.csv"
QUERY = PROJECT / "analysis.sql"


def load_sales(db, path=DATA):
    """Create a temporary table in a fresh SQLite connection."""
    db.execute("""
        CREATE TABLE sales (
            order_id   TEXT PRIMARY KEY,
            order_date TEXT NOT NULL,
            city       TEXT NOT NULL,
            category   TEXT NOT NULL,
            product    TEXT NOT NULL,
            quantity   INTEGER NOT NULL CHECK (quantity > 0),
            unit_price INTEGER NOT NULL CHECK (unit_price >= 0),
            status     TEXT NOT NULL CHECK (status IN ('Completed', 'Refunded', 'Cancelled'))
        )
    """)
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.reader(file)
        fields = [col[1] for col in db.execute("PRAGMA table_info(sales)")]
        if next(reader, []) != fields:
            raise ValueError("The CSV header must match the sales table. Check data/sales.csv.")
        db.executemany("INSERT INTO sales VALUES (?, ?, ?, ?, ?, ?, ?, ?)", reader)
    db.commit()
    db.execute("PRAGMA query_only = ON")


def print_result(cursor):
    """Keep long output readable on a laptop screen."""
    if cursor.description is None:
        raise ValueError("Use a SELECT query to return a table.")
    header = [col[0] for col in cursor.description]
    rows = cursor.fetchmany(21)
    visible = [header] + [[str(value) for value in row] for row in rows[:20]]
    widths = [max(map(len, column)) for column in zip(*visible)]
    for row in visible:
        print("  ".join(value.ljust(width) for value, width in zip(row, widths)))
    if not rows:
        print("No rows matched. Check the spelling and case of your filter.")
    if len(rows) > 20:
        print("Showing the first 20 rows.")


def main():
    sql = QUERY.read_text(encoding="utf-8-sig")
    with closing(sqlite3.connect(":memory:")) as db:
        load_sales(db)
        count = db.execute("SELECT COUNT(*) FROM sales").fetchone()[0]
        print(f"Loaded {count} orders. Prices are in INR.\n")
        print_result(db.execute(sql))


if __name__ == "__main__":
    try:
        main()
    except (sqlite3.Error, OSError, ValueError) as error:
        raise SystemExit(f"Check your query or data. {error}") from None
