"""Step 59. Trace a revenue change without double counting a product and city.

Place beside agent_breakdown.py. Start with trace_revenue(), then read city_check().
    python agent_investigate.py --demo
    python agent_investigate.py
    python agent_investigate.py --live

Python chooses the next check. The sales file can locate a change, but cannot
establish motives or prove stockouts. No new data or models are downloaded.
"""
import argparse
import re

from agent_breakdown import BreakdownChat, ZERO, group_orders
from agent_chat import MONTH_REPLY, display
from agent_context import COMMANDS, change_month
from agent_decision import Decision, ERRORS, unknown_words
from agent_metrics import METRIC, label, switch_metric
from agent_tools import check_data_quality
from revenue_diagnostics import amount, explain_product, month_label, monthly_evidence, product_changes
from sales_insights import movement
from sales_intent import filter_defaults, outside_scope, period_choices, propose_period
from sales_rag import show

EXAMPLE = ("Show Electronics revenue in November", "By city", "Investigate",
           "Why did revenue decrease in October?")
HINT = "Try 'Why did revenue decrease in November?' or ask for revenue, then type 'Investigate'."


def signed(change):
    return amount(int(change), signed=True)


def leader(changes, net):
    """Rank rupees in the direction of the total. Break exact ties alphabetically."""
    target = min(changes.values()) if net < 0 else max(changes.values())
    tied = sorted(key for key, value in changes.items() if value == target)
    note = f" (tied with {', '.join(tied[1:])})" if len(tied) > 1 else ""
    return tied[0], note


def city_check(clean, months, scope, category_pair, product, multiple_products):
    """Compare two views of the same category, then measure the intersection."""
    cities, overall = group_orders(clean, months, scope, "city")
    if tuple(t.revenue for t in overall) != category_pair:
        raise ValueError("The city totals differ from the category totals.")
    net = category_pair[1] - category_pair[0]
    changes = {name: new.revenue - old.revenue for name, (old, new) in cities.items()}
    city, note = leader(changes, net)
    lines = [f"City | {city} {signed(changes[city])}{note}"]
    if not multiple_products or len(cities) == 1:
        return lines

    # The biggest city decline need not be the biggest city for this product.
    # Check the actual rows for the selected pair, even if there were no sales.
    name = product["product"]
    by_city, product_total = group_orders(clean, months, {**scope, "product": name}, "city")
    if tuple(t.revenue for t in product_total) != (product.before, product.after):
        raise ValueError("The product totals differ across the two checks.")
    both = by_city.get(city, (ZERO, ZERO))
    overlap = both[1].revenue - both[0].revenue
    for i in (0, 1):
        if both[i].revenue > min(cities[city][i].revenue, product_total[i].revenue):
            raise ValueError("Invalid city and product overlap.")
    lines.append(f"Overlap | {name} in {city} went from {both[0].units} to {both[1].units} units"
                 f" ({signed(overlap)}).")
    lines.append("Count each sale once. These four groups are separate.")
    # Independently check the fourth part against the original completed orders.
    rest = clean[(clean.status == "Completed") & (clean.category == scope["category"])
                 & (clean.city != city) & (clean["product"] != name)]
    outside = (rest.quantity * rest.unit_price).groupby(rest.order_date.str[:7]).sum()
    other_elsewhere = int(outside.get(months[1], 0)) - int(outside.get(months[0], 0))
    parts = [(f"{name} in {city}", overlap),
             (f"{name} in other cities", int(product.delta) - overlap),
             (f"Other products in {city}", changes[city] - overlap),
             ("Other products in other cities", other_elsewhere)]
    if sum(value for _, value in parts) != net:
        raise ValueError("The four parts do not match the category change.")
    lines.extend(f"  {caption:<34} {signed(value)}" for caption, value in parts)
    lines.append(f"  {scope['category'] + ' total':<34} {signed(net)}")
    return lines


def trace_revenue(clean, months, filters, expected=0):
    """Check the premise, choose one category, then investigate within it."""
    rows, _, _ = monthly_evidence(clean, months, filters)
    monthly = rows.groupby("month").revenue.sum().reindex(months, fill_value=0)
    before, after = map(int, monthly)
    net = after - before
    scope = " | ".join(filters.values()) or "All sales"
    lines = [f"{scope} | {month_label(months[0])} to {month_label(months[1])} | Completed orders",
             f"Revenue {movement(before, after)} from {amount(before)} to {amount(after)} ({signed(net)})."]
    if not net:
        return lines + ["No net change. Individual changes may have offset each other."]
    if expected and expected * net < 0:
        claim = "decline" if expected < 0 else "increase"
        return lines + [f"No {claim} to investigate. Stopped after checking revenue."]

    # Follow the largest fall on a down month and the largest gain on an up month.
    products = product_changes(rows, months)
    if (int(products.before.sum()), int(products.after.sum())) != (before, after):
        raise ValueError("The product totals differ from the monthly revenue.")
    changes = products.groupby("category").delta.sum().to_dict()
    category, note = leader(changes, net)
    if len(changes) > 1:
        lines.append(f"Category | {category} {signed(changes[category])}{note}"
                     f" | Other categories {signed(net - changes[category])}")
    else:
        lines.append(f"Category | {category} {signed(changes[category])}")

    selected = products[products.category == category]
    pair = (int(selected.before.sum()), int(selected.after.sum()))
    amounts = dict(zip(selected["product"], selected.delta))
    name, note = leader(amounts, net)
    item = selected[selected["product"] == name].iloc[0]
    lines.append(f"Product | {name} {signed(item.delta)}{note}")
    lines.append(explain_product(item))

    # Never remove a user's city filter to search for a stronger result elsewhere.
    if "city" not in filters:
        lines.extend(city_check(clean, months, {**filters, "category": category},
                                pair, item, len(selected) > 1))
    lines.append("These sales show what changed. Check stock and promotion records for possible causes.")
    return lines


