"""Explain a simulated discount HOLD without changing the policy or the data.

Save beside discount_policy.py. Run from the project folder.
    python investigate_hold.py --max-loss 300
    python investigate_hold.py --check

Amounts are integer paise, except for exact averages. The two what-if
scenarios are independent. Neither is a forecast or changes any file.
"""

import argparse
import csv
import sqlite3
import sys
from decimal import Decimal

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from backtest_discount import FIXED_COST, VARIABLE_COST, backtest
from compare_discounts import Offer, choose, compare, money
from discount_policy import parse_rupees, recommend, worst_loss


def closest(offers):
    """Among offers meeting the original profit and pass rules, find the
    smallest worst loss. Use the existing ranking to settle a tie.
    """
    viable = [o for o in offers if choose([o]) is not None]
    if not viable:
        return None
    smallest = min(worst_loss(o) for o in viable)
    return choose([o for o in viable if worst_loss(o) == smallest])


def simulate(discount, target, price, rows, *, unit_floor=0, saving=0):
    """Recalculate all periods at the given sales floor or fixed-cost saving."""
    margin = price - VARIABLE_COST
    fixed = FIXED_COST - saving
    if margin <= 0 or not 0 <= fixed <= FIXED_COST or unit_floor < 0:
        raise ValueError("Check price, fixed costs and units before investigating.")
    volumes = [max(r.sold, unit_floor) for r in rows]
    profits = [units * margin - fixed for units in volumes]
    return Offer(
        discount=discount,
        periods=len(rows),
        passed=sum(q * price >= target and p > 0 for q, p in zip(volumes, profits)),
        losses=sum(p < 0 for p in profits),
        average=Decimal(sum(profits)) / len(profits),
        lowest=min(profits),
        minimum_units=max((target + price - 1) // price, fixed // margin + 1),
    )


def investigate(target, offer, limit):
    """Consider a loss only if it exceeds the cap. Equality is allowed."""
    goal, price, _, rows = backtest(offer.discount)
    args = (offer.discount, target, price, rows)
    if goal != target or simulate(*args) != offer:
        raise ValueError("The period results differ from the comparison. Check the data.")
    gap = worst_loss(offer) - limit
    if gap <= 0:
        raise ValueError("The selected offer already meets the loss limit.")
    margin = price - VARIABLE_COST
    # Round up to the first whole unit that covers fixed costs minus the cap.
    floor = (FIXED_COST - limit + margin - 1) // margin
    sales = simulate(*args, unit_floor=floor)
    costs = simulate(*args, saving=gap)
    # Reuse the original policy and verify both minimum changes.
    for scenario in (sales, costs):
        if recommend([scenario], limit) is None:
            raise ValueError("A proposed change failed the original policy.")
    if (recommend([simulate(*args, unit_floor=floor - 1)], limit) is not None or
            recommend([simulate(*args, saving=gap - 1)], limit) is not None):
        raise ValueError("A smaller change also qualifies. Check the thresholds.")
    return rows, price, gap, floor, sales, costs


def report(target, offers, limit):
    print("HEADPHONES | SIMULATED DEMAND")
    print(f"Maximum loss per 30 days = INR {money(limit)}")
    current = recommend(offers, limit)
    if current is not None:
        label = "KEEP LIST PRICE" if current.discount == 0 else "REVIEW FOR PILOT"
        print(f"{label} | {current.discount}% off already qualifies.")
        return

    print("HOLD | No offer meets all requirements.")
    candidate = closest(offers)
    if candidate is None:
        print("Even without a loss cap, no offer has both a positive")
        print("average profit and at least one passing period.")
        return

    rows, price, gap, floor, sales, costs = investigate(target, candidate, limit)
    print(f"\n{candidate.discount}% off came closest among otherwise eligible offers.")
    print(f"A period passes at INR {money(target)} revenue or more with a profit.")
    print(f"Worst loss exceeds the limit by INR {money(gap)}.")
    for row in rows:
        if row.profit < -limit:
            print(f"Period {row.period} | {row.sold} units | Revenue INR {money(row.revenue)}"
                  f" | Loss INR {money(-row.profit)}")

    print("\nA. Keep costs and price unchanged. Each extra sale adds")
    print(f"   INR {money(price - VARIABLE_COST)} toward fixed costs and profit.")
    print(f"   Minimum units to stay within the loss limit = {floor}")
    print(f"   Minimum units to pass both checks = {candidate.minimum_units}")
    for row in rows:
        if row.sold < floor:
            print(f"   Period {row.period} | {row.sold} -> {floor} units"
                  f" | Profit INR {money(sales.lowest)}")
    print(f"   ELIGIBLE in this scenario | {sales.passed}/{sales.periods} periods pass")

    print(f"\nB. Keep sales unchanged. Cut fixed costs by INR {money(gap)}")
    print(f"   per period, from INR {money(FIXED_COST)} to INR {money(FIXED_COST - gap)}.")
    print(f"   Worst profit = INR {money(costs.lowest)} (exactly at the limit).")
    print(f"   ELIGIBLE in this scenario | {costs.passed}/{costs.periods} periods pass")
    print(f"   Average profit per period = INR {money(costs.average)}")
    print("   The offer needs one or more passes, positive average profit")
    print("   and no loss above the limit. A loss at the limit is allowed.")
    print("\nThe two scenarios are separate. The original decision stays HOLD.")
    print("Verify any sales or cost change with fresh data before a pilot.")


def check(target, offers):
    """Regression checks for the supplied exercise and the two boundaries."""
    cap = parse_rupees("300")
    candidate = closest(offers)
    if candidate is None:
        raise ValueError("No candidate. Check the original sales and demand files.")
    rows, price, gap, floor, sales, costs = investigate(target, candidate, cap)
    args = (candidate.discount, target, price, rows)
    tests = [
        ("original HOLD at INR 300", recommend(offers, cap) is None),
        ("closest eligible before cap", candidate.discount == 10),
        ("only period 88 exceeds cap", [r.period for r in rows if r.profit < -cap] == [88]),
        ("minimum fixed saving", gap == 5690 and FIXED_COST - gap == 1994310),
        ("unit contribution", price - VARIABLE_COST == 47910),
        ("unit threshold", floor == 42),
        ("one fewer unit fails", recommend([simulate(*args, unit_floor=41)], cap) is None),
        ("sales scenario", sales.lowest == 12220 and sales.passed == 4),
        ("one paisa less saving fails", recommend([simulate(*args, saving=5689)], cap) is None),
        ("cost scenario", costs.lowest == -cap and costs.passed == 3),
        ("unchanged decision after scenarios", recommend(offers, cap) is None),
        ("original offer at INR 500", recommend(offers, 50000) == candidate),
    ]
    for name, ok in tests:
        print("PASS" if ok else "FAIL", name)
    if not all(ok for _, ok in tests):
        raise ValueError("Results differ from the original exercise.")
    print(f"{len(tests)}/{len(tests)} checks passed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--max-loss", type=parse_rupees, default="300", metavar="INR",
                      help="Inclusive loss limit per period for this run (default 300).")
    mode.add_argument("--check", action="store_true", help="Verify the original exercise.")
    args = parser.parse_args()
    target, offers = compare()
    if args.check:
        check(target, offers)
    else:
        report(target, offers, args.max_loss)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, ArithmeticError, KeyError, csv.Error, sqlite3.Error) as error:
        raise SystemExit(f"Stopped. {error}") from None
