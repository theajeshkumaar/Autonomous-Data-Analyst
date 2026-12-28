"""Step 50. Decide whether to explain, clarify, stop or report.

Save alongside agent_recovery.py. Start with decide() below.
    python agent_decision.py "What was our profit in November?"
    python agent_decision.py "How was business?"
    python agent_decision.py --live "How was business in November?"

A small English vocabulary covers monthly sales reviews. Python checks the
request and calculates the report. Only --live uses memory and local Ollama.
No question, report, or change to the practice CSV is saved.
"""
import argparse
import calendar
import re
import sqlite3
from dataclasses import dataclass

from agent_recovery import build_context, select_facts
from agent_tools import check_data_quality
from memory_filter import DEFAULT_THRESHOLD
from sales_intent import filter_defaults, outside_scope, period_choices, propose_period
from sales_rag import show
from semantic_memory import rank_history, read_history


@dataclass(frozen=True)
class Decision:
    action: str
    reason: str
    lines: tuple = ()


# Be conservative. An unknown place or product must not turn into "all sales".
WORDS = set("""
a about all an and are at average between business change changed compare
compared completed decrease decreased decline declined did do does down drop
dropped during earn earning fall falling fell for from go growth had has have
how in increase increased is less loss losses many money more of on order orders our overall
perform performance please receiving revenue review rise rose sales show sold
the to total units up us value vs was we went were what why wrong despite
""".split())
MONTHS = "|".join([*calendar.month_name[1:], *calendar.month_abbr[1:]])
DATE = rf"\b(?:\d{{4}}-\d{{2}}|(?:{MONTHS})(?: \d{{4}})?)\b"
ERRORS = (OSError, ValueError, KeyError, OverflowError, sqlite3.Error)


def unknown_words(question, filters):
    text = re.sub(DATE, " ", question, flags=re.I)
    for name in filters.values():
        text = re.sub(r"(?<!\w)" + re.escape(name) + r"(?!\w)", " ", text, flags=re.I)
    return [word for word in re.findall(r"\w+", text.lower()) if word not in WORDS]


def decide(question, *, live=False, test_errors=False):
    """A return ends this path immediately. Only a clear, checked request reaches Qwen."""
    question = " ".join(question.split())
    if not 1 <= len(question) <= 240:
        return Decision("CLARIFY", "Enter one question of up to 240 characters.")

    # 1. Retrying a model cannot supply missing columns.
    if re.search(r"\b(profit\w*|margins?|net income|net earnings|net loss|gross loss|earnings)\b", question, re.I):
        return Decision("MISSING DATA",
            "I cannot calculate profit from these sales records. Product costs are missing. "
            "Net profit also needs operating expenses and other relevant costs. "
            "I can compare sales revenue instead.")
    if re.search(r"\b(costs?|expenses?|cogs)\b", question, re.I):
        return Decision("MISSING DATA", "The practice file has selling prices but no cost or expense data.")
    if outside_scope(question):
        return Decision("UNSUPPORTED", "This report covers past sales from completed orders only.")
    if re.search(r"\b(loss|losses)\b", question, re.I) and not re.search(r"\b(sales|revenue)\b", question, re.I):
        return Decision("CLARIFY", "Do you mean a drop in revenue or a net loss? A net loss needs cost data.")
    if not re.search(r"\b(business|performance|sales|revenue|orders?|units?)\b", question, re.I):
        return Decision("CLARIFY", "Which sales measure and month? Try 'How was business in November?'")

    # 2. A failed quality check must end the run, even when an old answer exists.
    try:
        clean = check_data_quality(test_errors=test_errors)
    except ERRORS as error:
        return Decision("STOP", f"Sales data check failed. {error}")

    # 3. Ask for missing details. Never silently discard unfamiliar filters.
    available, _ = period_choices(clean)
    months, note = propose_period(question, available)
    if months is None:
        return Decision("CLARIFY", note + " Available months include " + ", ".join(available[-6:]) + ".")
    try:
        _, filters = filter_defaults(question, clean)
    except ValueError as error:
        return Decision("CLARIFY", str(error))
    unknown = unknown_words(question, filters)
    if unknown:
        return Decision("CLARIFY", f"I could not match '{unknown[0]}'. "
                        "Use the exact city, category or product name, or simplify the question.")

    # 4. Recalculate the current scope before reading optional memory.
    turn = dict(question=question, months=months, filters=filters, intent="performance")
    try:
        context = build_context(clean, question, turn)
    except ERRORS as error:
        return Decision("STOP", f"Could not verify this comparison. {error}")
    if not live:
        return python_report(context, "REPORT", "SQL and Pandas verified the monthly comparison.")
    return live_report(context, turn)


def python_report(context, action, reason):
    facts = context["supporting_facts"]
    lines = [context["scope"], context["verified_revenue"], facts["F1"]]
    return Decision(action, reason, tuple(lines))


def live_report(context, turn):
    """Only a matching performance question can guide the choice of facts."""
    try:
        history = [(key, old) for key, old in read_history()
                   if all(old[k] == turn[k] for k in ("months", "filters", "intent"))]
        ranked = rank_history(turn["question"], history) if history else []
    except ERRORS as error:
        return python_report(context, "FALLBACK", f"Memory search unavailable. {error} Using verified data.")
    if not ranked or ranked[0][0] < DEFAULT_THRESHOLD:
        return python_report(context, "REPORT", "No matching memory. Using the verified Python report.")

    score, key, saved = ranked[0]
    print(f"Matched saved question #{key} ({score:.4f}).")
    context["retrieved_question"] = saved["question"]
    ids = select_facts(context)  # Step 49 validates each reply and allows at most one correction.
    if ids is None:
        return python_report(context, "FALLBACK", "No valid AI selection. Using the verified Python report.")
    if not ids:
        return Decision("STOP", "Qwen returned SKIP. Insufficient evidence for a summary.")
    facts = context["supporting_facts"]
    lines = [context["scope"], context["verified_revenue"]]
    # F1 holds the requested order counts and units even if Qwen chose other facts.
    if "F1" not in ids and re.search(r"\b(orders?|units?)\b", turn["question"], re.I):
        lines.append(f"[F1] {facts['F1']}")
    lines.extend(f"[{key}] {facts[key]}" for key in ids)
    return Decision("REPORT", "Qwen selected verified facts.", tuple(lines))


def main():
    parser = argparse.ArgumentParser(description="Step 50. Review monthly sales from completed orders.")
    parser.add_argument("question", help="One sales question in double quotes.")
    parser.add_argument("--live", action="store_true", help="Try local memory and Ollama after validation.")
    parser.add_argument("--test-errors", action="store_true", help="Introduce five errors in a copy in memory.")
    args = parser.parse_args()
    result = decide(args.question, live=args.live, test_errors=args.test_errors)
    show(f"{result.action} | {result.reason}")
    for line in result.lines:
        show(line)


if __name__ == "__main__":
    main()
