"""Compare all headphone offers using the existing read-only backtest.

Save next to backtest_discount.py and run:
    python compare_discounts.py
    python compare_discounts.py --check

This exploratory comparison reuses the simulated test periods. A pilot with
fresh observations would be needed to evaluate the selected offer.
"""

import argparse
import csv
import sqlite3
import sys
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from backtest_discount import DISCOUNTS, TEST_END, TRAIN_END, backtest, inr


@dataclass(frozen=True)
class Offer:
    discount: int
    periods: int
    passed: int
    losses: int
    average: Decimal  # Exact mean in paise. Round only when displaying it.
    lowest: int
    minimum_units: int | None


def money(paise):
    return inr(int(Decimal(paise).quantize(Decimal("1"), rounding=ROUND_HALF_UP)))


def compare():
    """Require equal sample sizes and a common revenue goal for every offer."""
    offers = []
    seen = set()
    target = None
    for discount in DISCOUNTS:
        goal, _, minimum, rows = backtest(discount)
        if target is not None and target != goal:
            raise ValueError("Revenue goal changed while reading sales. Run again.")
        target = goal
        if len(rows) * len(DISCOUNTS) != TEST_END - TRAIN_END:
            raise ValueError("Expected the same number of test periods for each offer.")
        seen.update(r.period for r in rows)
        profits = [r.profit for r in rows]
        offers.append(Offer(
            discount=discount,
            periods=len(rows),
            passed=sum(r.passed for r in rows),
            losses=sum(p < 0 for p in profits),
            average=Decimal(sum(profits)) / len(rows),
            lowest=min(profits),
            minimum_units=minimum,
        ))
    if seen != set(range(TRAIN_END + 1, TEST_END + 1)):
        raise ValueError("Each test period must appear exactly once.")
    return target, offers


def choose(offers, *, limit_losses=False):
    """Rank equal-sized groups. In an exact tie, prefer the smaller discount."""
    def rank(offer):
        profit, floor = offer.average, offer.lowest
        if limit_losses:
            return offer.passed, floor, profit, -offer.discount
        return offer.passed, profit, floor, -offer.discount

    eligible = [o for o in offers if o.passed > 0 and o.average > 0]
    return max(eligible, key=rank, default=None)


def report(target, offers):
    print(f"HEADPHONES | SIMULATED PERIODS {TRAIN_END + 1}-{TEST_END}")
    print(f"Pass = revenue of at least INR {inr(target)} and positive profit.")
    print("Profits are in INR per 30 days. Each offer uses different periods.")
    print()
    print("  Off   Pass   Losses   Avg profit      Lowest   Min units")
    for o in offers:
        passed = f"{o.passed}/{o.periods}"
        units = o.minimum_units if o.minimum_units is not None else "N/A"
        print(f"{o.discount:>4}% {passed:>6} {o.losses:>8} {money(o.average):>12}"
              f" {money(o.lowest):>11} {units:>11}")

    print("\nMin units = sales needed to pass both checks.")
    print("Require a positive average profit and at least one pass.")
    print("Rank by passes, then average profit, then lowest profit.")
    pick = choose(offers)
    if pick is None:
        print("\nHOLD | No offer qualified.")
    elif pick.discount == 0:
        print("\nKEEP LIST PRICE | The 0% baseline ranked first.")
    else:
        baseline = next(o for o in offers if o.discount == 0)
        delta = pick.average - baseline.average
        print(f"\nREVIEW FOR PILOT | {pick.discount}% off")
        print(f"Average profit vs 0% per period = INR {money(delta)}")
        if delta <= 0:
            print("Average profit did not improve over the list price.")

    cautious = choose(offers, limit_losses=True)
    if cautious != pick:
        print(f"\nUsing lowest profit to break the tie favors {cautious.discount}% off.")
        print(f"Its lowest observed profit was INR {money(cautious.lowest)}.")
    print("\nPass counts describe these simulations only.")
    print("Use fresh data to validate the choice before a wider rollout.")


def check(target, offers):
    """Regression checks for the original exercise, separate from ranking."""
    from dataclasses import replace

    # Passes, loss periods, mean profit, lowest profit, units required.
    expected = {
        0:  (1, 3, "620.50",    "-1,127.00", 35),
        5:  (3, 1, "1,794.85",  "-1,150.40", 36),
        10: (3, 1, "1,080.40",    "-356.90", 42),
        15: (0, 4, "-527.34",   "-1,173.35", 55),
        20: (0, 4, "-5,938.40", "-7,040.00", 78),
    }
    by_rate = {o.discount: o for o in offers}
    checks = [("revenue goal", target == 7512200)]
    for o in offers:
        actual = (o.passed, o.losses, money(o.average), money(o.lowest), o.minimum_units)
        checks.append((f"{o.discount}% results", o.periods == 4 and actual == expected[o.discount]))
    baseline, five, ten = by_rate[0], by_rate[5], by_rate[10]
    checks.extend([
        ("average profit tie-break", choose(offers) == five),
        ("lowest profit tie-break", choose(offers, limit_losses=True) == ten),
        ("profit difference vs list price", five.average - baseline.average == 117435),
        ("list price can win", choose([baseline, by_rate[15]]) == baseline),
        ("hold if no passes", choose([replace(five, passed=0)]) is None),
        ("hold if mean is zero", choose([replace(ten, average=Decimal(0))]) is None),
    ])
    for name, ok in checks:
        print("PASS" if ok else "FAIL", name)
    if not all(ok for _, ok in checks):
        raise ValueError("Results differ from the original exercise. Check the CSVs and costs.")
    print(f"{len(checks)}/{len(checks)} checks passed.")


def main():
    parser = argparse.ArgumentParser(description="Compare simulated headphone discounts.")
    parser.add_argument("--check", action="store_true", help="Check the original example.")
    args = parser.parse_args()
    target, offers = compare()
    if args.check:
        check(target, offers)
    else:
        report(target, offers)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, ArithmeticError, KeyError, csv.Error, sqlite3.Error) as error:
        raise SystemExit(f"Stopped. {error}") from None
