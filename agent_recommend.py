"""Step 61. Run python agent_recommend.py --demo for a November example.
Run without arguments for chat. Ask for a report, then type 'Recommend'.
Only --demo or /save creates a new HTML report. All checks run locally.
"""
import argparse
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction
from pathlib import Path
import re

from agent_breakdown import group_orders
from agent_chat import MONTH_REPLY, display
from agent_context import change_month
from agent_decision import Decision, ERRORS, unknown_words
from agent_investigate import InvestigationChat, leader, signed
from agent_metrics import switch_metric
from agent_tools import check_data_quality
from revenue_diagnostics import amount, month_label
from sales_insights import movement
from sales_intent import filter_defaults, outside_scope, period_choices, propose_period, run_review
from sales_rag import show


@dataclass(frozen=True)
class Brief:
    months: tuple
    scope: str
    totals: tuple
    title: str
    evidence: tuple
    checks: tuple
    limit: str

    def lines(self):
        return (f"{self.scope} | {' to '.join(map(month_label, self.months))} | Completed orders",
                self.title, *self.evidence, "Next checks",
                *(f"{i}. {step}" for i, step in enumerate(self.checks, 1)), self.limit)


def places(names):
    names = sorted(names)
    return ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0]


def recommend(clean, months, filters):
    """Use verified rows, never predictions or text copied from an AI response."""
    report = run_review(clean, "performance", months, filters)
    before, after, net = report["before"], report["after"], report["delta"]
    scope = " | ".join(filters.values()) or "All sales"
    title = f"Revenue {movement(before, after)}"
    facts = [f"Revenue went from {amount(before)} to {amount(after)} ({signed(net)})."]
    checks = []
    limit = "The sales file alone cannot establish why the change occurred."
    if not net:
        checks.append("Compare gains and declines by product before changing prices or stock levels.")
        return Brief(months, scope, (before, after), title, tuple(facts), tuple(checks),
                     "An unchanged total can hide differences between products.")

    # Match Step 59's category and product choices. Then rank cities for THIS product.
    categories = report["categories"]
    category, tie = leader(dict(zip(categories.category, categories.delta)), net)
    products = report["products"]
    selected = products[products.category == category]
    name, product_tie = leader(dict(zip(selected["product"], selected.delta)), net)
    item = selected[selected["product"] == name].iloc[0]
    cities, totals = group_orders(clean, months, {**filters, "category": category, "product": name}, "city")
    if [(t.revenue, t.units) for t in totals] != [(item.before, item.units0), (item.after, item.units1)]:
        raise ValueError("The city and product figures disagree.")
    changes = {city: b.revenue - a.revenue for city, (a, b) in cities.items()}
    city, city_tie = leader(changes, net)
    a, b = cities[city]
    facts.append(f"{category}{tie} | {name}{product_tie} went from {item.units0} to {item.units1} units"
                 f" ({signed(item.delta)}).")
    if len(cities) > 1:
        facts.append(f"{name} in {city}{city_tie} went from {a.units} to {b.units} units"
                     f" ({signed(changes[city])}).")
    if item.fixed:
        facts.append(f"The recorded unit price stayed at {amount(item.price0)}.")
    elif item.price0 is not None and item.price1 is not None:
        facts.append(f"Average selling price moved from {amount(item.price0)} to {amount(item.price1)}.")

    earlier, later = map(month_label, months)
    if net < 0:
        lost = [key for key, (old, new) in cities.items() if old.units and not new.units]
        if lost:
            facts.append(f"Completed sales of {name} fell to zero in {places(lost)}.")
            first = city if city in lost else min(lost, key=lambda key: (changes[key], key))
            checks.append(f"Start in {first}. Compare the {later} order export for {name} with the sales register. "
                          "Look for missing orders or a change in product code.")
            checks.append(f"Check daily inventory and listing availability in {places(lost)}. "
                          "If availability was normal, compare traffic and promotions across the two months.")
            limit = "Zero completed sales do not prove a stockout. Inventory and listing records are needed."
        elif item.units1 < item.units0:
            checks.append(f"Compare {name} availability and page visits in {city} for {earlier} and {later}. "
                          "Check whether fewer visits or a lower purchase rate coincided with the decline.")
        if item.price1 is not None and item.price0 is not None and item.price1 < item.price0:
            checks.append(f"Review {name} discount and price logs. Match the effective dates to the selling "
                          "price change before adjusting prices.")
    else:
        if item.units1 > item.units0:
            checks.append(f"Check the {name} campaign calendar and daily units in {city} for {later}. "
                          "Compare promoted days with similar days outside the campaign.")
            checks.append("Check repeat weekly demand and replenishment lead times before increasing stock.")
        else:
            checks.append(f"Review {name} selling prices and discounts in {earlier} and {later}. "
                          "Check unit demand before treating the revenue gain as higher demand.")

    previous, current = report["monthly"].itertuples(index=False)
    if net < 0 and current.orders > previous.orders > 0:
        facts.append(f"Completed orders rose from {previous.orders} to {current.orders}. "
                     f"Average order value fell from {amount(Fraction(before, int(previous.orders)))} "
                     f"to {amount(Fraction(after, int(current.orders)))}.")
        if len(products) > 1:
            checks.append("Compare the share of high-value items in completed orders across the two months. "
                          "Check the product mix before offering a wider discount.")
        else:
            checks.append("Compare units per order and selling prices across the two months.")
    return Brief(months, scope, (before, after), title, tuple(facts), tuple(checks), limit)


