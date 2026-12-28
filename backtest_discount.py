"""Test a fixed headphone discount on simulated demand outside the training set.

Save beside agent_tools.py in the Autonomous_Data_Analyst project.
    python backtest_discount.py
    python backtest_discount.py --discount 10
    python backtest_discount.py --check

This is a separate, read-only exercise. It never runs the training or reporting
scripts, changes a recommendation, or updates your CSVs, database or history.
The original project uses pandas and SQLite. No other packages are needed.
"""

import argparse
import csv
import sqlite3
import sys
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

if __name__ == "__main__":
    sys.dont_write_bytecode = True  # Leave no Python cache files in the project.

from agent_tools import check_data_quality
from revenue_diagnostics import monthly_evidence


# Freeze the same assumptions as recommendation_checked.py before seeing results.
MONTHS = ("2026-10", "2026-11")
PRODUCT = "Headphones"
DISCOUNTS = (0, 5, 10, 15, 20)
DEFAULT_OFFER = 5
VARIABLE_COST = 1500 * 100    # All money below is in integer paise.
FIXED_COST = 20000 * 100      # Per simulated 30-day period.
TRAIN_END = 80                # train_demand.py trains on the first 80 periods.
TEST_END = 100
DEMAND = Path(__file__).resolve().parent / "data" / "simulated_demand.csv"


def inr(paise):
    """Render money without depending on Windows terminal currency fonts."""
    whole, fraction = divmod(abs(paise), 100)
    return f"{'-' if paise < 0 else ''}{whole:,}.{fraction:02d}"


def sales_target():
    """Restore October's total while holding other November revenue constant."""
    clean = check_data_quality()
    rows, _, _ = monthly_evidence(clean, MONTHS, {})
    oct_rows = rows[rows["month"] == MONTHS[0]]
    nov_rows = rows[rows["month"] == MONTHS[1]]
    phones = nov_rows[nov_rows["product"] == PRODUCT]
    if oct_rows.empty or len(phones) != 1:
        raise ValueError("Check completed sales for both months and November headphones.")
    phone = phones.iloc[0]
    if int(phone.lowest) != int(phone.highest) or int(phone.lowest) <= 0:
        raise ValueError("This exercise needs a single positive November headphone price.")
    october = int(oct_rows.revenue.sum())
    other = int(nov_rows.revenue.sum()) - int(phone.revenue)
    if october <= other:
        raise ValueError("Other products alone meet October revenue. Revisit the target.")
    return (october - other) * 100, int(phone.lowest) * 100


def test_periods(path, discount, original_price):
    """Keep the original period split. Never choose a discount from the test data."""
    required = {"period", "product", "discount_pct", "selling_price", "units_sold", "source"}
    seen = set()
    selected = []
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source, strict=True)
        if set(reader.fieldnames or []) != required or len(reader.fieldnames) != len(required):
            raise ValueError("Check the six column names in simulated_demand.csv.")
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"Incomplete or extra fields on demand line {reader.line_num}.")
            if row["product"] != PRODUCT or row["source"] != "simulated":
                raise ValueError("Use only simulated headphone demand in this exercise.")
            period = int(row["period"])
            if period in seen or not 1 <= period <= TEST_END:
                raise ValueError(f"Unexpected or duplicate demand period {period}.")
            seen.add(period)
            rate = int(row["discount_pct"])
            sold = int(row["units_sold"])
            price = Decimal(row["selling_price"])
            if rate not in DISCOUNTS or sold < 0 or not price.is_finite():
                raise ValueError(f"Invalid offer or units in period {period}.")
            # A whole-rupee list price and an integer percent give exact paise.
            expected = original_price * (100 - rate) // 100
            if price != Decimal(expected) / 100:
                raise ValueError(f"Price differs from the sales file and discount in period {period}.")
            if period > TRAIN_END and rate == discount:
                selected.append((period, sold))
    if len(seen) != TEST_END:
        raise ValueError("Expected every demand period from 1 through 100 exactly once.")
    if not selected:
        raise ValueError("No test periods used this offer. A pass count would be misleading.")
    return sorted(selected)


@dataclass(frozen=True)
class Result:
    period: int
    sold: int
    revenue: int
    profit: int
    failures: tuple

    @property
    def passed(self):
        return not self.failures


