"""Step 55. Switch metrics without losing the current sales filters or months.

Place beside agent_scope.py. Start with MetricChat.reply().
    python agent_metrics.py --demo
    python agent_metrics.py
    python agent_metrics.py --live

A single metric uses verified measurements. General business and 'why' questions
keep the Step 54 conversation and optional local AI path. Session-only memory.
"""
import argparse
import re
from fractions import Fraction

from agent_chat import MONTH_REPLY, display
from agent_context import COMMANDS, change_month
from agent_decision import DATE, ERRORS, Decision, unknown_words
from agent_filters import FOLLOW_UP, TOPIC, update_question
from agent_scope import ScopeChat, removal_request, remove_filter
from agent_tools import check_data_quality
from revenue_diagnostics import amount, month_label
from sales_insights import movement
from sales_intent import filter_defaults, outside_scope, period_choices, propose_period, run_review
from sales_rag import show

# Match the longer phrases first so "average order value" is a single measure.
METRICS = {
    "average order value": r"average order value|avg\.? order value|aov",
    "completed orders": r"completed orders?|orders? count|number of orders|orders",
    "units sold": r"units sold|quantity sold|units",
    "revenue": r"sales revenue|revenue|sales",
}
METRIC = re.compile(r"\b(?:" + "|".join(METRICS.values()) + r")\b", re.I)
GENERAL = re.compile(r"\b(why|explain|despite|profit\w*|loss\w*|earnings|cogs|net income)\b", re.I)


def label(match):
    return next(name for name, pattern in METRICS.items() if re.fullmatch(pattern, match, re.I))


def single_metric(text):
    if outside_scope(text) or GENERAL.search(text):
        return None
    found = METRIC.findall(text)
    return label(found[0]) if len(found) == 1 else None


def switch_metric(base, metric, clean):
    """Keep only the previous filters and dates. Drop wording about the old metric."""
    _, filters = filter_defaults(base, clean)
    if unknown_words(base, filters):
        raise ValueError("Please restate the full question with the exact filter names.")
    dates = re.findall(DATE, base, re.I)
    if len(dates) > 2:
        raise ValueError("Please give one or two months.")
    scope = ""
    if "product" in filters:
        scope += " for " + filters["product"]
    if "category" in filters:
        scope += " in " + filters["category"]
    if "city" in filters:
        scope += " in " + filters["city"]
    period = " in " + " and ".join(dates) if dates else ""
    return f"Show {metric}{scope}{period}?"


def measure(row, metric):
    """One cleaned row represents one order. Divide only after summing revenue."""
    revenue, orders = int(row.revenue), int(row.orders)
    if metric == "average order value":
        return Fraction(revenue, orders) if orders else None
    return {"revenue": revenue, "completed orders": orders, "units sold": int(row.units)}[metric]


def summary(clean, metric, months, filters):
    report = run_review(clean, "performance", months, filters)
    monthly = report["monthly"]
    old, new = (measure(monthly.loc[m], metric) for m in months)
    earlier, later = map(month_label, months)

    def fmt(value):
        if value is None:
            return "N/A (no completed orders)"
        if metric in ("revenue", "average order value"):
            return amount(value)
        return f"{value:,}"

    scope = " | ".join(filters.values()) or "All sales"
    lines = [f"{scope} | Completed orders only",
             f"{metric.capitalize()} in {later} | {fmt(new)}"]
    if old is None or new is None:
        change = "No comparable average"
    else:
        change = movement(float(old), float(new))
        if old == 0:
            change += " (no percentage at a zero baseline)"
    lines.append(f"Compared with {earlier} ({fmt(old)}) | {change}")
    if metric == "average order value" and new is not None:
        row = monthly.loc[months[1]]
        lines.append(f"Calculation | {amount(int(row.revenue))} / {int(row.orders)} completed orders")
    return Decision("REPORT", "SQL and Pandas verified the figures.", tuple(lines))


