"""Step 57. Ask for a report, then type 'Break it down by category'.

Save beside agent_compare.py. Run python agent_breakdown.py --demo.
Start with group_orders(). A breakdown is one view of your current question.
"""
import argparse
import re
import sqlite3
from collections import namedtuple
from contextlib import closing

from agent_chat import display
from agent_compare import ALL, CompareChat, format_value, read_list
from agent_context import COMMANDS
from agent_decision import ERRORS, Decision, unknown_words
from agent_metrics import GENERAL, METRIC, label, measure
from agent_tools import check_data_quality
from data_cleaner import FIELDS
from revenue_diagnostics import month_label
from sales_intent import filter_defaults, outside_scope, period_choices, propose_period
from sales_rag import show

DIMENSIONS = ("category", "product", "city")
Totals = namedtuple("Totals", "orders units revenue")
ZERO = Totals(0, 0, 0)
EXAMPLE = ("Show revenue in November.", "Break it down by category.",
           "What about Electronics?", "By product.")


def group_orders(clean, months, filters, field):
    """One row per completed order in this project. Count rows and sum units."""
    if field not in DIMENSIONS or not set(filters).issubset(DIMENSIONS):
        raise ValueError("Use category, city or product.")
    if len(months) != 2 or months[0] >= months[1] or not set(months) <= set(clean.order_date.str[:7]):
        raise ValueError("Choose two available months in chronological order.")

    # Pandas groups the same set of completed orders for every requested metric.
    done = clean.loc[clean.status == "Completed"].copy()
    done["month"] = done.order_date.str[:7]
    done = done[done.month.isin(months)]
    for key, value in filters.items():
        done = done[done[key] == value]
    if done.empty:
        raise ValueError("No completed orders matched these filters in either month.")
    done["revenue"] = done.quantity * done.unit_price
    table = done.groupby([field, "month"]).agg(
        orders=("order_id", "size"), units=("quantity", "sum"), revenue=("revenue", "sum")
    )
    groups = {key: Totals(*map(int, row)) for key, row in table.iterrows()}

    # Cross-check each group independently. Only fixed column names enter SQL.
    query = f"""SELECT {field}, substr(order_date,1,7), count(*),
                       sum(quantity), sum(quantity * unit_price)
                FROM sales WHERE status = 'Completed'
                AND substr(order_date,1,7) IN (?, ?)"""
    args = list(months)
    for key in DIMENSIONS:
        if key in filters:
            query += f" AND {key} = ?"
            args.append(filters[key])
    with closing(sqlite3.connect(":memory:")) as db:
        clean[FIELDS].to_sql("sales", db, index=False)
        db.execute("PRAGMA query_only = ON")
        rows = db.execute(query + " GROUP BY 1, 2", args)
        checked = {(name, month): Totals(n, q, r) for name, month, n, q, r in rows}
    if groups != checked:
        raise ValueError("SQL and Pandas disagree on the grouped orders.")

    # A group can occur in only one month. Give it zero orders in the other.
    names = sorted({name for name, month in groups})
    pairs = {name: tuple(groups.get((name, m), ZERO) for m in months) for name in names}
    overall = []
    for index, month in enumerate(months):
        data = done[done.month == month]
        total = Totals(len(data), int(data.quantity.sum()), int(data.revenue.sum()))
        sums = tuple(map(sum, zip(*(pair[index] for pair in pairs.values()))))
        if sums != total:
            raise ValueError("The groups do not add up to the monthly totals.")
        overall.append(total)
    return pairs, overall


def render_table(pairs, overall, field, metric, months):
    """Compute the overall average from total revenue / total completed orders."""
    cash = metric in ("revenue", "average order value")
    title = metric.capitalize() + (" (INR)" if cash else "")
    earlier, later = map(month_label, months)
    lines = ["", title, f"{field.title():<18} {earlier:>14} {later:>14} {'Change':>13} {'Rate':>9}"]

    def number(value):
        return format_value(value, metric).removeprefix("INR ")

    def row(name, pair):
        old, new = (measure(item, metric) for item in pair)
        change = rate = "N/A"
        if old is not None and new is not None:
            delta = new - old
            sign = "+" if delta > 0 else "-" if delta < 0 else ""
            change = sign + number(abs(delta))
            if old:
                rate = f"{float(delta / old):+.2%}" if delta else "0.00%"
        return f"{name:<18} {number(old):>14} {number(new):>14} {change:>13} {rate:>9}"

    for name, pair in pairs.items():
        lines.append(row(name, pair))
    lines.append(row("Overall", overall))
    return lines


