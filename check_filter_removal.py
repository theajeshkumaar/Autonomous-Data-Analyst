"""Run python check_filter_removal.py beside agent_scope.py with the original practice CSV.

Tests use the real calculation code. Local history and model calls are simulated.
No running Ollama server is required.
"""
import json
import unittest
from unittest.mock import patch

from agent_scope import ScopeChat, START
from data_cleaner import SOURCE

ALL_CITIES = "What about all cities?"
ALL_ELECTRONICS = "How was Electronics revenue in November?"


class RemovalTests(unittest.TestCase):
    def setUp(self):
        self.original = SOURCE.read_bytes()
        self.chat = ScopeChat()
        self.ask = self.chat.reply

    def tearDown(self):
        self.assertEqual(SOURCE.read_bytes(), self.original)

    def test_screenshot_sequence(self):
        self.ask("How was Office revenue in November?")
        self.ask("What about Electronics?")
        narrow = self.ask("What about Chennai?")
        self.assertIn("25,383", narrow.lines[1])
        self.assertEqual(self.ask("/last").reason, START)
        result = self.ask(ALL_CITIES)
        self.assertEqual(self.chat.resolved, ALL_ELECTRONICS)
        self.assertEqual(self.chat.last, ALL_ELECTRONICS)
        self.assertIn("October 2026 to November 2026", result.lines[0])
        self.assertIn("fell 64.18%", result.lines[1])
        self.assertIn("46,860", result.lines[1])

    def test_category_keeps_chennai(self):
        self.ask(START)
        result = self.ask("What about all categories?")
        self.assertIn("Chennai", result.lines[0])
        self.assertNotIn("Electronics", result.lines[0])
        self.assertIn("38,898", result.lines[1])

    def test_multiword_product_keeps_category_and_city(self):
        self.ask("How was Office revenue for Notebook set in Chennai in November?")
        result = self.ask("And all products?")
        self.assertEqual(result.action, "REPORT")
        self.assertEqual(self.ask("/filters").reason, "city=Chennai | category=Office | product=All")

    def test_category_removal_keeps_product(self):
        self.ask("How was Electronics revenue for Headphones in November?")
        self.ask("Remove the category filter")
        self.assertEqual(self.ask("/filters").reason, "city=All | category=All | product=Headphones")

    def test_removing_two_filters_in_order(self):
        self.ask(START)
        self.ask(ALL_CITIES)
        result = self.ask("all categories")
        self.assertIn("All sales", result.lines[0])
        self.assertIn("85,702", result.lines[1])
        self.assertEqual(self.chat.last, "How was revenue in November?")

    def test_remove_all_keeps_both_months(self):
        self.ask("Compare Office revenue in Chennai from September to November.")
        result = self.ask("Remove all filters")
        self.assertIn("All sales", result.lines[0])
        self.assertIn("September 2026 to November 2026", result.lines[0])
        self.assertIn("fell 8.34%", result.lines[1])

    def test_removing_twice_is_safe(self):
        self.ask(START)
        self.ask("Remove city")
        result = self.ask(ALL_CITIES)
        self.assertEqual(result.action, "UNCHANGED")
        self.assertEqual(self.chat.last, ALL_ELECTRONICS)

    def test_no_context_after_clear(self):
        self.ask(START)
        self.ask("/clear")
        self.assertEqual(self.ask(ALL_CITIES).action, "CLARIFY")
        self.assertFalse(self.chat.last)

    def test_pending_has_priority(self):
        self.ask(START)
        self.ask("How was Office revenue for Chennai?")
        self.assertEqual(self.ask(ALL_CITIES).action, "CLARIFY")
        self.assertEqual(self.chat.pending, "How was Office revenue?")
        self.assertEqual(self.chat.last, START)
        self.assertIn("21,731", self.ask("November").lines[1])

    def test_change_month_after_removal(self):
        self.ask(START)
        self.ask(ALL_CITIES)
        result = self.ask("What about October?")
        self.assertIn("rose 92.80%", result.lines[1])
        self.assertNotIn("Chennai", self.chat.last)

    def test_add_city_again(self):
        self.ask(START)
        self.ask(ALL_CITIES)
        result = self.ask("What about Chennai?")
        self.assertIn("25,383", result.lines[1])
        self.assertEqual(self.chat.last, START)

    def test_show_filters_preserves_measure(self):
        self.ask("How many Electronics orders in Chennai in November?")
        self.assertIn("city=Chennai", self.ask("/filters").reason)
        result = self.ask("HOW ABOUT ALL CITIES, PLEASE?")
        self.assertIn("orders", self.chat.last)
        self.assertIn("55 to 25", result.lines[2])
        self.assertIn("city=All", self.ask("/filters").reason)

    def test_no_partial_removal(self):
        self.ask(START)
        result = self.ask("What about all cities except Salem?")
        self.assertEqual(result.action, "CLARIFY")
        self.assertFalse(result.lines)
        self.assertEqual(self.chat.last, START)

    def test_invalid_data_stops(self):
        self.ask(START)
        with patch("agent_scope.check_data_quality", side_effect=ValueError("5 rows need review.")):
            result = self.ask(ALL_CITIES)
        self.assertEqual(result.action, "STOP")
        self.assertFalse(result.lines)
        self.assertEqual(self.chat.last, START)

    def test_keep_profit_guard(self):
        self.ask(START)
        self.assertEqual(self.ask("What about profit?").action, "MISSING DATA")
        self.assertEqual(self.ask(ALL_CITIES).action, "CLARIFY")

    def test_live_only_matches_updated_filters(self):
        self.ask(START)
        self.chat.live = True
        wide = dict(question=ALL_ELECTRONICS, months=("2026-10", "2026-11"),
                    filters={"category":"Electronics"}, intent="performance")
        narrow = dict(wide, question=START, filters={"category":"Electronics", "city":"Chennai"})
        with patch("agent_decision.read_history", return_value=[(1,narrow),(2,wide)]), \
             patch("agent_decision.rank_history", return_value=[(0.90,2,wide)]) as rank, \
             patch("sales_rag.http.client.HTTPConnection") as http:
            response = http.return_value.getresponse.return_value
            response.status = 200
            ids = json.dumps(dict(first="F1", second="F3"))
            response.read.return_value = json.dumps(dict(done=True, message=dict(content=ids))).encode()
            result = self.ask(ALL_CITIES)
            rank.assert_called_once_with(ALL_ELECTRONICS, [(2,wide)])
            http.return_value.request.assert_called_once()
            self.assertIn("46,860", result.lines[1])
            self.assertIn("Headphones", result.lines[-1])


if __name__ == "__main__":
    unittest.main(verbosity=2, buffer=True)