def evaluate(period, sold, price, target):
    """A period passes only with positive profit AND revenue at or above target."""
    revenue = sold * price
    profit = revenue - sold * VARIABLE_COST - FIXED_COST
    failures = []
    if revenue < target:
        failures.append("revenue below target")
    if profit <= 0:
        failures.append("profit not positive")
    return Result(period, sold, revenue, profit, tuple(failures))


def backtest(discount=DEFAULT_OFFER):
    if discount not in DISCOUNTS:
        raise ValueError("Use a discount of 0, 5, 10, 15 or 20 percent.")
    target, original_price = sales_target()
    periods = test_periods(DEMAND, discount, original_price)
    price = original_price * (100 - discount) // 100
    margin = price - VARIABLE_COST
    minimum = None
    if margin > 0:
        # The target allows equality. Break-even profit is not enough.
        minimum = max((target + price - 1) // price, FIXED_COST // margin + 1)
    results = [evaluate(period, sold, price, target) for period, sold in periods]
    return target, price, minimum, results


def show(discount, target, price, minimum, results):
    print(f"HEADPHONES  |  {discount}% OFF  |  SIMULATED DEMAND")
    print(f"Test periods {TRAIN_END + 1}-{TEST_END}. Only rows at {discount}% off are scored.")
    print(f"Price INR {inr(price)}  |  Revenue target INR {inr(target)}")
    print(f"Assumed costs: INR {inr(VARIABLE_COST)} per unit + INR {inr(FIXED_COST)} per period.")
    if minimum is None:
        print("The selling price cannot cover the variable cost and earn a profit.")
    else:
        print(f"Minimum to reach the target and earn a positive profit: {minimum} units")
    print("\nPeriod   Units   Revenue (INR)   Profit (INR)   Result")
    for row in results:
        why = "PASS" if row.passed else "MISS - " + ", ".join(row.failures)
        print(f"{row.period:>6} {row.sold:>7} {inr(row.revenue):>15} {inr(row.profit):>14}   {why}")
    passed = sum(row.passed for row in results)
    mean = (Decimal(sum(row.profit for row in results)) / len(results)).quantize(
        Decimal(1), rounding=ROUND_HALF_UP)
    print(f"\nPassed both checks: {passed}/{len(results)} simulated periods")
    print(f"Average profit per tested period: INR {inr(int(mean))}")
    worst = min(results, key=lambda r: r.profit)
    if not worst.passed:
        print(f"Lowest profit was in period {worst.period} at {worst.sold} units.")
        if minimum is not None:
            gap = minimum - worst.sold
            unit = "unit" if gap == 1 else "units"
            print(f"At the same price it needed {gap} more {unit} to pass.")
    print("These are simulated outcomes. The pass count is not a real-world probability.")


def check_original():
    """A quick regression check for the original CSVs and the two decision boundaries."""
    target, price, minimum, rows = backtest()
    observed = [(r.period, r.sold, r.profit, r.passed) for r in rows]
    expected = [(83, 38, 238390, True), (87, 40, 356200, True),
                (94, 38, 238390, True), (100, 32, -115040, False)]
    checks = [
        ("sales target", target == 7512200),
        ("5% price", price == 208905),
        ("minimum units", minimum == 36),
        ("untouched test split and outcomes", observed == expected),
        ("35 units miss revenue only", evaluate(0, 35, price, target).failures == ("revenue below target",)),
        ("36 units pass", evaluate(0, 36, price, target).passed),
        ("exact revenue target passes", evaluate(0, 36, price, 36 * price).passed),
        ("zero profit fails", not evaluate(0, 40, 200000, 40 * 200000).passed),
    ]
    for label, passed in checks:
        print("PASS" if passed else "FAIL", label)
    if not all(ok for _, ok in checks):
        raise ValueError("Results differ from the original exercise. Check inputs and assumptions.")
    print(f"{len(checks)}/{len(checks)} checks passed.")


def main():
    parser = argparse.ArgumentParser(description="Test a fixed discount using simulated periods 81-100.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--discount", type=int, choices=DISCOUNTS, default=DEFAULT_OFFER)
    mode.add_argument("--check", action="store_true", help="Verify the original example offline.")
    args = parser.parse_args()
    if args.check:
        check_original()
    else:
        show(args.discount, *backtest(args.discount))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, ArithmeticError, csv.Error, KeyError, sqlite3.Error) as error:
        raise SystemExit(f"Stopped. {error}") from None
