"""Step 48. Test the guardrails in sales_rag.py without starting Ollama.

Put this file beside sales_rag.py. Run from the project terminal:
    python check_guardrails.py
    python check_guardrails.py F2 F4
    python check_guardrails.py F1 F9

Read run_tests() first. The saved question and both model replies are simulated.
The practice CSV, data checks, SQL and Pandas calculations, response validation
and fallback logic are real. Nothing is written to the CSV or memory database.
"""
import argparse
import io
import json
import sqlite3
from contextlib import redirect_stdout
from unittest.mock import patch

import sales_rag as rag

QUESTION = "How was business in November?"
SAVED = {
    "question": "How did our business perform in November?",
    "months": ("2026-10", "2026-11"),
    "intent": "performance",
    "filters": {},
}


def selection(first, second):
    return {"first": first, "second": second}


def simulate(reply, *, question=QUESTION, score=0.9091, timeout=False):
    """Substitute the search result and the local HTTP response for one call."""
    content = reply if isinstance(reply, str) else json.dumps(reply)
    envelope = {"done": True, "message": {"content": content}}
    log = io.StringIO()
    # The real ask_qwen() still has to decode and validate the reply.
    with patch.object(rag, "rank_history", return_value=[(score, 1, SAVED)]), \
            patch.object(rag.http.client, "HTTPConnection") as connection, \
            patch.object(rag, "show", wraps=rag.show) as display, redirect_stdout(log):
        client = connection.return_value
        response = client.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps(envelope).encode("utf-8")
        if timeout:
            client.getresponse.side_effect = TimeoutError("Simulated timeout")

        rag.answer(question, [(1, SAVED)])

    # Read the actual evidence sent to Qwen so we can check the displayed text.
    context = None
    if client.request.called:
        request = json.loads(client.request.call_args.kwargs["body"])
        context = json.loads(request["messages"][1]["content"])
    shown = [call.args[0] for call in display.call_args_list]
    return log.getvalue(), context, shown


def check_result(log, context, shown, expected):
    """Check both the decision and the actual facts printed by sales_rag."""
    if "Revenue rose 999%" in log:
        return False
    if expected == "skip":
        return context is None and not shown and "Qwen skipped." in log
    if not context:
        return False

    facts = context["supporting_facts"]
    scope, revenue = context["scope"], context["verified_revenue"]
    if expected == "abstain":
        return shown == [scope] and "insufficient evidence" in log
    if expected == "fallback":
        # This is Python's own default. It does not trust either proposed ID.
        return ("Python fallback." in log and "Qwen selected:" not in log
                and shown == [scope, revenue, facts["F1"]])

    # The exact text must come from the facts for this report.
    evidence = [f"[{key}] {facts[key]}" for key in expected]
    return "Qwen selected:" in log and shown == [scope, revenue, *evidence]


def run_tests():
    cases = [
        ("Valid F1 and F3", selection("F1", "F3"), ["F1", "F3"], {}),
        ("Unknown F9", selection("F1", "F9"), "fallback", {}),
        ("Invented revenue", selection("Revenue rose 999%", "F3"), "fallback", {}),
        ("Missing second field", {"first": "F1"}, "fallback", {}),
        ("Extra field", dict(first="F1", second="F3", amount=999), "fallback", {}),
        ("Broken JSON", '{"first":', "fallback", {}),
        ("Duplicate F1", selection("F1", "F1"), ["F1"], {}),
        ("Insufficient evidence", selection("SKIP", "SKIP"), "abstain", {}),
        ("Qwen timed out", None, "fallback", {"timeout": True}),
        ("Low coffee score", None, "skip",
         {"question": "How to prepare a cup of coffee?", "score": 0.0356}),
        ("Wrong month at 0.99", None, "skip",
         {"question": "How was business in October?", "score": 0.99}),
        ("Wrong category at 0.99", None, "skip",
         {"question": "How was Office business in November?", "score": 0.99}),
    ]
    passed = 0
    example = ""
    for name, reply, expected, options in cases:
        log, context, shown = simulate(reply, **options)
        ok = check_result(log, context, shown, expected)
        result = expected if isinstance(expected, str) else "show " + ", ".join(expected)
        print(f"{'PASS' if ok else 'FAIL'}  {name:<25} expected {result}")
        if ok:
            passed += 1
        else:
            print(log)
        if name == "Unknown F9":
            example = log

    print("\nWatch what happens to the simulated reply F1, F9")
    print(example.strip())
    print(f"\n{passed}/{len(cases)} checks passed.")
    if passed != len(cases):
        raise SystemExit("Review the failed checks above.")


def main():
    parser = argparse.ArgumentParser(description="Test the Step 46 sales guardrails offline.")
    parser.add_argument("ids", nargs="*", help="Optional pair of fact IDs, such as F1 F9.")
    ids = parser.parse_args().ids
    if len(ids) not in (0, 2):
        parser.error("Give two IDs or leave both out to run the checks.")
    print("Step 48 | Simulated model responses | Local practice sales")
    if ids:
        reply = selection(*ids)
        log, context, _ = simulate(reply)
        if context:
            print("Available facts:", ", ".join(context["supporting_facts"]))
        print("Simulated reply:", json.dumps(reply))
        print(log.strip())
    else:
        run_tests()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error, KeyError, OverflowError) as error:
        raise SystemExit(f"Check the Oct-Nov 2026 practice data and project files. {error}") from None
