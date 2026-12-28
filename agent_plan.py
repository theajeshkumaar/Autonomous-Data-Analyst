"""Step 32. Build a plan from function references, then run it one step at a time.

Save beside ask_agent.py. Start reading at execute() and the two plans below it.
    python agent_plan.py --demo
    python agent_plan.py "What went wrong with our business performance in November?"
    python agent_plan.py "Why did revenue decrease in October?"

Qwen classifies a question. Python plans the steps and checks the numbers.
The demo uses a fixed goal and the same real calculations, without calling Qwen.
"""
import argparse
import sqlite3
from datetime import datetime
from pathlib import Path

from agent_tools import check_data_quality
from ask_agent import choose_months
from revenue_diagnostics import amount, explain_product, monthly_evidence, product_changes
from sales_insights import movement
from sales_intent import MODEL, REPORTS, ModelError, classify, filter_defaults, outside_scope


def run_plan(clean, months, filters, intent, emit=print):
    """All the tools below share one validated copy of the sales data."""
    if intent not in REPORTS:
        raise ValueError("Please ask about a supported monthly sales comparison.")
    facts = {}
    steps = []

    def revenue():
        # Step 19 verifies the completed orders in both SQLite and Pandas.
        rows, _, _ = monthly_evidence(clean, months, filters)
        totals = rows.groupby("month")[["revenue", "orders", "units"]].sum()
        totals = totals.reindex(months, fill_value=0)
        before, after = map(int, totals["revenue"])
        facts.update(rows=rows, totals=totals, change=after - before)
        return (f"Revenue {movement(before, after)} from {amount(before)} to {amount(after)} "
                f"({amount(after - before, True)}).")

    def orders():
        totals = facts["totals"]
        first, last = map(int, totals["orders"])
        old_units, new_units = map(int, totals["units"])
        facts["extra_orders"] = last - first
        return f"Completed orders went from {first} to {last}. Units sold went from {old_units} to {new_units}."

    def average_order_value():
        totals = facts["totals"]
        if (totals["orders"] == 0).any():
            return "One month has no completed orders, so its average order value is undefined."
        a, b = totals["revenue"] / totals["orders"]
        text = f"Average order value {movement(a, b)} from {amount(a)} to {amount(b)}."
        if facts["extra_orders"] > 0 and facts["change"] < 0:
            text += " The lower average outweighed the extra orders."
        return text

    def categories():
        rows = facts["rows"]
        grouped = rows.groupby(["category", "month"])["revenue"].sum().unstack(fill_value=0)
        table = grouped.reindex(columns=list(months), fill_value=0)
        changes = table[months[1]] - table[months[0]]
        if int(changes.sum()) != facts["change"]:
            raise ValueError("Category changes do not add up to the revenue change.")
        # Focus on the category that moved furthest in the direction of the total.
        ranked = changes.sort_values(ascending=facts["change"] < 0, kind="stable")
        facts["focus"] = ranked.index[0]
        facts["category_change"] = int(ranked.iloc[0])
        return "Revenue changes by category   " + ", ".join(
            f"{name} {amount(delta, True)}" for name, delta in ranked.items())

    def products():
        rows = facts["rows"]
        focus = facts["focus"]
        items = product_changes(rows[rows["category"] == focus], months)
        if int(items["delta"].sum()) != facts["category_change"]:
            raise ValueError("Product changes do not add up to the category change.")
        lead = items.sort_values("delta", ascending=facts["change"] < 0, kind="stable").iloc[0]
        return f"{focus}  |  {lead['product']} {amount(lead.delta, True)}\n   " + explain_product(lead)

    def execute(plan):
        # Reading a function's name does not call it. The parentheses below do.
        emit("Plan   " + ", ".join(tool.__name__ for tool in plan))
        for tool in plan:
            finding = tool()
            steps.append(tool.__name__)
            emit(f"{len(steps)}. {tool.__name__}()   {finding}")

    # Plan 1. Choose the starting measurements from the question.
    if intent in ("performance", "orders_vs_revenue"):
        plan = [revenue, orders]
    else:
        plan = [revenue]
    execute(plan)

    # Plan 2. The first results now tell us whether the question's premise holds.
    change = facts["change"]
    follow_up = []
    if intent == "decline" and change >= 0:
        emit("Stop. There was no decline to investigate.")
    elif intent == "growth" and change <= 0:
        emit("Stop. There was no growth to investigate.")
    elif intent == "orders_vs_revenue" and (change >= 0 or facts["extra_orders"] <= 0):
        emit("Stop. The records do not show both more orders and less revenue.")
    else:
        if intent in ("performance", "orders_vs_revenue"):
            follow_up.append(average_order_value)
        if change != 0 and intent != "change":
            emit("Revenue changed. Check the category and product contributions.")
            follow_up.extend([categories, products])
        if follow_up:
            execute(follow_up)
    return steps


def main():
    parser = argparse.ArgumentParser(description="Watch a monthly sales analysis run step by step.")
    parser.add_argument("question", nargs="?", help="Ask one question in double quotes.")
    parser.add_argument("--demo", action="store_true", help="Offline November performance example.")
    parser.add_argument("--months", nargs=2, metavar=("EARLIER", "LATER"),
                        help="Add YYYY-MM YYYY-MM if the question omits dates.")
    parser.add_argument("--test-errors", action="store_true", help="Check five bad rows in memory.")
    args = parser.parse_args()
    if args.demo and (args.question or args.months):
        parser.error("Use --demo alone or give a question without --demo.")
    if not args.demo and not args.question:
        parser.error("Give a question or use --demo.")
    question = "How did our business perform in November 2026?" if args.demo else args.question
    if outside_scope(question):
        raise ValueError("Only monthly comparisons of completed sales are supported.")
    clean = check_data_quality(test_errors=args.test_errors)
    if args.test_errors:
        raise ValueError("The test data unexpectedly passed. Check the validation rules.")
    months = choose_months(clean, question, args.months)
    _, filters = filter_defaults(question, clean)
    intent = "performance" if args.demo else classify(question)
    if intent not in REPORTS:
        raise ValueError("No matching report. Try a monthly revenue or performance question.")

    lines = []

    def show(line):
        lines.append(line)
        print(line.replace("₹", "INR ").replace("−", "-"), flush=True)

    source = "Offline demo" if args.demo else MODEL
    scope = ", ".join(f"{key}={value}" for key, value in filters.items()) or "All sales"
    show(f"{source} | {intent} | {months[0]} to {months[1]} | {scope}")
    run_plan(clean, months, filters, intent, emit=show)
    folder = Path(__file__).resolve().parent / "outputs" / "agent"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"plan_{datetime.now():%Y%m%d_%H%M%S_%f}.txt"
    with path.open("x", encoding="utf-8") as report:
        report.write("\n".join(lines) + "\n")
    print(f"Saved report in {path}")


if __name__ == "__main__":
    try:
        main()
    except ModelError as error:
        message = str(error).replace("click Ask AI again", "run the command again")
        raise SystemExit(f"Stopped. {message}") from None
    except (ValueError, KeyError, OSError, OverflowError, sqlite3.Error) as error:
        raise SystemExit(f"Stopped. {error}") from None
