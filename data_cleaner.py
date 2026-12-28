"""Step 13. Validate the practice orders and export two CSV files.

Run from the project folder with Python and pandas:
    python data_cleaner.py
    python data_cleaner.py --test-errors

One row represents one order. Prices are in whole INR.
Each run refreshes its own reports under outputs/normal or outputs/test.
The program never writes to data/sales.csv.
"""

import argparse
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "data" / "sales.csv"
FIELDS = ["order_id", "order_date", "city", "category", "product",
          "quantity", "unit_price", "status"]
STATUSES = ["Completed", "Cancelled", "Refunded"]


def make_test_data(sales):
    """Repeat the Step 10 and Step 12 examples on a separate copy."""
    if len(sales) < 5:
        raise ValueError("Test mode needs at least five orders.")
    demo = sales.copy()
    demo.loc[0, "city"] = ""
    demo.loc[1, "order_id"] = demo.loc[0, "order_id"]
    demo.loc[2, "quantity"] = "Five"
    demo.loc[3, "unit_price"] = "Unknown"
    demo.loc[4, "order_date"] = "2026-02-30"
    demo.loc[0, "status"] = "  completed  "
    return demo


def clean_sales(sales):
    """Return accepted rows, original rows needing review, and a correction count."""
    missing = [field for field in FIELDS if field not in sales.columns]
    if missing:
        raise ValueError("Missing columns: " + ", ".join(missing))

    # 1. Preserve the raw values for the review report. Work on a copy.
    original = sales.reset_index(drop=True)
    data = original.copy()
    for field in FIELDS:
        data[field] = data[field].astype("string").str.strip().fillna("")

    # 2. Fix a familiar status even when it has extra spaces or different casing.
    status = data["status"].str.capitalize()
    known = status.isin(STATUSES)
    changed = known & status.ne(original["status"].astype("string"))
    data.loc[known, "status"] = status[known]

    # 3. A single order can have several issues. Keep all of them together.
    reasons = pd.Series("", index=data.index, dtype="string")

    def flag(mask, message):
        reasons.loc[mask] = reasons.loc[mask] + message + " | "

    for field in FIELDS:
        flag(data[field].eq(""), f"Missing {field}")

    # We cannot tell which of two conflicting rows is right. Review both.
    ids = data["order_id"]
    flag(ids.ne("") & ids.duplicated(keep=False), "Repeated order ID")
    flag(data["status"].ne("") & ~known, "Unrecognized status")

    dates = data["order_date"]
    parsed = pd.to_datetime(dates, format="%Y-%m-%d", errors="coerce")
    correct_format = dates.str.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
    flag(dates.ne("") & (~correct_format | parsed.isna()), "Invalid order date")

    # The practice shop sells whole units and records prices in whole rupees.
    qty = data["quantity"]
    valid_qty = qty.str.fullmatch(r"[0-9]+") & ~qty.str.fullmatch(r"0+")
    flag(qty.ne("") & ~valid_qty, "Quantity must be a positive whole number")
    price = data["unit_price"]
    flag(price.ne("") & ~price.str.fullmatch(r"[0-9]+"),
         "Unit price must be a non-negative whole number in INR")

    # 4. Split the input into two groups. No row disappears or appears twice.
    needs_review = reasons.ne("")
    clean = data.loc[~needs_review].copy()
    for field in ["quantity", "unit_price"]:
        clean[field] = pd.to_numeric(clean[field], errors="raise")

    review = original.loc[needs_review].copy()
    review.insert(0, "source_row", review.index + 2)  # Row 1 has the CSV headers.
    review.insert(1, "issues", reasons[needs_review].str.removesuffix(" | "))
    return clean, review, int(changed.sum())


def main():
    parser = argparse.ArgumentParser(description="Check and separate practice orders.")
    parser.add_argument("--test-errors", action="store_true",
                        help="Introduce known errors in memory and use outputs/test.")
    args = parser.parse_args()

    # Read IDs as text so that leading zeros survive the import.
    sales = pd.read_csv(SOURCE, dtype="string", keep_default_na=False,
                        skip_blank_lines=False, encoding="utf-8-sig")
    if args.test_errors:
        sales = make_test_data(sales)

    clean, review, corrected = clean_sales(sales)
    folder = ROOT / "outputs" / ("test" if args.test_errors else "normal")
    folder.mkdir(parents=True, exist_ok=True)
    clean.to_csv(folder / "sales_clean.csv", index=False, encoding="utf-8-sig")
    review.to_csv(folder / "error_report.csv", index=False, encoding="utf-8-sig")

    print("Mode:", folder.name)
    print("Input orders:", len(sales))
    print("Status formats corrected in memory:", corrected)
    print("Clean rows:", len(clean))
    print("Rows to review:", len(review))
    print("Reports saved in", folder)
    if not review.empty:
        print("Review flagged orders before reporting totals for the whole dataset.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as error:
        raise SystemExit(f"Could not prepare the reports. {error}") from None
