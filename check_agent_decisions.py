"""Run python check_agent_decisions.py with the original practice sales.csv.

These tests use the project's real data checks, SQL, Pandas and validation.
Saved questions, similarity scores and responses from Qwen are simulated.
No Ollama, internet connection or saved conversation is needed.
"""
import io
import json
from contextlib import redirect_stdout
from unittest.mock import patch

import agent_decision as agent
from data_cleaner import SOURCE

QUESTION = "How was business in November?"
SAVED = dict(question="How did our business perform in November?",
             intent="performance", filters={}, months=("2026-10", "2026-11"))
GOOD = ("F1", "F3")
BAD = ("F3", "F9")


def reply(pair):
    selection = json.dumps({"first": pair[0], "second": pair[1]})
    return json.dumps({"done": True, "message": {"content": selection}}).encode("utf-8")


def check(name, question, expected, contains, *, responses=(), bad_rows=False,
          score=0.9091, search=False, live=True, memory=True):
    rows = [(1, SAVED)] if memory else []
    with patch.object(agent, "read_history", return_value=rows) as history, \
         patch.object(agent, "rank_history", return_value=[(score, 1, SAVED)]) as rank, \
         patch("sales_rag.http.client.HTTPConnection") as connection, \
         redirect_stdout(io.StringIO()):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.read.side_effect = [reply(pair) for pair in responses]
        result = agent.decide(question, live=live, test_errors=bad_rows)
    output = " ".join((result.reason, *result.lines))
    if result.action != expected or contains not in output:
        raise AssertionError(f"{name} returned {result}")
    if connection.call_count != len(responses) or rank.called != search:
        raise AssertionError(f"{name} made unexpected model calls")
    if expected in ("REPORT", "FALLBACK"):
        if not result.lines or "F9" in output:
            raise AssertionError(f"{name} has invalid evidence")
    elif result.lines or (history.called and not responses):
        raise AssertionError(f"{name} should have stopped earlier")
    print(f"PASS  {name:<29} {result.action:<13} Qwen calls: {connection.call_count}")


def run():
    before = SOURCE.read_bytes()
    print("Agent decisions | Practice data | Simulated model replies")
    check("No cost data", "What was our profit in November?", "MISSING DATA", "Product costs")
    check("Missing month", "How was business?", "CLARIFY", "Which two months")
    check("Unknown place", "Show revenue for Mumbai in November", "CLARIFY", "mumbai")
    check("Bad records", QUESTION, "STOP", "5 rows", bad_rows=True)
    check("Unsupported forecast", "Predict sales next year", "UNSUPPORTED", "past sales")
    check("Incorrect assumption", "Why did revenue decrease in October?", "REPORT", "rose 64.95%", live=False)
    check("Different category", "Show Office revenue in November", "REPORT", "87.76%")
    check("Empty memory", QUESTION, "REPORT", "44.43%", memory=False)
    check("Weak match", QUESTION, "REPORT", "44.43%", score=0.20, search=True)
    check("Valid immediately", QUESTION, "REPORT", "[F3]", responses=(GOOD,), search=True)
    check("One correction", QUESTION, "REPORT", "[F1]", responses=(BAD, GOOD), search=True)
    check("Two invalid selections", QUESTION, "FALLBACK", "44.43%", responses=(BAD, BAD), search=True)
    check("Insufficient evidence", QUESTION, "STOP", "SKIP", responses=(("SKIP", "SKIP"),), search=True)
    if SOURCE.read_bytes() != before:
        raise AssertionError("The practice CSV changed.")
    print("\n13/13 decision checks passed. Practice CSV unchanged.")


if __name__ == "__main__":
    run()
