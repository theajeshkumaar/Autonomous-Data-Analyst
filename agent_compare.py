"""Step 56. Ask for several metrics in one conversation.

Save beside agent_metrics.py. Run python agent_compare.py --demo.
Read compare_metrics() first. One checked comparison supplies every row.
"""
import argparse
import re

from agent_chat import MONTH_REPLY, display
from agent_context import COMMANDS, change_month
from agent_decision import DATE, ERRORS, Decision, unknown_words
from agent_filters import FOLLOW_UP, TOPIC, update_question
from agent_metrics import GENERAL, METRIC, MetricChat, label, measure, switch_metric
from agent_scope import removal_request, remove_filter
from agent_tools import check_data_quality
from revenue_diagnostics import amount, month_label
from sales_insights import movement
from sales_intent import filter_defaults, outside_scope, period_choices, propose_period, run_review
from sales_rag import show

ALL = ("revenue", "completed orders", "units sold", "average order value")
EVERY = re.compile(r"\ball (?:four )?metrics\b", re.I)
SEPARATOR = re.compile(r"\s*(?:,\s*(?:and\b|&)?|and\b|&)\s*", re.I)
EXAMPLE = ("How was Office revenue in November?",
           "What about completed orders, units sold and average order value?",
           "What about all categories?")


def compare_metrics(clean, metrics, months, filters):
    """Use the same completed orders, filters and date range for every metric."""
    monthly = run_review(clean, "performance", months, filters)["monthly"]
    first, last = (monthly.loc[m] for m in months)
    earlier, later = map(month_label, months)
    scope = " | ".join(filters.values()) or "All sales"
    lines = [scope + " | Completed orders only",
             f"{'Metric':<19} | {earlier:>14} | {later:>14} | Change"]

    for metric in metrics:
        old, new = measure(first, metric), measure(last, metric)
        if old is None or new is None:
            change = "N/A"
        elif old == 0:
            change = "flat" if new == 0 else "up from zero"
        else:
            change = movement(float(old), float(new))
        left = format_value(old, metric)
        right = format_value(new, metric)
        lines.append(f"{metric.capitalize():<19} | {left:>14} | {right:>14} | {change}")

    if "average order value" in metrics:
        if int(last.orders):
            lines.append(f"{later} average order value = {format_value(int(last.revenue), 'revenue')}"
                         f" / {int(last.orders)} completed orders")
        if not int(first.orders) or not int(last.orders):
            lines.append("An average is unavailable for a month with no completed orders.")
    return Decision("REPORT", "SQL and Pandas verified the figures.", tuple(lines))


def format_value(value, metric):
    if value is None:
        return "N/A"
    if metric in ("revenue", "average order value"):
        return amount(value).replace("\u20b9", "INR ")
    return f"{value:,}"


def read_list(words):
    """Return ordered names and the text on either side of a shared list."""
    matches = list(METRIC.finditer(words))
    every = EVERY.search(words)
    if every:
        if matches or len(EVERY.findall(words)) > 1:
            raise ValueError("Ask for all metrics or name the ones you need.")
        return ALL, words[:every.start()].strip(), words[every.end():].strip()
    if len(matches) < 2:
        return (), "", ""
    # Avoid combining 'Office orders and Electronics sales' into one scope.
    for left, right in zip(matches, matches[1:]):
        if not SEPARATOR.fullmatch(words[left.end():right.start()]):
            raise ValueError("List the metrics together. Use one shared set of filters and months.")
    names = tuple(dict.fromkeys(label(m[0]) for m in matches))
    if len(names) < 2:
        raise ValueError("Those names describe the same metric. Ask for it once.")
    return names, words[:matches[0].start()].strip(), words[matches[-1].end():].strip()


