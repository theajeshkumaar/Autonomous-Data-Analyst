"""Step 30. Ask a sales question and see which Python tools run.

Save this file beside sales_agent.py. Start with the ask() function below.
    python ask_agent.py "Why did revenue decrease in October?"
    python ask_agent.py "Why did revenue decrease in November?"
    python ask_agent.py "Why are we earning less money despite receiving more orders?" --months 2026-10 2026-11

The model can suggest a report label. Only the Python functions below can run.
The input is data/sales.csv. Check the printed scope for any missed filters.
"""
import argparse
import sqlite3
from datetime import datetime
from pathlib import Path

from agent_tools import check_data_quality
from revenue_diagnostics import narrative
from sales_agent import run_agent
from sales_intent import (
    MODEL, ModelError, classify, filter_defaults, outside_scope,
    period_choices, propose_period, report_intro, run_review,
)


def ask(question, *, months=None, test_errors=False):
    """Select one supported workflow, calculate the answer and return a trace."""
    # 1. Stop invalid requests before calling the local model.
    question = question.strip()
    if outside_scope(question):
        raise ValueError("This tool compares completed sales. The requested analysis is outside its scope.")
    clean = check_data_quality(test_errors=test_errors)
    if test_errors:
        raise ValueError("Test data unexpectedly passed validation. Check data_cleaner.py.")
    pair = choose_months(clean, question, months)
    _, filters = filter_defaults(question, clean)

    # 2. Qwen receives the question and the Step 20 instructions, never the CSV.
    intent = classify(question)
    if intent not in WORKFLOWS:
        raise ValueError("No matching analysis. Try a question about monthly sales revenue.")

    # 3. Select a Python function from a fixed dictionary. No generated code or SQL.
    workflow = WORKFLOWS[intent]
    tools, report = workflow(clean, pair, filters, intent)
    return {"intent": intent, "months": pair, "filters": filters,
            "tools": tools, "report": report}


def choose_months(clean, question, months):
    available, pairs = period_choices(clean)
    inferred, note = propose_period(question, available)
    if months is None:
        if inferred is None:
            raise ValueError(f"{note} Available months: {', '.join(available)}. "
                             "Give two months in the question or add --months YYYY-MM YYYY-MM.")
        return inferred

    # Explicit dates are for questions without dates in the wording.
    pair = tuple(months)
    if pair not in pairs:
        raise ValueError("Choose two months in chronological order from " + ", ".join(available))
    if inferred is not None and inferred != pair:
        raise ValueError("The dates conflict. Use the question or --months to specify the period.")
    if inferred is None and note != "Which two months should we compare?":
        raise ValueError("Remove the unclear dates from the question before using --months.")
    return pair


def investigate_decline(clean, pair, filters, intent):
    # Step 29 works on all sales. A filtered question must keep its narrower scope.
    if filters:
        return review_sales(clean, pair, filters, intent)
    result = run_agent(*pair)
    return result["tools"], result["report"]


def explain_orders(clean, pair, filters, intent):
    result = run_review(clean, intent, pair, filters)
    # Step 20 checks that orders rose AND revenue fell before explaining the gap.
    explanation = report_intro(intent, result)
    lines = narrative(result)
    report = lines[:2] + ["This comparison uses sales revenue. Profit would require cost data."]
    report += explanation + lines[2:]
    return ["run_review", "report_intro", "narrative"], "\n".join(report)


def review_sales(clean, pair, filters, intent):
    result = run_review(clean, intent, pair, filters)
    lines = narrative(result)
    if intent == "growth" and result["delta"] <= 0:
        lines.insert(1, "The question assumes an increase. The figures show no increase.")
    if intent == "decline" and result["delta"] >= 0:
        lines.insert(1, "The question assumes a decline. The figures show no decline.")
    return ["run_review", "narrative"], "\n".join(lines)


# The keys match the report labels already used in sales_intent.py.
WORKFLOWS = {
    "decline": investigate_decline,
    "orders_vs_revenue": explain_orders,
    "growth": review_sales,
    "change": review_sales,
    "performance": review_sales,
}


def main():
    parser = argparse.ArgumentParser(description="Compare completed sales using local Qwen.")
    parser.add_argument("question", help="Put your question in double quotes.")
    parser.add_argument("--months", nargs=2, metavar=("EARLIER", "LATER"),
                        help="For undated questions, supply two YYYY-MM values.")
    parser.add_argument("--test-errors", action="store_true", help="Inject five errors in memory.")
    args = parser.parse_args()
    try:
        result = ask(args.question, months=args.months, test_errors=args.test_errors)
        earlier, later = result["months"]
        scope = ", ".join(f"{key}={value}" for key, value in result["filters"].items())
        tools = ", ".join(name + "()" for name in result["tools"])
        text = "\n".join([
            f"Qwen suggestion ({MODEL})   {result['intent']}",
            f"Comparison   {earlier} to {later} | {scope or 'All sales'}",
            f"Analysis tools   {tools}",
            "", result["report"],
        ])
        folder = Path(__file__).resolve().parent / "outputs" / "agent"
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        path = folder / f"ask_{earlier}_{later}_{stamp}.txt"
        with path.open("x", encoding="utf-8") as output:
            output.write(text + "\n")
        # Keep the saved report in UTF-8 and support older Windows terminals.
        print(text.replace("₹", "INR ").replace("−", "-").replace("·", "/"))
        print(f"\nSaved report in {path}")
    except (ModelError, ValueError, OSError, KeyError, OverflowError, sqlite3.Error) as error:
        raise SystemExit(f"Stopped. {error}") from None


if __name__ == "__main__":
    main()