SHORT = re.compile(
    r"(?:(?:please|what about|how about|and) )?"
    r"(?:(?:break (?:it |this |that )?down|group(?: it)?|split(?: it)?|breakdown) )?"
    r"by (category|city|product)(?:,? please)?[.?!]*", re.I)
DIRECT = re.compile(r"show (.+?) by (category|city|product)\b(.*)", re.I)
HINT = "Try 'Show revenue in November', then 'Break it down by category', 'By city' or 'By product'."


class BreakdownChat(CompareChat):
    def reply(self, text):
        text = " ".join(text.split())
        self.resolved = ""
        if (text.startswith("/") or len(text) > 240 or outside_scope(text)
                or GENERAL.search(text)):
            return super().reply(text)
        short, direct = SHORT.fullmatch(text), DIRECT.fullmatch(text)
        if short:
            if self.pending:
                return Decision("CLARIFY", "Give the missing month first, or use /cancel.")
            if not self.can_follow or not self.last:
                return Decision("CLARIFY", HINT)
            field, question = short[1].lower(), self.last
        elif direct:
            field = direct[2].lower()
            question = f"Show {direct[1]}{direct[3]}"
        elif re.search(r"\bby\b", text, re.I):
            return Decision("CLARIFY", HINT)
        else:
            return super().reply(text)

        try:
            clean = check_data_quality()
        except ERRORS as error:
            return Decision("STOP", f"Sales data check failed. {error}")

        try:
            metrics, _, _ = read_list(question)
            if not metrics:
                match = METRIC.search(question)
                if match:
                    metrics = (label(match[0]),)
                elif re.search(r"\b(business|performance)\b", question, re.I):
                    metrics = ALL
                else:
                    raise ValueError(HINT)
            # Use the current names and dates. Never widen an outdated filter.
            question = re.sub(r"\ball (?:four )?metrics\b", ", ".join(ALL), question, flags=re.I)
            question = METRIC.sub(lambda match: label(match[0]), question)
            _, filters = filter_defaults(question, clean)
            extra = unknown_words(question, filters)
            if extra:
                raise ValueError(f"I could not match '{extra[0]}'. Check the filters and metrics.")
            months, note = propose_period(question, period_choices(clean)[0])
            if not months:
                raise ValueError(note + " " + HINT)
        except ValueError as error:
            return Decision("CLARIFY", str(error))

        try:
            pairs, overall = group_orders(clean, months, filters, field)
        except ERRORS as error:
            return Decision("STOP", f"Could not verify the breakdown. {error}")
        scope = " | ".join(filters.values()) or "All sales"
        lines = [f"{scope} | Completed orders only | Grouped by {field}"]
        for metric in metrics:
            lines.extend(render_table(pairs, overall, field, metric, months))
        if "average order value" in metrics:
            lines.append("Overall average = total revenue / total completed orders.")
        if direct:
            self.last, self.pending, self.can_follow = question, "", True
        self.resolved = question.rstrip(" .!?") + f" by {field}."
        return Decision("REPORT", "SQL and Pandas agree. Totals checked.", tuple(lines))


def main():
    parser = argparse.ArgumentParser(description="Break a sales comparison into groups.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--demo", action="store_true", help="Run the offline practice conversation.")
    mode.add_argument("--live", action="store_true", help="Allow local AI for general business reviews.")
    args = parser.parse_args()
    chat = BreakdownChat(live=args.live)
    print("Sales chat | Step 57 | /filters  " + COMMANDS)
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
        if text.casefold() in ("/exit", "exit", "/quit"):
            break
        if text:
            respond(text)


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("\nSession ended.")
