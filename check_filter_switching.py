"""Run python check_filter_switching.py using the original practice CSV.

The tests use real SQL and Pandas. Simulated memory and Ollama replies check
the optional live path without making any network requests.
"""
import json
import unittest
from unittest.mock import patch

from agent_filters import FilterChat
from data_cleaner import SOURCE

START = "How was Office revenue in October?"
SWITCH = "What about Electronics?"
RESULT = "How was Electronics revenue in October?"


class FilterTests(unittest.TestCase):
    def setUp(self):
        self.before = SOURCE.read_bytes()
        self.chat = FilterChat()
        self.ask = self.chat.reply

    def tearDown(self):
        self.assertEqual(SOURCE.read_bytes(), self.before)

    def test_exact_conversation(self):
        self.assertIn("rose 87.76%", self.ask("How was Office revenue in November?").lines[1])
        self.assertIn("fell 10.73%", self.ask("What about October?").lines[1])
        report = self.ask(SWITCH)
        self.assertEqual(self.chat.resolved, RESULT)
        self.assertEqual(report.action, "REPORT")
        self.assertIn("September 2026 to October 2026", report.lines[0])
        self.assertIn("rose 92.80%", report.lines[1])
        self.assertIn("1,30,824", report.lines[1])
        self.assertEqual(self.ask("/last").reason, RESULT)

    def test_add_then_change_city(self):
        self.ask(RESULT)
        self.assertIn("49,470", self.ask("What about Chennai?").lines[1])
        result = self.ask("And Coimbatore?")
        self.assertIn("Coimbatore", result.lines[0])
        self.assertNotIn("Chennai", result.lines[0])
        self.assertIn("Electronics", result.lines[0])
        self.assertIn("50,073", result.lines[1])

    def test_category_switch_keeps_city_and_orders(self):
        self.ask("How many Office orders in Chennai in October?")
        result = self.ask("How about ELECTRONICS?")
        self.assertIn("orders", self.chat.last)
        self.assertIn("Chennai", self.chat.last)
        self.assertIn("14 to 22", result.lines[2])

    def test_follow_with_month(self):
        self.ask(START)
        self.ask(SWITCH)
        result = self.ask("And November?")
        self.assertIn("Electronics", result.lines[0])
        self.assertIn("fell 64.18%", result.lines[1])

    def test_multiple_fields(self):
        self.ask(START)
        result = self.ask("What about Electronics in Chennai in November?")
        self.assertIn("Chennai", result.lines[0])
        self.assertIn("Electronics", result.lines[0])
        self.assertIn("November 2026", result.lines[0])
        self.assertIn("25,383", result.lines[1])

    def test_two_months_stay(self):
        self.ask("Compare Office revenue from September to November.")
        result = self.ask(SWITCH)
        self.assertIn("September 2026 to November 2026", result.lines[0])
        self.assertIn("Electronics", result.lines[0])

    def test_multiword_product(self):
        self.ask(START)
        self.assertIn("Notebook set", self.ask("What about notebook set?").lines[0])
        result = self.ask("Switch to Laptop stand")
        self.assertNotIn("Notebook set", result.lines[0])
        self.assertIn("Laptop stand", result.lines[0])

    def test_conflicting_product_is_not_silently_removed(self):
        self.ask("How was Office revenue for Notebook set in October?")
        result = self.ask(SWITCH)
        self.assertEqual(result.action, "CLARIFY")
        self.assertFalse(result.lines)
        self.assertIn("Notebook set", self.chat.last)
        result = self.ask("What about Electronics and Headphones?")
        self.assertIn("48,378", result.lines[1])

    def test_bad_names_never_widen_the_report(self):
        self.ask(START)
        for text in ("What about Mumbai?", "What about Electronics and Home?",
                     "And Electronics in Mumbai?", "How about Chennai and Salem?"):
            with self.subTest(text=text):
                result = self.ask(text)
                self.assertEqual(result.action, "CLARIFY")
                self.assertFalse(result.lines)
                self.assertEqual(self.chat.last, START)
        self.assertEqual(self.ask(SWITCH).action, "REPORT")

    def test_pending_beats_last(self):
        self.ask("How was business in Chennai in October?")
        self.ask("How was Office revenue?")
        self.assertEqual(self.ask(SWITCH).action, "CLARIFY")
        self.assertIn("Electronics", self.chat.pending)
        self.assertIn("Chennai", self.chat.last)
        result = self.ask("October")
        self.assertIn("1,30,824", result.lines[1])
        self.assertNotIn("Chennai", result.lines[0])

    def test_clear_and_new_session(self):
        self.ask(START)
        self.assertEqual(FilterChat().reply(SWITCH).action, "CLARIFY")
        self.ask("/clear")
        self.assertEqual(self.ask(SWITCH).action, "CLARIFY")

    def test_profit_guard_remains_active(self):
        self.ask(START)
        self.assertEqual(self.ask("What about profit?").action, "MISSING DATA")
        self.assertEqual(self.ask(SWITCH).action, "CLARIFY")

    def test_invalid_data_stops_before_analysis(self):
        self.ask(START)
        with patch("agent_filters.check_data_quality", side_effect=ValueError("Rows need review.")):
            result = self.ask(SWITCH)
        self.assertEqual(result.action, "STOP")
        self.assertFalse(result.lines)
        self.assertEqual(self.chat.last, START)

    def test_no_matching_memory_runs_python_only(self):
        self.ask(START)
        self.chat.live = True
        old = dict(question=START, months=("2026-09", "2026-10"),
                   intent="performance", filters={"category": "Office"})
        with patch("agent_decision.read_history", return_value=[(1, old)]), \
             patch("agent_decision.rank_history") as rank, \
             patch("sales_rag.http.client.HTTPConnection") as http:
            result = self.ask(SWITCH)
            rank.assert_not_called()
            http.assert_not_called()
            self.assertIn("92.80%", result.lines[1])

    def test_matching_memory_sends_resolved_question(self):
        self.ask(START)
        self.chat.live = True
        saved = dict(question=RESULT, months=("2026-09", "2026-10"),
                     intent="performance", filters={"category": "Electronics"})
        with patch("agent_decision.read_history", return_value=[(2, saved)]), \
             patch("agent_decision.rank_history", return_value=[(0.9, 2, saved)]) as rank, \
             patch("sales_rag.http.client.HTTPConnection") as http:
            response = http.return_value.getresponse.return_value
            response.status = 200
            ids = json.dumps(dict(first="F1", second="F3"))
            response.read.return_value = json.dumps(dict(done=True, message=dict(content=ids))).encode()
            result = self.ask(SWITCH)
            self.assertEqual(rank.call_args.args[0], RESULT)
            http.return_value.request.assert_called_once()
            self.assertIn("Headphones", result.lines[-1])
            self.assertIn("48,378", result.lines[-1])


if __name__ == "__main__":
    unittest.main(verbosity=2, buffer=True)
