"""Run python check_sales_breakdown.py beside agent_breakdown.py, using the practice CSV."""
import unittest
from unittest.mock import patch

import pandas as pd

from agent_breakdown import BreakdownChat, EXAMPLE, Totals, group_orders, render_table
from agent_tools import check_data_quality
from data_cleaner import SOURCE

MONTHS = ("2026-10", "2026-11")


def body(result):
    return "\n".join(" ".join(line.split()) for line in result.lines)


class BreakdownTests(unittest.TestCase):
    def setUp(self):
        self.before = SOURCE.read_bytes()
        self.chat = BreakdownChat()
        self.ask = self.chat.reply

    def tearDown(self):
        self.assertEqual(self.before, SOURCE.read_bytes())

    def test_category_changes(self):
        self.ask(EXAMPLE[0])
        result = self.ask(EXAMPLE[1])
        self.assertEqual(result.action, "REPORT")
        for row in ["Electronics 1,30,824 46,860 -83,964", "Office 11,574 21,731 +10,157",
                    "Home 11,829 17,111 +5,282", "Overall 1,54,227 85,702 -68,525 -44.43%"]:
            self.assertIn(row, body(result))

    def test_product_drill_down(self):
        for text in EXAMPLE:
            result = self.ask(text)
        self.assertIn("Headphones 83,562 6,597 -76,965", body(result))
        self.assertIn("Overall 1,30,824 46,860 -83,964", body(result))
        self.assertNotIn("Notebook", body(result))
        self.assertIn("category=Electronics", self.ask("/filters").reason)

    def test_city_breakdown(self):
        result = self.ask("Show revenue and orders by city for Office in November")
        self.assertIn("Chennai 1,795 7,978 +6,183", body(result))
        self.assertIn("Overall 17 47 +30", body(result))
        self.assertNotIn("Units sold", body(result))

    def test_one_report_for_all_four_metrics(self):
        self.chat.live = True
        with patch("http.client.HTTPConnection") as http, \
             patch("agent_breakdown.group_orders", wraps=group_orders) as grouping:
            self.ask("Show all metrics in November")
            result = self.ask("By category")
            grouping.assert_called_once()
            http.assert_not_called()
        self.assertIn("Overall 1,752.58 824.06 -928.52", body(result))
        self.assertIn("Overall 123 148 +25", body(result))
        self.assertIn("Office 680.82 462.36", body(result))
        self.assertEqual(body(result).count("Overall "), 5)

    def test_change_view_keeps_scope(self):
        self.ask("Show revenue for Chennai in November")
        before = self.chat.last
        self.assertIn("Electronics 49,470 25,383", body(self.ask("By category?")))
        self.assertIn("Overall 53,359 38,898", body(self.ask("By product")))
        self.assertEqual(self.chat.last, before)
        self.ask("What about October?")
        result = self.ask("Break it down by category")
        self.assertIn("Overall 34,115 53,359", body(result))

    def test_two_explicit_months(self):
        self.ask("Show revenue and completed orders for September and November.")
        result = self.ask("Group by category.")
        self.assertIn("Overall 93,497 85,702", body(result))
        self.assertIn("Overall 70 104 +34", body(result))

    def test_metric_switching_preserves_breakdown(self):
        self.ask("Show revenue by category in November")
        self.ask("What about Office?")
        self.ask("What about average order value?")
        result = self.ask("By city")
        self.assertIn("Overall 680.82 462.36", body(result))
        self.ask("What about all categories?")
        self.assertIn("Overall 1,752.58 824.06", body(self.ask("By city")))

    def test_ambiguous_request_and_reset(self):
        self.assertEqual(self.ask("By category?").action, "CLARIFY")
        self.ask(EXAMPLE[0])
        self.assertEqual(self.ask("By country").action, "CLARIFY")
        self.assertEqual(self.ask("Show revenue by city for Mumbai in November").action, "CLARIFY")
        self.ask("/clear")
        self.assertEqual(self.ask("By category").action, "CLARIFY")

    def test_no_old_report_while_waiting(self):
        self.ask("Show revenue in October")
        self.ask("Show Office orders")
        self.assertEqual(self.ask("By category").action, "CLARIFY")
        self.assertTrue(self.chat.pending)
        self.ask("November")
        self.assertIn("Overall 17 47 +30", body(self.ask("By city")))

    def test_profit_guard(self):
        self.ask(EXAMPLE[0])
        result = self.ask("Show profit by category in November")
        self.assertEqual(result.action, "MISSING DATA")
        self.assertFalse(result.lines)
        self.assertEqual(self.ask("By product").action, "CLARIFY")

    def test_zero_orders_and_empty_baseline(self):
        clean = check_data_quality().copy()
        clean.loc[(clean.category == "Office") & clean.order_date.str.startswith("2026-10"),
                  "status"] = "Cancelled"
        groups, totals = group_orders(clean, MONTHS, {}, "category")
        self.assertEqual(groups["Office"][0], Totals(0, 0, 0))
        for metric in ["revenue", "average order value"]:
            rows = render_table(groups, totals, "category", metric, MONTHS)
            line = next(row for row in rows if row.startswith("Office"))
            self.assertTrue(line.endswith("N/A"))
            if metric == "average order value":
                self.assertEqual(line.count("N/A"), 3)

    def test_bad_data_never_returns_a_table(self):
        self.ask(EXAMPLE[0])
        with patch("agent_breakdown.check_data_quality", side_effect=ValueError("5 rows need review")):
            result = self.ask("By product")
        self.assertEqual(result.action, "STOP")
        self.assertFalse(result.lines)

    def test_groups_reconcile(self):
        clean = check_data_quality()
        for key in ("city", "category", "product"):
            groups, totals = group_orders(clean, MONTHS, {}, key)
            self.assertEqual(totals, [Totals(88, 123, 154227), Totals(104, 148, 85702)])
            self.assertEqual(sum(pair[1].revenue - pair[0].revenue for pair in groups.values()), -68525)

    def test_allowed_fields_only(self):
        clean = check_data_quality()
        for field in ["country", "price", "status", "order_id"]:
            with self.assertRaises(ValueError):
                group_orders(clean, MONTHS, {}, field)
        with self.assertRaises(ValueError):
            group_orders(clean, MONTHS, {"unknown": "Office"}, "city")

    def test_sql_disagreement_stops_report(self):
        self.ask(EXAMPLE[0])
        original = pd.DataFrame.to_sql

        def changed_prices(frame, *args, **kwargs):
            # Alter only the copy entering the temporary SQL database.
            copy = frame.assign(unit_price=frame.unit_price + 1)
            return original(copy, *args, **kwargs)

        with patch.object(pd.DataFrame, "to_sql", changed_prices):
            result = self.ask("By category")
        self.assertEqual(result.action, "STOP")
        self.assertIn("disagree", result.reason)
        self.assertFalse(result.lines)


if __name__ == "__main__":
    unittest.main(verbosity=2, buffer=True)
