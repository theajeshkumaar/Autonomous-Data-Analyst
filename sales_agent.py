"""Step 29. Decide whether a reported revenue decline needs investigation.

Save beside agent_tools.py. Start reading at run_agent().
    python sales_agent.py 2026-09 2026-10
    python sales_agent.py 2026-10 2026-11
    python sales_agent.py 2026-10 2026-11 --test-errors

Python chooses the tools using verified numbers. This step works offline.
"""
import argparse
import sqlite3
from datetime import datetime
from pathlib import Path

from agent_tools import check_data_quality, get_revenue
from revenue_diagnostics import monthly_evidence, product_changes
from sales_insights import money, movement


def run_agent(earlier, later, *, test_errors=False):
    """Run the decision rule and return a record of what happened."""
    # Step 27 checks data quality inside get_revenue. Bad data stops us here.
    result = get_revenue(earlier, later, test_errors=test_errors)
    tools = ["get_revenue"]
    categories, products = [], []

    # This is the decision. A rise or a flat result skips BOTH comparisons.
    if result["decline_confirmed"]:
        categories, evidence = compare_categories(result)
        tools.append("compare_categories")
        products = compare_products(categories, evidence, (earlier, later))
        tools.append("compare_products")

    report = generate_report(result, categories, products)
    tools.append("generate_report")
    return {"tools": tools, "revenue": result, "categories": categories,
            "products": products, "report": report}


def compare_categories(result):
    """Compare all categories, including ones that offset a decline."""
    months = (result["earlier"], result["later"])
    # Step 27 returns totals only. Get the detailed evidence only on this path.
    clean = check_data_quality()
    evidence, _, _ = monthly_evidence(clean, months, {})
    grouped = evidence.groupby(["category", "month"])["revenue"].sum()
    table = grouped.unstack(fill_value=0).reindex(columns=list(months), fill_value=0)

    # Both months must match the original calculation before we explain it.
    if tuple(table.sum()) != (result["before_inr"], result["after_inr"]):
        raise ValueError("Monthly totals changed during the investigation. Run it again.")

    categories = []
    for category, before, after in table.itertuples(name=None):
        categories.append({"category": category, "before_inr": int(before),
                           "after_inr": int(after), "change_inr": int(after) - int(before)})
    return sorted(categories, key=lambda row: row["change_inr"]), evidence


def compare_products(categories, evidence, months):
    """Within each declining category, show both product gains and losses."""
    products = []
    for category in categories:
        if category["change_inr"] >= 0:
            continue
        name = category["category"]
        rows = evidence[evidence["category"] == name]
        changes = product_changes(rows, months).sort_values("delta", kind="stable")
        if int(changes["delta"].sum()) != category["change_inr"]:
            raise ValueError(f"Product changes do not add up for {name}.")
        for row in changes.itertuples():
            products.append({"category": name, "product": row.product,
                             "change_inr": int(row.delta), "units_before": int(row.units0),
                             "units_after": int(row.units1)})
    return products


def inr(value, signed=False):
    """Use Indian digit grouping and plain text for Windows terminals."""
    sign = "+" if signed and value > 0 else "-" if value < 0 else ""
    return sign + money(abs(value)).replace("₹", "INR ")


def generate_report(result, categories, products):
    """Report only the changes supported by the sales records."""
    before, after = result["before_inr"], result["after_inr"]
    lines = [
        f"Completed orders | {result['earlier']} to {result['later']}",
        f"Revenue {movement(before, after)} from {inr(before)} to {inr(after)}.",
        f"Net change   {inr(result['change_inr'], signed=True)}",
    ]
    if not result["decline_confirmed"]:
        lines.append("No overall decline. Category and product checks were skipped.")
        return "\n".join(lines)

    lines.extend(["", "Revenue change by category"])
    for row in categories:
        lines.append(f"  {row['category']:<22} {inr(row['change_inr'], True)}")

    for category in categories:
        if category["change_inr"] >= 0:
            continue
        name = category["category"]
        lines.extend(["", f"Product changes within {name}"])
        for item in products:
            if item["category"] == name:
                lines.append(f"  {item['product']:<22} {inr(item['change_inr'], True):<16} "
                             f"{item['units_before']} to {item['units_after']} units")
    lines.extend(["", "Product changes are included in their category totals.",
                  "To investigate customer behaviour, check stock records and promotions."])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Check a claim that revenue fell.")
    parser.add_argument("earlier", help="Baseline month in YYYY-MM format")
    parser.add_argument("later", help="Later month in YYYY-MM format")
    parser.add_argument("--test-errors", action="store_true",
                        help="Try five faulty records in memory. No report will be saved.")
    args = parser.parse_args()
    try:
        run = run_agent(args.earlier, args.later, test_errors=args.test_errors)
        if args.test_errors:
            raise ValueError("Test data passed unexpectedly. Check the validation rules.")
        print("Tools used")
        for number, tool in enumerate(run["tools"], 1):
            print(f"  {number}. {tool}()")
        print()
        print(run["report"])
        folder = Path(__file__).resolve().parent / "outputs" / "agent"
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        path = folder / f"revenue_{args.earlier}_{args.later}_{stamp}.txt"
        with path.open("x", encoding="utf-8") as file:
            file.write(run["report"] + "\n\nTools used\n" + "\n".join(run["tools"]) + "\n")
        print(f"\nSaved report in {path}")
    except (ValueError, OSError, KeyError, OverflowError, sqlite3.Error) as error:
        raise SystemExit(f"Stopped. {error}") from None


if __name__ == "__main__":
    main()
