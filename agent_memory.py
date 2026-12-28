"""Step 34. Remember a sales question for the next turn in this terminal.

Place this file next to agent_plan.py and run either command.
    python agent_memory.py --demo
    python agent_memory.py

Read answer() first. Try "How did our business perform in November?"
and then "What about October?" in the same session.
"""
import argparse
import calendar
import re
import sqlite3

from agent_plan import run_plan
from agent_tools import check_data_quality
from sales_intent import (MODEL, REPORTS, ModelError, classify, filter_defaults,
                          outside_scope, period_choices, propose_period)

EXAMPLES = ("How did our business perform in November?", "What about October?")
MONTHS = "|".join([*calendar.month_name[1:], *calendar.month_abbr[1:]])
# Match only a month by itself or a short phrase like "And Oct 2026?".
FOLLOW_UP = re.compile(
    rf"(?:(?:what about|how about|and) )?(?:in )?"
    rf"(?:(?:{MONTHS})(?: \d{{4}})?|\d{{4}}-\d{{2}})[?!.]*", re.I
)


def answer(question, clean, history, *, demo=False):
    """Reuse the last successful request for a month-only follow-up."""
    question = " ".join(question.split())
    if outside_scope(question):
        raise ValueError("This tool supports monthly comparisons of completed sales only.")

    follow_up = FOLLOW_UP.fullmatch(question)
    if follow_up and not history:
        raise ValueError("Ask a full question first, for example: " + EXAMPLES[0])

    # Always work out the new dates, even when the report type stays the same.
    available, _ = period_choices(clean)
    months, note = propose_period(question, available)
    if months is None:
        raise ValueError(note + " Available months: " + ", ".join(available))

    if follow_up:
        previous = history[-1]  # The most recent successful question.
        intent = previous["intent"]
        filters = previous["filters"].copy()
        source = "From memory"
    else:
        _, filters = filter_defaults(question, clean)
        intent = "performance" if demo else classify(question)
        source = "Demo" if demo else MODEL

    if intent not in REPORTS:
        raise ValueError("No matching report. Try a monthly sales performance question.")

    # Run the existing SQL and Pandas checks again for these months.
    lines = []
    run_plan(clean, months, filters, intent, emit=lines.append)

    # Only a successful analysis can become the context for the next turn.
    turn = dict(question=question, intent=intent, months=months, filters=filters)
    history.append(turn)
    print(f"{source} | {describe(turn)}")
    for line in lines:
        if not demo or line.startswith(("1. revenue()", "2. orders()", "Stop.")):
            print(line.replace("₹", "INR ").replace("−", "-"))


def describe(turn):
    earlier, later = turn["months"]
    scope = ", ".join(f"{k}={v}" for k, v in turn["filters"].items()) or "All sales"
    return f"{turn['intent']} | {earlier} to {later} | {scope}"


def main():
    parser = argparse.ArgumentParser(description="Ask connected monthly sales questions.")
    parser.add_argument("--demo", action="store_true", help="Run two examples without Ollama.")
    args = parser.parse_args()
    clean = check_data_quality()  # One validated snapshot per session.
    history = []                 # Each new session starts empty.

    if args.demo:
        print("Offline demo. First report is set to performance. Showing revenue and orders.")
        for question in EXAMPLES:
            print("\nYou> " + question)
            answer(question, clean, history, demo=True)
        return

    print("Sales memory | /history | /clear | /exit")
    print("Try: " + EXAMPLES[0])
    while True:
        question = input("\nYou> ").strip()
        command = question.casefold()
        if not question:
            continue
        if command in ("/exit", "exit", "/quit"):
            break
        if command == "/clear":
            history.clear()
            print("Memory cleared. Ask a full question to begin again.")
        elif command == "/history":
            if not history:
                print("Memory is empty.")
            for index, turn in enumerate(history, start=1):
                print(f"{index}. {turn['question']}\n   {describe(turn)}")
        elif command.startswith("/"):
            print("Available commands: /history, /clear, /exit")
        else:
            try:
                answer(question, clean, history)
            except (ValueError, ModelError, KeyError, OSError, OverflowError, sqlite3.Error) as error:
                print(str(error).replace("click Ask AI again", "ask again here"))


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("\nSession ended.")
    except (ValueError, KeyError, OSError, OverflowError, sqlite3.Error) as error:
        raise SystemExit(f"Stopped. {error}") from None
