"""Compare multiple sales metrics offline. Use the original practice CSV and run python check_metric_comparison.py."""
import unittest
from unittest.mock import patch

from agent_compare import ALL, EXAMPLE, CompareChat, compare_metrics, read_list, run_review
from agent_tools import check_data_quality
from data_cleaner import SOURCE


def values(result):
    """Turn the printed comparison rows into a dictionary for easy checks."""
    rows = {}
    for line in result.lines[2:]:
        if "|" in line:
            metric, earlier, later, change = (part.strip() for part in line.split("|"))
            rows[metric.lower()] = (earlier, later, change)
    return rows


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.data = SOURCE.read_bytes()
        self.chat = CompareChat()
        self.ask = self.chat.reply

    def tearDown(self):
        self.assertEqual(SOURCE.read_bytes(), self.data)

    def test_office_follow_up(self):
        self.ask(EXAMPLE[0])
        result = self.ask(EXAMPLE[1])
        self.assertEqual(result.action, "REPORT")
        self.assertIn("Office", result.lines[0])
        self.assertIn("November 2026", result.lines[1])
        rows = values(result)
        self.assertEqual(list(rows), ["completed orders", "units sold", "average order value"])
        self.assertEqual(rows["completed orders"], ("17", "47", "rose 176.47%"))
        self.assertEqual(rows["units sold"], ("26", "69", "rose 165.38%"))
        self.assertEqual(rows["average order value"], ("INR 680.82", "INR 462.36", "fell 32.09%"))
        self.assertIn("INR 21,731 / 47 completed orders", result.lines[-1])

    def test_remove_only_category(self):
        for text in EXAMPLE:
            result = self.ask(text)
        self.assertIn("All sales", result.lines[0])
        self.assertEqual([row[1] for row in values(result).values()], ["104", "148", "INR 824.06"])
        self.assertIn("November", self.ask("/last").reason)

    def test_all_four_one_comparison_no_model(self):
        self.chat.live = True
        with patch("agent_compare.run_review", wraps=run_review) as run, \
                patch("http.client.HTTPConnection") as http:
            result = self.ask("Show all metrics for Office in November.")
            run.assert_called_once()
            http.assert_not_called()
        self.assertEqual(tuple(values(result)), ALL)
        self.assertEqual(values(result)["revenue"], ("INR 11,574", "INR 21,731", "rose 87.76%"))

    def test_chennai_category_and_month(self):
        self.ask("Show revenue and units in Electronics for Chennai in November.")
        result = self.ask("What about completed orders and AOV?")
        self.assertEqual(values(result)["completed orders"][1], "11")
        self.assertEqual(values(result)["average order value"][1], "INR 2,307.55")
        self.assertIn("city=Chennai", self.ask("/filters").reason)
        result = self.ask("What about October?")
        self.assertEqual(values(result)["completed orders"][1], "22")
        self.assertIn("October 2026", result.lines[1])
        self.assertEqual(values(result)["average order value"][1], "INR 2,248.64")

    def test_explicit_period_preserved(self):
        self.ask("Show sales and orders for September and November.")
        result = self.ask("What about all metrics?")
        self.assertIn("September 2026", result.lines[1])
        self.assertEqual(values(result)["units sold"][:2], ("103", "148"))

    def test_short_filter_changes(self):
        self.ask("Show all metrics for Office in November.")
        self.ask("What about Electronics?")
        self.assertEqual(values(self.ask("What about Chennai?"))["revenue"][1], "INR 25,383")
        result = self.ask("What about orders and units for all cities?")
        self.assertEqual(values(result)["completed orders"][1], "25")
        self.assertEqual(values(result)["units sold"][1], "40")

    def test_list_back_to_single(self):
        self.ask("Show units and AOV for Headphones in November.")
        result = self.ask("What about units sold?")
        self.assertIn("Headphones", result.lines[0])
        self.assertTrue(result.lines[1].endswith(" | 3"))

    def test_pending_month(self):
        self.assertEqual(self.ask("Show Office orders and units.").action, "CLARIFY")
        self.assertIn("Office", self.ask("/pending").reason)
        self.assertEqual(values(self.ask("November"))["units sold"][1], "69")
        self.assertFalse(self.chat.pending)

    def test_clear_forgets_scope(self):
        self.ask("Show all metrics for Office in November.")
        self.ask("/clear")
        self.assertEqual(self.ask("What about orders and AOV?").action, "CLARIFY")
        self.assertFalse(self.chat.last)
        self.assertNotIn("Office", self.chat.pending)

    def test_bad_filter_does_not_widen_report(self):
        self.ask(EXAMPLE[0])
        last = self.chat.last
        for question in ("What about revenue and orders in Mumbai?",
                         "Show Office orders and Electronics units in November.",
                         "Show revenue and orders for Office Headphones in November.",
                         "Show revenue and orders for Office and Home in November."):
            with self.subTest(question=question):
                result = self.ask(question)
                self.assertEqual(result.action, "CLARIFY")
                self.assertFalse(result.lines)
                self.assertEqual(self.chat.last, last)

    def test_aliases_and_order(self):
        names, _, _ = read_list("AOV, orders, completed orders, and units sold")
        self.assertEqual(names, ("average order value", "completed orders", "units sold"))
        self.assertEqual(self.ask("What about orders and completed orders?").action, "CLARIFY")

    def test_unsupported_costs_and_forecasts(self):
        self.ask(EXAMPLE[0])
        result = self.ask("What about revenue, units and profit?")
        self.assertEqual(result.action, "MISSING DATA")
        self.assertFalse(result.lines)
        self.assertEqual(self.ask("Predict revenue and orders next month.").action, "UNSUPPORTED")

    def test_no_division_by_zero(self):
        clean = check_data_quality().copy()
        clean.loc[clean.order_date.str.startswith("2026-11"), "status"] = "Cancelled"
        result = compare_metrics(clean, ALL, ("2026-10", "2026-11"), {})
        rows = values(result)
        self.assertEqual(rows["completed orders"][1], "0")
        self.assertEqual(rows["average order value"][1:], ("N/A", "N/A"))
        self.assertIn("no completed orders", result.lines[-1])

    def test_fresh_quality_check(self):
        self.ask(EXAMPLE[0])
        with patch("agent_compare.check_data_quality", side_effect=ValueError("Bad data")):
            result = self.ask(EXAMPLE[1])
        self.assertEqual(result.action, "STOP")
        self.assertFalse(result.lines)

    def test_new_question_resets_filters(self):
        self.ask(EXAMPLE[0])
        result = self.ask("How were revenue and orders in November?")
        self.assertIn("All sales", result.lines[0])
        self.assertEqual(values(result)["revenue"][1], "INR 85,702")


if __name__ == "__main__":
    unittest.main(verbosity=2, buffer=True)