FOLLOW = re.compile(r"(?:investigate(?: it| this| that)?|why|explain (?:it|this|that)|"
                    r"why did it (?:fall|rise|drop|increase|decrease|change))", re.I)
DIRECT = re.compile(r"(?:why|investigate|explain)\b.*\b(?:revenue|sales)\b", re.I)
DOWN = re.compile(r"\b(?:decline[ds]?|decrease[ds]?|drop(?:ped)?|fell|fall(?:ing)?|down)\b", re.I)
UP = re.compile(r"\b(?:growth|increase[ds]?|rise|rose|up)\b", re.I)


class InvestigationChat(BreakdownChat):
    def reply(self, text):
        self.resolved = ""
        text = " ".join(text.split())
        if (text.startswith("/") or len(text) > 240 or outside_scope(text)
                or re.search(r"\b(?:profit\w*|earnings|losses|loss|cogs)\b", text, re.I)):
            return super().reply(text)
        month = MONTH_REPLY.fullmatch(text)
        if month and DIRECT.match(self.pending):
            text = change_month(self.pending, month)
        follow = FOLLOW.fullmatch(text.rstrip(" .?!"))
        if follow:
            if self.pending:
                return Decision("CLARIFY", "Complete the pending month first or use /cancel.")
            if not self.can_follow or not self.last:
                return Decision("CLARIFY", HINT)
            question = self.last
            if not re.search(r"\b(revenue|sales|business|performance)\b", question, re.I):
                return Decision("CLARIFY", "This investigation covers revenue. " + HINT)
        elif DIRECT.match(text):
            question = text
            if any(label(word) != "revenue" for word in METRIC.findall(text)):
                if text.lower().startswith("why "):
                    return super().reply(text)
                return Decision("CLARIFY", "Investigate revenue separately from other measures.")
        else:
            return super().reply(text)

        down, up = bool(DOWN.search(text)), bool(UP.search(text))
        if down and up:
            return Decision("CLARIFY", "Ask for a single direction or a revenue change.")
        expected = -1 if down else 1 if up else 0
        try:
            clean = check_data_quality()
        except ERRORS as error:
            return Decision("STOP", f"Sales data check failed. {error}")

        try:
            words = re.sub(r"^(?:investigate|explain)\s+", "", question, flags=re.I)
            _, filters = filter_defaults(words, clean)
            extra = unknown_words(words, filters)
            if extra:
                raise ValueError(f"I could not match '{extra[0]}'. Check the filters and wording.")
            months, note = propose_period(words, period_choices(clean)[0])
            if not months:
                self.pending = question
                return Decision("CLARIFY", note + " Try November or two available months.")
            canonical = switch_metric(words, "revenue", clean)
        except ValueError as error:
            return Decision("CLARIFY", str(error))

        try:
            lines = trace_revenue(clean, months, filters, expected)
        except ERRORS as error:
            self.can_follow = False
            return Decision("STOP", f"Could not verify the investigation. {error}")
        # A drill-down must not silently turn a discovered group into a user filter.
        if not follow:
            self.last, self.pending, self.can_follow = canonical, "", True
        return Decision("REPORT", "SQL and Pandas verified the revenue change.", tuple(lines))


def main():
    parser = argparse.ArgumentParser(description="Trace the largest contributors to a revenue change.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--demo", action="store_true", help="Run the practice examples offline.")
    mode.add_argument("--live", action="store_true", help="Allow optional local AI for general reviews.")
    args = parser.parse_args()
    chat = InvestigationChat(live=args.live)
    print("Sales chat | Step 59 | /filters  " + COMMANDS)
    print(HINT)

    def respond(text):
        result = chat.reply(text)
        if chat.resolved:
            show("Understood | " + chat.resolved)
        display(result)

    if args.demo:
        for text in EXAMPLE:
            print("\nYou> " + text)
            respond(text)
        return
    while True:
        text = input("\nYou> ").strip()
        if text.casefold() in ("/exit", "/quit", "exit"):
            break
        if text:
            respond(text)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nSession ended.")
