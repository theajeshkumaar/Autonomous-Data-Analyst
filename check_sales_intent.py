"""Run 'python check_sales_intent.py' or add '--live' to try both questions with Ollama."""
import json
import sys
import unittest
from unittest.mock import patch

import pandas as pd

from data_cleaner import SOURCE, clean_sales
from sales_intent import (EXAMPLES_AI, MODEL, ModelError, classify, decode, filter_defaults,
                          order_effects, period_choices, propose_period, report_intro, run_review)


class MonthlyReports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = pd.read_csv(SOURCE, dtype="string", encoding="utf-8-sig",
                          keep_default_na=False, skip_blank_lines=False)
        cls.clean, flagged, _ = clean_sales(raw)
        if not flagged.empty:
            raise ValueError("Resolve the flagged rows in the practice file first.")
        cls.months, cls.pairs = period_choices(cls.clean)

    def test_performance_review(self):
        period, _ = propose_period(EXAMPLES_AI[0], self.months)
        self.assertEqual(period, ("2026-10", "2026-11"))
        result = run_review(self.clean, "performance", period, {})
        self.assertEqual((result["before"], result["after"]), (154227, 85702))

    def test_missing_dates_require_a_choice(self):
        period, _ = propose_period(EXAMPLES_AI[1], self.months)
        self.assertIsNone(period)
        with self.assertRaises(ValueError):
            run_review(self.clean, "orders_vs_revenue", period, {})

    def test_order_value_math(self):
        r = run_review(self.clean, "orders_vs_revenue", ("2026-10", "2026-11"), {})
        count, aov = order_effects(r)
        self.assertEqual(count+aov, -68525)
        self.assertEqual(round(float(count), 2), 28041.27)
        self.assertEqual(round(float(aov), 2), -96566.27)
        self.assertIn("52.98%", report_intro("orders_vs_revenue", r)[0])

    def test_wrong_premise(self):
        r = run_review(self.clean, "orders_vs_revenue", ("2026-09", "2026-10"), {})
        self.assertIn("do not both hold", report_intro("orders_vs_revenue", r)[0])

    def test_local_filters(self):
        _, filters = filter_defaults("What happened to Office in November?", self.clean)
        r = run_review(self.clean, "performance", ("2026-10", "2026-11"), filters)
        self.assertEqual(r["delta"], 10157)

    def test_no_cost_data(self):
        self.assertEqual(classify("How much profit did we make?"), "unsupported")

    def test_invalid_model_output(self):
        for obj in [{"report":"unknown"}, {"report":"performance","sql":"SELECT 123"},
                    {"report":None}, {"report":["change"]}, "bad"]:
            raw = json.dumps({"done":True, "message":{"content":json.dumps(obj)}})
            with self.assertRaises(ModelError):
                decode(raw)

    def test_ollama_closed(self):
        with patch("sales_intent.http.client.HTTPConnection.request", side_effect=ConnectionRefusedError):
            with self.assertRaises(ModelError):
                classify(EXAMPLES_AI[0])


def live():
    print("Testing the local model", MODEL)
    ok = True
    for question, expected in zip(EXAMPLES_AI, ("performance", "orders_vs_revenue")):
        try:
            predicted = classify(question)
        except ModelError as exc:
            raise SystemExit(str(exc))
        print(question)
        print("  Suggested:", predicted, "| Expected:", expected)
        ok &= predicted == expected
    if not ok:
        raise SystemExit("The model chose a different report. Check the selection in Ask Sales.")
    print("PASS - both questions matched the expected reports.")


if __name__ == "__main__":
    if "--live" in sys.argv:
        live()
    else:
        unittest.main(verbosity=2)