def build_question(base, names, before, after, follow, clean):
    """A full question starts fresh. A short follow-up keeps the previous scope."""
    metric_list = ", ".join(names[:-1]) + " and " + names[-1]
    if base and (follow or not (before or after)):
        question = switch_metric(base, metric_list, clean)
        extra = (before + " " + after).strip()
        if not extra:
            return question
        period = MONTH_REPLY.fullmatch(extra)
        if period:
            return change_month(question, period)
        field = removal_request(re.sub(r"^(in|for|across) ", "", extra, flags=re.I))
        if field:
            _, previous = filter_defaults(base, clean)
            return remove_filter(question, previous, field, clean)
        return update_question(question, extra, clean)

    text = " ".join(f"{before} {metric_list} {after}".split())
    text = re.sub(r"^show me ", "Show ", text, flags=re.I)
    _, filters = filter_defaults(text, clean)
    unknown = unknown_words(text, filters)
    if unknown:
        raise ValueError(f"I could not match '{unknown[0]}'. Check the measure and filter names.")
    if "product" in filters and "category" in filters:
        ok = (clean.category == filters["category"]) & (clean["product"] == filters["product"])
        if not ok.any():
            raise ValueError("That product and category do not match. Check your filters.")
    return switch_metric(text, metric_list, clean)


class CompareChat(MetricChat):
    def reply(self, text):
        text = " ".join(text.split())
        self.resolved = ""
        if (text.startswith("/") or not 1 <= len(text) <= 240
                or outside_scope(text) or GENERAL.search(text)):
            return super().reply(text)

        base = self.pending or (self.last if self.can_follow else "")
        month = MONTH_REPLY.fullmatch(text)
        field = removal_request(text)
        follow = FOLLOW_UP.fullmatch(text)
        words = (follow[1] if follow else text).rstrip(" .?!")
        words = re.sub(r",? please$", "", words, flags=re.I)
        try:
            names, before, after = read_list(words)
        except ValueError as error:
            return Decision("CLARIFY", str(error))

        # Keep the list when the next turn changes only a date or filter.
        if not names:
            if not (month or field or (follow and not TOPIC.search(text) and not METRIC.search(text))):
                return super().reply(text)
            if not base or GENERAL.search(base):
                return super().reply(text)
            try:
                names, _, _ = read_list(base)
            except ValueError:
                return super().reply(text)
            if not names:
                return super().reply(text)
            inherit = True
        else:
            inherit = False

        try:
            clean = check_data_quality()
        except ERRORS as error:
            self.can_follow = False
            return Decision("STOP", f"Sales data check failed. {error}")

        try:
            if not inherit:
                question = build_question(base, names, before, after, follow, clean)
            elif month:
                question = change_month(base, month)
            elif field:
                _, previous = filter_defaults(base, clean)
                if not previous or (field != "all" and field not in previous):
                    return Decision("UNCHANGED", "That filter is already off.")
                question = remove_filter(base, previous, field, clean)
            else:
                question = update_question(base, words, clean)

            # Use 'for Office in November' when showing the interpreted question.
            if " for " not in question:
                question = re.sub(rf" in (?!{DATE})", " for ", question, count=1, flags=re.I)
            if len(question) > 240:
                raise ValueError("Please shorten the question.")
            _, filters = filter_defaults(question, clean)
            if unknown_words(question, filters):
                raise ValueError("Please check the metric, month and filter names.")
        except ValueError as error:
            return Decision("CLARIFY", str(error))

        self.resolved = question if text != question else ""
        available, _ = period_choices(clean)
        months, note = propose_period(question, available)
        if not months:
            self.pending = question
            return Decision("CLARIFY", note + " Enter a month or a pair. Available: " + ", ".join(available))

        try:
            result = compare_metrics(clean, names, months, filters)
        except ERRORS as error:
            self.can_follow = False
            return Decision("STOP", f"Could not verify the comparison. {error}")
        self.last, self.pending, self.can_follow = question, "", True
        return result


def main():
    parser = argparse.ArgumentParser(description="Compare multiple sales metrics.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--demo", action="store_true", help="Run the Office example offline.")
    mode.add_argument("--live", action="store_true", help="Allow local AI for general business reviews.")
    args = parser.parse_args()
    chat = CompareChat(live=args.live)
    print("Sales chat | Step 56 | /filters  " + COMMANDS)
    print("Try 'Show all metrics for Office in November?'")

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
    except (EOFError, KeyboardInterrupt):
        print("\nSession ended.")
