"""Run offline checks on the practice project. No sales files or reports are changed."""
import csv
import io
import sqlite3
import sys
from contextlib import closing, redirect_stdout
from decimal import Decimal, ROUND_HALF_UP
from unittest.mock import patch

if __name__ == "__main__":
    sys.dont_write_bytecode = True

import pandas as pd

import analyst
import check_sales_totals
import recommendation_checked as rec
from compare_discounts import compare, choose
from discount_policy import recommend
from investigate_hold import closest, investigate


def product_query_matches():
    """Calculate product totals from source records independently of SQLite."""
    totals = {}
    with analyst.DATA.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            if row["status"] != "Completed" or row["category"] != "Electronics":
                continue
            amounts = totals.setdefault(row["product"], [0, 0])
            month = row["order_date"][:7]
            if month in ("2026-10", "2026-11"):
                amounts[int(month == "2026-11")] += int(row["quantity"]) * int(row["unit_price"])
    expected = []
    for product, (october, november) in totals.items():
        change = november - october
        percent = None
        if october:
            ratio = Decimal(change * 100) / october
            percent = float(ratio.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
        trend = "Growing" if change > 0 else "Declining" if change < 0 else "Stable"
        expected.append((product, october, november, change, percent, trend))
    with closing(sqlite3.connect(":memory:")) as db:
        analyst.load_sales(db)
        rows = db.execute(analyst.QUERY.read_text(encoding="utf-8-sig")).fetchall()
    return (bool(expected) and sorted(rows) == sorted(expected)
            and [r[3] for r in rows] == sorted(r[3] for r in rows))


def growth_case(before, after):
    """Exercise the real recommendation function on small, in-memory orders."""
    rows = []
    for month, prices, main_price in [(rec.PREVIOUS, before, 5000), (rec.CURRENT, after, 3000)]:
        for index, price in enumerate([main_price] + prices):
            rows.append(dict(order_id=str(len(rows)), month=month, city="Salem",
                             product="Example A" if index == 0 else "Example B",
                             quantity=1, unit_price=price, status="Completed"))
    output = io.StringIO()
    with patch.object(rec, "read_orders", return_value=pd.DataFrame(rows)), \
            patch.object(rec, "save_city_report", side_effect=AssertionError("Unexpected report")), \
            patch.object(rec.webbrowser, "open", side_effect=AssertionError("Unexpected browser")), \
            redirect_stdout(output):
        rec.main()
    return output.getvalue()


def main():
    passed = 0

    def check(label, ok):
        nonlocal passed
        if not ok:
            raise ValueError("Failed check - " + label)
        passed += 1
        print("PASS  " + label)

    print("SALES ANALYST | MILESTONE 2")
    # The original checker raises an error if either independent comparison fails.
    output = io.StringIO()
    with redirect_stdout(output):
        check_sales_totals.main()
    check("Completed-order totals on both datasets", output.getvalue().count("PASS  ") == 2)
    check("Product SQL agrees with Python", product_query_matches())
    wrong = "SELECT COUNT(*), SUM(quantity * unit_price) FROM sales"
    rejected = False
    try:
        check_sales_totals.verify(wrong, analyst.DATA)
    except ValueError:
        rejected = True
    check("Incorrect totals are rejected", rejected)
    for label, old, new, expected in [
        ("More orders, lower revenue", [100], [35, 45], "Orders increased but revenue decreased."),
        ("Fewer orders, higher revenue", [25, 45], [90], "Orders decreased but revenue increased."),
        ("Orders growing faster", [100], [60, 60], "Orders increased faster than revenue."),
        ("Revenue growing faster", [100], [120, 120], "Revenue increased faster than orders."),
        ("Both falling", [40, 60], [50], "Both orders and revenue decreased."),
        ("Equal growth", [100], [100, 100], "Orders and revenue increased at the same rate."),
        ("Flat revenue", [100], [30, 70], "At least one growth metric was unchanged."),
        ("Zero starting revenue", [0], [80], "total_revenue: unavailable"),
        ("Only one product", [], [], "Insufficient data for a growth comparison."),
    ]:
        text = growth_case(old, new)
        check(label, expected in text and "PRODUCT: Example A" in text
              and "inf%" not in text.lower() and "nan%" not in text.lower())

    target, offers = compare()
    baseline = choose(offers)
    moderate = recommend(offers, 50000)
    check("Original comparison selects 5%", baseline is not None and baseline.discount == 5)
    check("INR 500 selects 10%", moderate is not None and moderate.discount == 10)
    check("INR 300 stays HOLD", recommend(offers, 30000) is None)
    candidate = closest(offers)
    _, _, gap, floor, sales, costs = investigate(target, candidate, 30000)
    check("Both recovery scenarios preserved", gap == 5690 and floor == 42
          and sales.lowest == 12220 and costs.lowest == -30000)
    print(f"{passed}/16 reliability checks passed.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error, KeyError) as error:
        raise SystemExit(f"Stopped. {error}") from None
