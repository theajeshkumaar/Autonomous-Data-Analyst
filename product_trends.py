"""Step 7. Compare completed sales by product in the practice dataset.

Run from the project folder:
    python product_trends.py
    python product_trends.py Office
    python product_trends.py Home --months 2026-09 2026-10

Each row represents one order. Amounts are in INR.
"""

import argparse
from pathlib import Path

import pandas as pd

CSV = Path(__file__).resolve().parent / "data" / "sales.csv"


def compare_products(sales, category="Electronics", months=None):
    """Return product revenue, change, percentage change and direction."""
    # 1. Pick months from the whole file, before filtering for one category.
    month = pd.to_datetime(sales["order_date"], format="%Y-%m-%d").dt.strftime("%Y-%m")
    available = sorted(month.dropna().unique())
    if len(available) < 2:
        raise ValueError("This comparison needs at least two months of data.")
    earlier, later = months if months is not None else available[-2:]
    if earlier >= later or earlier not in available or later not in available:
        raise ValueError("Choose two months in date order from " + ", ".join(available))

    # 2. Like SQL WHERE, keep only the orders relevant to this question.
    keep = (
        (sales["status"] == "Completed")
        & (sales["category"].str.strip().str.lower() == category.strip().lower())
        & month.isin([earlier, later])
    )
    orders = sales.loc[keep].copy()
    if orders.empty:
        raise ValueError("No matching completed orders. Try Electronics, Home or Office.")
    orders["month"] = month.loc[keep]
    orders["revenue"] = orders["quantity"] * orders["unit_price"]

    # 3. Like a Power BI matrix, put products on rows and months in columns.
    # Missing completed sales for one product in a selected month count as zero.
    table = orders.pivot_table(
        index="product", columns="month", values="revenue", aggfunc="sum", fill_value=0
    )
    table = table.reindex(columns=[earlier, later], fill_value=0)
    table.columns.name = None

    # 4. Calculate the change for every product at once.
    table["change_inr"] = table[later] - table[earlier]
    # A percentage is undefined when the earlier revenue was zero.
    baseline = table[earlier].where(table[earlier] != 0)
    table["change_pct"] = (100 * table["change_inr"] / baseline).round(2)
    table["trend"] = "Stable"
    table.loc[table["change_inr"] > 0, "trend"] = "Growing"
    table.loc[table["change_inr"] < 0, "trend"] = "Declining"
    return table.sort_values("change_inr")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Compare product revenue across two months.")
    parser.add_argument("category", nargs="?", default="Electronics")
    parser.add_argument("--months", nargs=2, metavar=("EARLIER", "LATER"),
                        help="Two YYYY-MM values. Defaults to the last two months present.")
    parser.add_argument(
        "--test-errors",
        action="store_true"
    )
    args = parser.parse_args()
    try:
        sales = pd.read_csv(CSV)
        if args.test_errors:
            sales = sales.astype({
                "quantity": "object",
                "unit_price": "object"
            })

            sales.loc[0, "city"] = pd.NA
            sales.loc[1, "order_id"] = sales.loc[0, "order_id"]
            sales.loc[2, "quantity"] = "Five"
            sales.loc[3, "unit_price"] = "Unknown"
            sales.loc[4, "order_date"] = "2026-02-30"
            sales.loc[0, "status"] = "completed"
        sales = sales.replace(r"^\s*$", pd.NA, regex=True)
        status = sales["status"].astype("string")

        cleaned = status.str.strip().str.capitalize()

        valid = cleaned.isin([
            "Completed",
            "Cancelled",
            "Refunded"
        ])

        changed = valid & (status != cleaned)

        sales.loc[changed, "status"] = cleaned[changed]

        print("Statuses corrected:", changed.sum())
        checks = {
            "Missing cells": sales.isna().sum().sum(),
            "Repeated order IDs": sales["order_id"].dropna().duplicated().sum()
        }

        for col in ["quantity", "unit_price"]:
            values = sales[col].dropna()
            numbers = pd.to_numeric(values, errors="coerce")
            checks[f"Invalid {col}"] = numbers.isna().sum()

        dates = pd.to_datetime(
            sales["order_date"].dropna(),
            format="%Y-%m-%d",
            errors="coerce"
        )

        checks["Invalid dates"] = dates.isna().sum()

        print(pd.Series(checks).to_string())

        if any(checks.values()):

            recommendations = {
                "Missing cells":
                    "Check the original records for missing values.",

                "Repeated order IDs":
                    "Review duplicate orders before removing them.",

                "Invalid quantity":
                    "Verify quantities and convert valid values to numbers.",

                "Invalid unit_price":
                    "Verify product prices using the original sales records.",

                "Invalid dates":
                    "Check calendar dates and use YYYY-MM-DD format."
            }

            print("\nDATA CLEANING RECOMMENDATIONS")

            for issue, count in checks.items():
                if count > 0:
                    print(f"- {issue} ({count})")
                    print(recommendations[issue])

            raise ValueError("Data cleaning required before analysis.")
        result = compare_products(sales, args.category, args.months)
    except (OSError, ValueError, KeyError) as error:
        raise SystemExit(f"Check the sales file or arguments. {error}") from None

    print(f"Completed orders | {args.category} | Revenue in INR")
    print(result.to_string(na_rep="N/A"))
    print(f"Net revenue change: INR {result['change_inr'].sum():+,}")
