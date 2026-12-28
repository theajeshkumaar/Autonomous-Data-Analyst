"""Run python check_revenue_investigation.py on the original practice CSV. Ollama is optional."""
import unittest
from unittest.mock import patch

from agent_investigate import EXAMPLE, InvestigationChat, group_orders, leader, trace_revenue
from agent_tools import check_data_quality
from data_cleaner import SOURCE

NOV = "Why did revenue decrease in November?"
OCT = "Why did revenue decrease in October?"
MONTHS = ("2026-10", "2026-11")


def output(result):
    return "\n".join(" ".join(line.split()) for line in result.lines).replace("\u2212", "-")


class InvestigationTests(unittest.TestCase):
    def setUp(self):
        self.original = SOURCE.read_bytes()
        self.chat = InvestigationChat()
        self.ask = self.chat.reply

    def tearDown(self):
        self.assertEqual(SOURCE.read_bytes(), self.original)

    def test_whole_business(self):
        result = self.ask(NOV)
        self.assertEqual(result.action, "REPORT")
        text = output(result)
        self.assertIn("44.43%", text)
        self.assertIn("68,525", text)
        self.assertIn("Category | Electronics -₹83,964 | Other categories +₹15,439", text)
        self.assertIn("Product | Headphones -₹76,965", text)
        self.assertIn("City | Coimbatore -₹44,778", text)
        self.assertIn("38 to 3 units", text)
        self.assertIn("category=All", self.ask("/filters").reason)

    def test_overlap_from_screenshot(self):
        for turn in EXAMPLE[:3]:
            result = self.ask(turn)
        text = output(result)
        self.assertIn("16 to 0 units", text)
        for row in ("Headphones in Coimbatore -₹35,184", "Headphones in other cities -₹41,781",
                    "Other products in Coimbatore -₹9,594", "Other products in other cities +₹2,595",
                    "Electronics total -₹83,964"):
            self.assertIn(row, text)

    def test_false_premise_skips_breakdowns(self):
        with patch("agent_investigate.product_changes") as products, \
             patch("agent_investigate.group_orders") as city:
            result = self.ask(OCT)
            self.assertIn("rose 64.95%", output(result))
            self.assertIn("No decline", output(result))
            other = self.ask("Why did revenue increase in November?")
            self.assertIn("No increase", output(other))
            products.assert_not_called()
            city.assert_not_called()

    def test_growth_follows_gains(self):
        result = self.ask("Why did revenue increase in October?")
        self.assertIn("Category | Electronics +₹62,970", output(result))
        self.assertIn("Product | Headphones +₹48,378", output(result))

    def test_office_follows_a_different_product_and_city(self):
        self.ask("Show all metrics for Office in November")
        text = output(self.ask("Investigate"))
        self.assertIn("Product | Notebook set +₹6,368", text)
        self.assertIn("City | Chennai +₹6,183", text)
        self.assertNotIn("Headphones", text)
        self.assertIn("units sold", self.chat.last)

    def test_existing_city_is_never_overwritten(self):
        self.ask("Show Electronics revenue for Chennai in November?")
        with patch("agent_investigate.group_orders") as city:
            text = output(self.ask("Why did it fall?"))
            city.assert_not_called()
        self.assertIn("24,087", text)
        self.assertNotIn("Coimbatore", text)
        self.assertIn("Chennai", self.ask("/filters").reason)

    def test_single_product_uses_one_city_check(self):
        with patch("agent_investigate.group_orders", wraps=group_orders) as city:
            text = output(self.ask("Investigate Headphones revenue in November"))
            city.assert_called_once()
        self.assertIn("City | Coimbatore -₹35,184", text)
        self.assertNotIn("Overlap", text)

    def test_clarify_then_finish(self):
        self.assertEqual(self.ask("Why did revenue decrease?").action, "CLARIFY")
        self.assertTrue(self.chat.pending)
        self.assertIn("Headphones", output(self.ask("November")))
        self.assertFalse(self.chat.pending)
        self.assertIn("64.95%", output(self.ask("What about October?")))

    def test_guardrails_and_clear(self):
        self.assertEqual(self.ask("Investigate").action, "CLARIFY")
        self.ask("Show orders in November")
        self.assertEqual(self.ask("Why?").action, "CLARIFY")
        self.assertEqual(self.ask("Investigate profit in November").action, "MISSING DATA")
        self.assertEqual(self.ask("Predict sales next month").action, "UNSUPPORTED")
        self.assertEqual(self.ask("Investigate revenue in Mumbai in November").action, "CLARIFY")
        self.ask(NOV)
        self.ask("/clear")
        self.assertEqual(self.ask("Investigate").action, "CLARIFY")

    def test_no_movement(self):
        data = check_data_quality().copy()
        data["unit_price"] = 0
        with patch("agent_investigate.group_orders") as city:
            lines = trace_revenue(data, MONTHS, {})
            city.assert_not_called()
        self.assertIn("No net change", lines[-1])

    def test_no_completed_orders_in_one_month(self):
        lines = trace_revenue(check_data_quality(), MONTHS,
                              {"city": "Coimbatore", "product": "Headphones"})
        self.assertIn("16 to 0 units", " ".join(lines))
        self.assertIn("needs sales in both months", " ".join(lines))

    def test_tie_is_visible(self):
        key, note = leader({"B": -20, "A": -20, "C": 15}, -25)
        self.assertEqual(key, "A")
        self.assertIn("tied with B", note)

    def test_quality_failure_stops(self):
        with patch("agent_investigate.check_data_quality", side_effect=ValueError("5 bad rows")):
            result = self.ask(NOV)
        self.assertEqual(result.action, "STOP")
        self.assertFalse(result.lines)

    def test_inconsistent_overlap_stops(self):
        def changed(clean, months, filters, field):
            groups, overall = group_orders(clean, months, filters, field)
            if "product" in filters:
                a, b = groups["Coimbatore"]
                groups["Coimbatore"] = (a._replace(revenue=a.revenue - 100), b)
            return groups, overall
        with patch("agent_investigate.group_orders", side_effect=changed):
            result = self.ask(NOV)
        self.assertEqual(result.action, "STOP")
        self.assertIn("four parts", result.reason)
        self.assertFalse(result.lines)

    def test_offline_in_live_mode(self):
        self.chat.live = True
        with patch("http.client.HTTPConnection") as http:
            for turn in EXAMPLE:
                self.assertEqual(self.ask(turn).action, "REPORT")
            http.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2, buffer=True)
