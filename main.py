"""Step 14. Run the sales workflow from your project folder.

    python main.py
    python main.py Office --months 2026-09 2026-10
    python main.py --test-errors

Uses your existing data_cleaner.py, product_trends.py and data/sales.csv.
Each run writes a new report folder. It never updates the source CSV.
"""

import argparse
from datetime import datetime

import pandas as pd

from data_cleaner import ROOT, SOURCE, clean_sales, make_test_data
from product_trends import compare_products


def analyse(clean, category=None, months=None):
    """Build the product report, then check both months against the orders."""
    available = sorted(clean["order_date"].str[:7].unique())
    if len(available) < 2:
        raise ValueError("The comparison needs at least two months of orders.")
    earlier, later = months or available[-2:]
    if earlier >= later or earlier not in available or later not in available:
        raise ValueError("Choose two months in date order from " + ", ".join(available))

    # Use the same business rule as Step 1. Only completed orders earn revenue.
    selected = clean["order_date"].str[:7].isin([earlier, later])
    orders = clean.loc[selected & clean["status"].eq("Completed")].copy()
    if category is not None:
        orders = orders.loc[orders["category"].str.lower() == category.strip().lower()].copy()
    if orders.empty:
        raise ValueError("No completed orders match this category and period.")

    # Reuse Step 7 for each category that has sales in either month.
    categories = orders["category"].str.lower().drop_duplicates()
    tables = []
    for name in sorted(categories):
        table = compare_products(clean, name, [earlier, later]).reset_index()
        label = orders.loc[orders["category"].str.lower() == name, "category"].iloc[0]
        table.insert(0, "category", label)
        tables.append(table)

    products = pd.concat(tables, ignore_index=True)
    summary = products.groupby("category")[[earlier, later, "change_inr"]].sum()

    # Reconciliation: calculate both monthly totals independently from order rows.
    orders["month"] = orders["order_date"].str[:7]
    orders["revenue"] = orders["quantity"] * orders["unit_price"]
    totals = orders.groupby("month")["revenue"].sum()
    for month in [earlier, later]:
        if summary[month].sum() != totals.get(month, 0):
            raise ValueError(f"Revenue for {month} does not match the source orders.")
    return summary, products


def run(category=None, months=None, test_errors=False):
    """Connect the two modules. No temporary CSV is needed between them."""
    # Step A. Keep order IDs as text and retain blanks for inspection.
    sales = pd.read_csv(SOURCE, dtype="string", keep_default_na=False,
                        skip_blank_lines=False, encoding="utf-8-sig")
    mode = "test" if test_errors else "normal"
    if test_errors:
        sales = make_test_data(sales)

    # Step B. Separate accepted orders from rows that need a human decision.
    clean, review, corrected = clean_sales(sales)
    if len(clean) + len(review) != len(sales):
        raise ValueError("Row counts do not match. Review the cleaning step.")

    # A new folder keeps older reports separate from this run.
    stamp = datetime.now().strftime("run_%Y%m%d_%H%M%S_%f")
    folder = ROOT / "outputs" / mode / stamp
    folder.mkdir(parents=True)
    clean.to_csv(folder / "sales_clean.csv", index=False, encoding="utf-8-sig")
    review.to_csv(folder / "error_report.csv", index=False, encoding="utf-8-sig")

    print(f"Mode: {mode} | Input: {len(sales)} | Clean: {len(clean)} | Review: {len(review)}")
    print(f"Status formats corrected: {corrected}")
    print("Reports:", folder)

    # Step C. Avoid presenting a partial figure as the complete revenue.
    if not review.empty:
        print("Revenue paused. Open error_report.csv to see the rows and reasons.")
        if test_errors:
            print("The test data exists only in this run. Run python main.py for real results.")
        return folder

    # The important connection: analyse uses the DataFrame returned by clean_sales.
    summary, products = analyse(clean, category, months)
    summary.to_csv(folder / "category_summary.csv", encoding="utf-8-sig")
    products.to_csv(folder / "product_trends.csv", index=False, encoding="utf-8-sig")

    earlier, later = summary.columns[:2]
    before, after = int(summary[earlier].sum()), int(summary[later].sum())
    change = after - before
    percent = f"{100 * change / before:+.2f}%" if before else "no percentage baseline"
    print("\nCompleted orders | Revenue in INR")
    print(summary.to_string())
    print(f"Revenue: {before:,} in {earlier} -> {after:,} in {later}")
    print(f"Net change: INR {change:+,} ({percent})")
    print("Verified: product totals match completed orders for both months.")
    from sales_charts import create_charts
    create_charts(clean, summary, products, folder, category)
    from sales_insights import create_insights
    create_insights(clean, summary, products, folder, category)
    return folder 


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Clean the sales file and compare revenue.")
    parser.add_argument("category", nargs="?", help="Default: all categories")
    parser.add_argument("--months", nargs=2, metavar=("EARLIER", "LATER"),
                        help="Two YYYY-MM values. Default: last two months in the data")
    parser.add_argument("--test-errors", action="store_true",
                        help="Use a copy with five deliberately flagged rows")
    args = parser.parse_args()
    try:
        run(args.category, args.months, args.test_errors)
    except (OSError, KeyError, ValueError) as error:
        raise SystemExit(f"Could not finish the analysis. {error}") from None
