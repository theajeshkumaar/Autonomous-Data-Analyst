"""Step 49. Retry an invalid fact selection once, then fall back to verified data.

Save this file next to sales_rag.py. Read select_facts() first.
    python agent_recovery.py
    python agent_recovery.py --live "How was business in November?"

The offline examples use simulated replies and the real practice CSV.
Live mode uses local Ollama and the saved history from Step 35.
"""
import argparse
import json
import re
import sqlite3
from unittest.mock import patch

from agent_tools import check_data_quality
from memory_filter import DEFAULT_THRESHOLD, QUESTIONS, filter_matches
from revenue_diagnostics import narrative
from sales_intent import REPORTS, filter_defaults, outside_scope, period_choices, propose_period, run_review
from sales_rag import ask_qwen, show
from semantic_memory import rank_history, read_history

# Step 46 raises ValueError for these response problems. A new selection may help.
# If the service is unavailable, do not spend another turn waiting for it.
CORRECTABLE = {
    "Unknown fact ID.", "Unexpected model response.",
    "Unreadable model response.", "Incomplete model response.",
}


def select_facts(context):
    """Return fact IDs, [] for insufficient evidence, or None for a fallback."""
    for attempt in (1, 2):
        try:
            ids = ask_qwen(context)  # Step 46 validates both attempts.
        except ValueError as error:
            print(f"Attempt {attempt} failed. {error}")
            if attempt == 2 or str(error) not in CORRECTABLE:
                return None
            allowed = ", ".join(context["supporting_facts"])
            print(f"Requesting one correction. Available facts: {allowed}")
            # Preserve the original evidence. Never put a rejected reply in the prompt.
            context = dict(context, correction=(
                f"The previous selection failed validation. {error} "
                f"Return first and second using only these IDs: {allowed}. "
                "Choose two different supported IDs. If unsure, use SKIP for both."
            ))
        else:
            if ids:
                print(f"Attempt {attempt} accepted: {', '.join(ids)}")
            return ids


def present(context):
    """Only the verified report supplies the displayed sales figures."""
    chosen = select_facts(context)
    if chosen == []:
        print("Stopped. Insufficient evidence. No retry or sales summary.")
        return "abstained"
    if chosen is None:
        print("Python fallback. Using verified revenue and the default F1 summary.")
        chosen = ["F1"]
        result = "fallback"
    else:
        result = "accepted"

    show(context["verified_revenue"])
    for key in chosen:
        show(f"[{key}] {context['supporting_facts'][key]}")
    return result


def build_context(clean, question, turn):
    report = run_review(clean, turn["intent"], turn["months"], turn["filters"])
    lines = narrative(report)
    return {"current_question": question, "retrieved_question": turn["question"],
            "saved_report": REPORTS[turn["intent"]], "scope": lines[0],
            "verified_revenue": lines[1],
            "supporting_facts": {f"F{i}": t for i, t in enumerate(lines[2:-1], 1)}}


def demo():
    """Simulate only model replies. Keep the Step 46 validation and sales checks."""
    turn = {"question": "How did our business perform in November?",
            "intent": "performance", "months": ("2026-10", "2026-11"), "filters": {}}
    context = build_context(check_data_quality(), QUESTIONS[0], turn)
    print("Step 49 | Practice CSV | Simulated Qwen replies")
    show(context["scope"])
    cases = [
        ("Valid immediately", [("F2", "F4")], "accepted"),
        ("Corrected once", [("F3", "F9"), ("F1", "F3")], "accepted"),
        ("Two invalid replies", [("F3", "F9"), ("F1", "F9")], "fallback"),
        ("Insufficient evidence", [("SKIP", "SKIP")], "abstained"),
    ]
    for name, pairs, expected in cases:
        print("\n" + name + " | " + " -> ".join(", ".join(pair) for pair in pairs))
        replies = []
        for first, second in pairs:
            content = json.dumps({"first": first, "second": second})
            replies.append(json.dumps({"done": True, "message": {"content": content}}).encode())
        # Only replace the HTTP connection during this example. No Ollama is needed.
        with patch("sales_rag.http.client.HTTPConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.side_effect = replies
            result = present(context)
            if result != expected or connection.call_count != len(pairs):
                raise ValueError(f"Unexpected outcome for {name}. Check the practice data and Step 46.")
    print("\n4/4 recovery examples passed.")


def live(question):
    """Reuse Step 46's retrieval checks before any Qwen call."""
    history = read_history()
    if not history:
        print("No saved questions. Run python persistent_memory.py and enter /example, then /exit.")
        return
    if outside_scope(question) or not re.search(
            r"\b(business|performance|perform\w*|revenue|sales|orders?|units?|money)\b", question, re.I):
        print("Qwen skipped. Ask about monthly sales performance.")
        return
    clean = check_data_quality()
    months, note = propose_period(question, period_choices(clean)[0])
    if months is None:
        print("Qwen skipped.", note)
        return
    _, filters = filter_defaults(question, clean)
    matches = filter_matches(rank_history(question, history), DEFAULT_THRESHOLD)
    for score, row_id, turn in matches:
        if (turn["months"] == months and turn["filters"] == filters
                and turn["intent"] in REPORTS):
            print(f"Retrieved #{row_id} ({score:.4f}): {turn['question']}")
            context = build_context(clean, question, turn)
            show(context["scope"])
            present(context)
            return
    print("Qwen skipped. No close match with the same months and recognized filters.")


def main():
    parser = argparse.ArgumentParser(description="Run four offline examples or a live sales question.")
    parser.add_argument("--live", metavar="QUESTION", help="A monthly question in double quotes.")
    args = parser.parse_args()
    if args.live is None:
        demo()
    else:
        question = " ".join(args.live.split())
        if not 1 <= len(question) <= 240:
            parser.error("Use 1 to 240 characters.")
        live(question)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, OverflowError, ValueError, sqlite3.Error) as error:
        raise SystemExit(f"Stopped. {error}") from None