def save_report(brief, folder=None):
    from recommendation_report import render
    directory = Path(folder) if folder else Path(__file__).resolve().parent / "outputs" / "agent"
    html = render(brief)
    directory.mkdir(exist_ok=True, parents=True)
    path = directory / f"recommendations_{brief.months[1]}_{datetime.now():%Y%m%d_%H%M%S_%f}.html"
    with path.open("x", encoding="utf-8") as file:
        file.write(html)
    return path


REQUEST = re.compile(r"(?:recommend(?:ations?)?|suggest next steps|next steps|"
                     r"what should we (?:do|check)(?: next)?|what do you recommend)(?: (.+))?", re.I)
HINT = "Try 'Recommendations for November' or ask about revenue and then type 'Recommend'."


class RecommendationChat(InvestigationChat):
    brief = None
    waiting = False

    def reply(self, text):
        self.resolved = ""
        text = " ".join(text.split())
        command = text.lower()
        if command == "/save":
            if not self.brief:
                return Decision("CLARIFY", "Ask for recommendations first.")
            try:
                return Decision("SAVED", str(save_report(self.brief)))
            except OSError as error:
                return Decision("STOP", f"Unable to save the report. {error}")
        if command in ("/last", "/filters", "/pending"):
            return super().reply(text)

        request = REQUEST.fullmatch(text.rstrip(" .?!"))
        month = MONTH_REPLY.fullmatch(text)
        previous = self.brief
        self.brief = None
        if month and ((self.waiting and self.pending) or (previous and self.can_follow)):
            question = change_month(self.pending or self.last, month)
        elif request and len(text) <= 240 and not outside_scope(text):
            if request[1]:
                question = "Show revenue " + request[1]
            elif self.pending:
                return Decision("CLARIFY", "Give the missing month first or type /cancel.")
            elif self.can_follow and re.search(r"\b(revenue|sales|business|performance)\b", self.last, re.I):
                question = self.last
            else:
                return Decision("CLARIFY", HINT)
        else:
            self.waiting = False
            return super().reply(text)

        try:
            clean = check_data_quality()
        except ERRORS as error:
            return Decision("STOP", f"Data check failed. {error}")
        try:
            _, filters = filter_defaults(question, clean)
            extra = unknown_words(question, filters)
            if extra:
                raise ValueError(f"Unknown word '{extra[0]}'. Check the filter names.")
            if request and request[1] and re.search(r"\b(?:orders?|units?|average|loss|losses)\b", question, re.I):
                raise ValueError("Recommendations cover changes in sales revenue only.")
            months, note = propose_period(question, period_choices(clean)[0])
            if not months:
                self.pending, self.waiting = question, True
                return Decision("CLARIFY", note + " Enter a month or two months.")
            canonical = switch_metric(question, "revenue", clean)
        except ValueError as error:
            return Decision("CLARIFY", str(error))
        try:
            brief = recommend(clean, months, filters)
        except ERRORS as error:
            self.can_follow = False
            return Decision("STOP", f"Could not verify the report. {error}")
        self.last, self.pending, self.can_follow = canonical, "", True
        self.brief, self.waiting = brief, False
        return Decision("REPORT", "Recommendations based on verified revenue.", brief.lines())


def main():
    parser = argparse.ArgumentParser(description="Sales recommendations and optional local HTML export.")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--demo", action="store_true", help="Run the November practice example and save HTML.")
    modes.add_argument("--live", action="store_true", help="Enable local AI for general reviews.")
    args = parser.parse_args()
    chat = RecommendationChat(live=args.live)
    if args.demo:
        result = chat.reply("Recommendations for November 2026")
        display(result)
        if result.action != "REPORT":
            return 1
        saved = chat.reply("/save")
        display(saved)
        return int(saved.action != "SAVED")

    print("Sales chat | Step 61 | /save  /filters  /pending  /cancel  /last  /clear  /exit")
    print(HINT)
    while True:
        text = input("\nYou> ").strip()
        if text.casefold() in ("/exit", "exit", "/quit"):
            return 0
        if text:
            result = chat.reply(text)
            if chat.resolved:
                show("Understood | " + chat.resolved)
            display(result)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyboardInterrupt, EOFError):
        print("\nSession ended.")
