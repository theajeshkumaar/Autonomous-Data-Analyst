"""Apply a maximum loss per simulated 30-day period, in INR.

Place beside compare_discounts.py. No files are written.
    python discount_policy.py --max-loss 500
    python discount_policy.py --max-loss 300
    python discount_policy.py --check
"""

import argparse
import csv
import re
import sqlite3
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from compare_discounts import Offer, choose, compare, money


def parse_rupees(text: str) -> int:
    """Convert plain rupees to whole paise without rounding a policy limit."""
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", text):
        raise argparse.ArgumentTypeError(
            "Enter a nonnegative INR amount such as 500 or 356.90."
        )
    rupees, _, fraction = text.partition(".")
    return int(rupees) * 100 + int(fraction.ljust(2, "0"))


def worst_loss(offer: Offer) -> int:
    """A profitable period has zero loss. All money is in paise."""
    return max(0, -offer.lowest)


def recommend(offers: list[Offer], max_loss: int) -> Offer | None:
    """Filter first, then let the existing comparison rank the survivors."""
    if type(max_loss) is not int or max_loss < 0:
        raise ValueError("The loss limit must be a nonnegative number of paise.")
    within_limit = [o for o in offers if worst_loss(o) <= max_loss]
    return choose(within_limit)


def report(target, offers, limit):
    original = choose(offers)
    selected = recommend(offers, limit)
    print("HEADPHONES | SIMULATED DEMAND")
    print(f"Maximum loss per 30-day period = INR {money(limit)}")
    print(f"Pass = revenue of at least INR {money(target)} and positive profit.")
    print("\n  Off   Pass   Avg profit   Worst loss   Eligible (INR amounts)")
    for offer in offers:
        loss = worst_loss(offer)
        if loss > limit:
            reason = f"NO - over by {money(loss - limit)}"
        elif offer.passed == 0:
            reason = "NO - no passes"
        elif offer.average <= 0:
            reason = "NO - average profit <= 0"
        else:
            reason = "YES"
        passes = f"{offer.passed}/{offer.periods}"
        print(f"{offer.discount:>4}% {passes:>6} {money(offer.average):>12}"
              f" {money(loss):>12}   {reason}")

    print()
    if original is not None:
        print(f"Without the loss limit, {original.discount}% ranked first.")
    if selected is None:
        print("HOLD | No offer meets all requirements.")
    else:
        if selected.discount == 0:
            print("KEEP LIST PRICE | 0% off")
        else:
            print(f"REVIEW FOR PILOT | {selected.discount}% off")
        print(f"Average profit per period = INR {money(selected.average)}")
        print(f"Worst observed loss = INR {money(worst_loss(selected))}")
        print(f"Amount left under the limit = INR {money(limit - worst_loss(selected))}")
    print("Future losses can exceed the simulated losses. Validate with fresh data.")


def check(offers):
    """Verify the exercise and edge cases without changing any data."""
    from dataclasses import replace

    by_rate = {o.discount: o for o in offers}
    zero, five, ten = (by_rate[rate] for rate in (0, 5, 10))
    profitable = replace(zero, lowest=100, losses=0, passed=zero.periods)
    checks = [
        ("unchanged ranking without a limit", choose(offers) == five),
        ("500 INR limit", recommend(offers, parse_rupees("500")) == ten),
        ("300 INR limit", recommend(offers, 30000) is None),
        ("exact loss is permitted", recommend(offers, parse_rupees("356.90")) == ten),
        ("one paisa less blocks all offers", recommend(offers, 35689) is None),
        ("5% stays excluded one paisa below its loss", recommend(offers, 115039) == ten),
        ("5% qualifies at its exact loss", recommend(offers, 115040) == five),
        ("zero limit blocks all observed losses", recommend(offers, 0) is None),
        ("a profitable baseline can win", recommend([profitable], 0) == profitable),
        ("positive mean still required", recommend([replace(ten, average=0)], 50000) is None),
        ("at least one pass still required", recommend([replace(ten, passed=0)], 50000) is None),
        ("single decimal place", parse_rupees("356.9") == 35690),
    ]
    for label, ok in checks:
        print("PASS" if ok else "FAIL", label)
    if not all(ok for _, ok in checks):
        raise ValueError("Check the exercise data and assumptions.")
    print(f"{len(checks)}/{len(checks)} checks passed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--max-loss", type=parse_rupees, default="500", metavar="INR",
                      help="Maximum allowed loss in one period, inclusive (default 500).")
    mode.add_argument("--check", action="store_true", help="Test the original exercise.")
    args = parser.parse_args()
    target, offers = compare()
    if args.check:
        check(offers)
    else:
        report(target, offers, args.max_loss)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, ArithmeticError, KeyError, csv.Error, sqlite3.Error) as error:
        raise SystemExit(f"Stopped. {error}") from None