class MetricChat(ScopeChat):
    def reply(self, text):
        self.resolved = ""
        text = " ".join(text.split())
        if (not 1 <= len(text) <= 240 or text.startswith("/") or outside_scope(text)
                or GENERAL.search(text)):
            return super().reply(text)

        base = self.pending or (self.last if self.can_follow else "")
        follow = FOLLOW_UP.fullmatch(text)
        month = MONTH_REPLY.fullmatch(text)
        removal = removal_request(text)
        words = (follow[1] if follow else text).rstrip(" .!?")
        words = re.sub(r",? please$", "", words, flags=re.I)
        if follow and len(METRIC.findall(words)) > 1:
            return Decision("CLARIFY", "Ask for one metric at a time. Your previous filters are unchanged.")
        switch = METRIC.fullmatch(words) or (follow and single_metric(words))
        # A month, city, product or category change keeps the current metric.
        inherit = bool(month or removal or (follow and not TOPIC.search(text) and not switch))
        metric = single_metric(base if inherit else text)
        if not metric:
            return super().reply(text)

        try:
            clean = check_data_quality()
        except ERRORS as error:
            return Decision("STOP", f"Sales data check failed. {error}")

        try:
            if switch and base:
                question = switch_metric(base, metric, clean)
                # An explicitly requested date or location overrides just that detail.
                extra = " ".join(METRIC.sub(" ", words).split())
                if extra:
                    period = MONTH_REPLY.fullmatch(extra)
                    if period:
                        question = change_month(question, period)
                    else:
                        question = update_question(question, extra, clean)
            elif month:
                question = change_month(base, month)
            elif removal:
                _, previous = filter_defaults(base, clean)
                if not previous or (removal != "all" and removal not in previous):
                    return super().reply(text)
                question = remove_filter(base, previous, removal, clean)
            elif inherit:
                question = update_question(base, follow[1], clean)
            else:
                # A full question starts a fresh scope. Normalise aliases such as AOV.
                question = METRIC.sub(metric, text)
            if len(question) > 240:
                return Decision("CLARIFY", "Try a shorter question with the month and filters.")
            if text != question:
                self.resolved = question
            _, filters = filter_defaults(question, clean)
            unknown = unknown_words(question, filters)
            if unknown:
                raise ValueError(f"I could not match '{unknown[0]}'. Check the measure and filter names.")
        except ValueError as error:
            return Decision("CLARIFY", str(error))

        available, _ = period_choices(clean)
        months, note = propose_period(question, available)
        if months is None:
            self.pending = question
            return Decision("CLARIFY", note + " Enter a month or a pair. Available: " + ", ".join(available))

        try:
            result = summary(clean, metric, months, filters)
        except ERRORS as error:
            self.can_follow = False
            return Decision("STOP", f"Could not verify this comparison. {error}")
        self.last, self.pending, self.can_follow = question, "", True
        return result


def main():
    parser = argparse.ArgumentParser(description="Ask about revenue, completed orders, units sold or average order value.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--demo", action="store_true", help="Run the offline November example.")
    mode.add_argument("--live", action="store_true", help="Allow local AI for general business reviews.")
    args = parser.parse_args()
    chat = MetricChat(live=args.live)
    print("Sales chat | Verified metrics | " + ("Local AI for reviews" if args.live else "Python only"))
    print("/filters  " + COMMANDS)
    print("Try 'How was revenue in November?' then 'What about completed orders?'")

    def respond(text):
        result = chat.reply(text)
        if chat.resolved:
            show("Understood | " + chat.resolved)
        display(result)

    if args.demo:
        for text in ("How was revenue in November?", "What about completed orders?",
                     "What about average order value?", "What about units sold?", "/last"):
            print(f"\nYou> {text}")
            respond(text)
        return
    while True:
        text = input("\nYou> ").strip()
        if text.casefold() in ("/exit", "exit", "/quit"):
            break
        if text:
            respond(text)


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("\nSession ended.")
