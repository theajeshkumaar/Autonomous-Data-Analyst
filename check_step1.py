"""Verify step1_totals.sql on two datasets. The product query stays in analysis.sql."""

import csv
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from analyst import DATA, load_sales

QUERY = Path(__file__).resolve().with_name("step1_totals.sql")


def verify(sql, path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        completed = [r for r in csv.DictReader(source) if r["status"] == "Completed"]
    expected = (len(completed), sum(int(r["quantity"]) * int(r["unit_price"]) for r in completed))
    with closing(sqlite3.connect(":memory:")) as db:
        load_sales(db, path)
        result = db.execute(sql).fetchmany(2)
    if len(result) != 1 or len(result[0]) != 2:
        raise ValueError("Return one row with two columns. Put the order count first and revenue second.")
    count, revenue = result[0]
    if count != expected[0]:
        raise ValueError("Count completed orders only. One row represents one order, even for multiple units.")
    if revenue != expected[1]:
        raise ValueError("Sum quantity multiplied by unit_price for the completed orders only.")


def main():
    sql = QUERY.read_text(encoding="utf-8-sig")
    verify(sql, DATA)
    print("PASS  Your SQL matches the independent Python calculation on the sales file.")
    with TemporaryDirectory() as temp:
        sample = Path(temp) / "sample.csv"
        sample.write_text(
            "order_id,order_date,city,category,product,quantity,unit_price,status\n"
            "A,2026-10-01,Salem,Office,Pen,4,20,Completed\n"
            "B,2026-10-02,Chennai,Office,Pen,2,20,Refunded\n"
            "C,2026-10-03,Chennai,Office,Paper,1,50,Cancelled\n"
            "D,2026-10-04,Madurai,Office,Paper,1,50,Completed\n",
            encoding="utf-8",
        )
        verify(sql, sample)
    print("PASS  Your query also works on a second dataset.")
    print("Step 1 complete. Can you explain why we multiply quantity by unit_price?")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error) as error:
        raise SystemExit(f"Try again. {error}") from None
