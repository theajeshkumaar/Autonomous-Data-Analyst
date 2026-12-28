"""Step 27. Check a revenue claim using your existing sales project.

Save beside dashboard.py. Try these from the project terminal.
    python agent_tools.py 2026-10 2026-11
    python agent_tools.py 2026-09 2026-10
    python agent_tools.py 2026-10 2026-11 --test-errors

This is a Python tool. It needs neither Streamlit nor Ollama.
"""
import argparse
import sqlite3

import pandas as pd

from data_cleaner import SOURCE, clean_sales, make_test_data
from revenue_diagnostics import monthly_evidence


def check_data_quality(*, test_errors=False):
    """Return the cleaned orders only if every row passes the project checks."""
    sales = pd.read_csv(SOURCE, dtype="string", encoding="utf-8-sig",
                        keep_default_na=False, skip_blank_lines=False)
    if test_errors:
        sales = make_test_data(sales)  # Changes a copy in memory only.

    clean, review, _ = clean_sales(sales)
    if not review.empty:
        raise ValueError(f"{len(review)} rows need review. Revenue calculation paused.")
    if clean.empty:
        raise ValueError("The sales file has no orders.")
    return clean


def get_revenue(earlier, later, *, test_errors=False):
    """Compare two YYYY-MM months and return numbers another tool can use."""
    clean = check_data_quality(test_errors=test_errors)

    # A missing month means we lack data. It cannot be treated as zero sales.
    available = sorted(clean["order_date"].str[:7].unique())
    if earlier not in available or later not in available:
        raise ValueError("Choose two months from " + ", ".join(available) + ".")
    if earlier >= later:
        raise ValueError("Choose two different months with the earlier month first.")

    # Step 19 checks completed-order totals in SQLite and Pandas.
    totals, _, _ = monthly_evidence(clean, (earlier, later), {})
    revenue = totals.groupby("month")["revenue"].sum()
    # A recorded month can have orders but no completed orders.
    before = int(revenue.get(earlier, 0))
    after = int(revenue.get(later, 0))
    change = after - before

    return {
        "earlier": earlier, "later": later,
        "before_inr": before, "after_inr": after,
        "change_inr": change,
        "change_pct": round(100 * change / before, 2) if before else None,
        "decline_confirmed": change < 0,
    }


def main():
    parser = argparse.ArgumentParser(description="Check whether completed-order revenue fell.")
    parser.add_argument("earlier", help="Baseline month, e.g. 2026-10")
    parser.add_argument("later", help="Comparison month, e.g. 2026-11")
    parser.add_argument("--test-errors", action="store_true", help="Test with five bad rows in memory.")
    args = parser.parse_args()

    try:
        result = get_revenue(args.earlier, args.later, test_errors=args.test_errors)
    except (OSError, ValueError, KeyError, OverflowError, sqlite3.Error) as error:
        raise SystemExit(f"Stopped. {error}") from None

    pct = result["change_pct"]
    rate = f"{pct:+.2f}%" if pct is not None else "percentage undefined at a zero baseline"
    print("Data checks passed. SQLite and Pandas agree on completed orders.")
    print(f"{args.earlier}   INR {result['before_inr']:,}")
    print(f"{args.later}   INR {result['after_inr']:,}")
    print(f"Change    INR {result['change_inr']:+,} ({rate})")
    if result["decline_confirmed"]:
        print("Decline confirmed. Next, compare categories and products.")
    elif result["change_inr"] > 0:
        print("Revenue rose. There is no decline to explain.")
    else:
        print("Revenue stayed the same. There is no decline to explain.")


if __name__ == "__main__":
    main()
