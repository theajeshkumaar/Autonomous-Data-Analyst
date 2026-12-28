"""Run python check_metric_switching.py with the original practice CSV. No Ollama needed."""
import unittest
from unittest.mock import patch

from agent_metrics import MetricChat, summary
from agent_tools import check_data_quality
from data_cleaner import SOURCE

START = "How was revenue in November?"
NARROW = "How was Electronics revenue for Chennai in November?"
ORDERS = "What about completed orders?"
AVERAGE = "What about average order value?"
UNITS = "What about units sold?"


class MetricTests(unittest.TestCase):
    def setUp(self):
        self.csv = SOURCE.read_bytes()
        self.chat = MetricChat()
        self.ask = self.chat.reply

    def tearDown(self):
        self.assertEqual(self.csv, SOURCE.read_bytes())

    def test_november_conversation(self):
        for question, expected in ((START, "85,702"), (ORDERS, "104"),
                                   (AVERAGE, "824.06"), (UNITS, "148")):
            result = self.ask(question)
            self.assertEqual(result.action, "REPORT")
            self.assertIn("November 2026", result.lines[1])
            self.assertTrue(result.lines[1].endswith(expected))
            self.assertFalse(self.chat.pending)
        self.assertIn("units sold", self.ask("/last").reason)

    def test_average_uses_orders(self):
        self.ask(START)
        result = self.ask(AVERAGE)
        self.assertIn("1,752.58", result.lines[2])
        self.assertIn("fell 52.98%", result.lines[2])
        self.assertIn("85,702 / 104 completed orders", result.lines[3])

    def test_switch_from_business_review(self):
        self.ask("How was business in November?")
        result = self.ask(ORDERS)
        self.assertIn("104", result.lines[1])
        self.assertIn("rose 18.18%", result.lines[2])

    def test_chennai_electronics(self):
        self.ask(NARROW)
        result = self.ask(ORDERS)
        self.assertIn("Chennai", result.lines[0])
        self.assertIn("Electronics", result.lines[0])
        self.assertTrue(result.lines[1].endswith(" | 11"))
        self.assertIn("2,307.55", self.ask(AVERAGE).lines[1])
        self.assertTrue(self.ask(UNITS).lines[1].endswith(" | 17"))

    def test_month_change_after_switch(self):
        self.ask(START)
        self.ask(ORDERS)
        result = self.ask("What about October?")
        self.assertIn("Completed orders in October 2026 | 88", result.lines[1])
        self.assertIn("1,752.58", self.ask("AOV").lines[1])

    def test_override_date_only(self):
        self.ask(NARROW)
        result = self.ask("What about AOV in October?")
        self.assertIn("October 2026", result.lines[1])
        self.assertIn("2,248.64", result.lines[1])

    def test_preserve_two_months(self):
        self.ask("Compare revenue from September to November.")
        result = self.ask(UNITS)
        self.assertIn("September 2026 (103)", result.lines[2])
        self.assertIn("November 2026 | 148", result.lines[1])

    def test_restore_filter_switching(self):
        self.ask(NARROW)
        self.ask(ORDERS)
        result = self.ask("What about all cities?")
        self.assertIn("Electronics", result.lines[0])
        self.assertTrue(result.lines[1].endswith(" | 25"))
        self.assertTrue(self.ask("What about Office?").lines[1].endswith(" | 47"))
        self.assertTrue(self.ask("All categories").lines[1].endswith(" | 104"))

    def test_product_filter(self):
        self.ask("How was Headphones revenue in November?")
        result = self.ask(UNITS)
        self.assertIn("Headphones", result.lines[0])
        self.assertTrue(result.lines[1].endswith(" | 3"))

    def test_no_date_after_clear(self):
        self.ask(START)
        self.ask("/clear")
        self.assertEqual(self.ask(ORDERS).action, "CLARIFY")
        self.assertIn("completed orders", self.chat.pending)
        self.assertTrue(self.ask("November").lines[1].endswith(" | 104"))

    def test_pending_before_last(self):
        self.ask(START)
        self.ask("How was Office revenue?")
        self.assertEqual(self.ask(ORDERS).action, "CLARIFY")
        self.assertEqual(self.chat.last, START)
        self.assertTrue(self.ask("November").lines[1].endswith(" | 47"))

    def test_wrong_city_and_ambiguous_metric(self):
        self.ask(NARROW)
        for text in ["What about orders in Mumbai?", "What about orders and units sold?"]:
            self.assertEqual(self.ask(text).action, "CLARIFY")
            self.assertEqual(self.chat.last, NARROW)

    def test_profit_remains_blocked(self):
        self.ask(START)
        self.assertEqual(self.ask("What about profit?").action, "MISSING DATA")
        self.assertEqual(self.ask(AVERAGE).action, "CLARIFY")

    def test_new_validation_on_each_turn(self):
        self.ask(START)
        with patch("agent_metrics.check_data_quality", side_effect=lambda: check_data_quality(test_errors=True)):
            result = self.ask(ORDERS)
        self.assertEqual(result.action, "STOP")
        self.assertFalse(result.lines)
        self.assertEqual(self.chat.last, START)

    def test_no_average_when_zero_orders(self):
        clean = check_data_quality().copy()
        clean.loc[clean.order_date.str.startswith("2026-11"), "status"] = "Cancelled"
        result = summary(clean, "average order value", ("2026-10", "2026-11"), {})
        self.assertIn("N/A", result.lines[1])
        self.assertNotIn("%", result.lines[2])

    def test_simple_metrics_use_no_model_calls(self):
        self.chat.live = True
        with patch("agent_decision.read_history") as history, patch("http.client.HTTPConnection") as http:
            self.ask(START)
            self.assertTrue(self.ask(ORDERS).lines[1].endswith(" | 104"))
            history.assert_not_called()
            http.assert_not_called()
            history.return_value = []
            review = self.ask("How was business in November?")
            history.assert_called_once()
            self.assertIn("44.43%", review.lines[1])


if __name__ == "__main__":
    unittest.main(verbosity=2, buffer=True)
