"""Run python check_recommendations.py with the practice CSV. No Ollama required."""
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from agent_recommend import RecommendationChat, recommend, save_report, group_orders
from agent_tools import check_data_quality
from data_cleaner import SOURCE

NOV = "Recommendations for November"
MONTHS = ("2026-10", "2026-11")


class RecommendationTests(unittest.TestCase):
    def setUp(self):
        self.original = SOURCE.read_bytes()
        self.chat = RecommendationChat()
        self.ask = self.chat.reply

    def tearDown(self):
        self.assertEqual(self.original, SOURCE.read_bytes())

    def test_november(self):
        self.assertEqual(self.ask(NOV).action, "REPORT")
        brief = self.chat.brief
        self.assertEqual(brief.totals, (154227, 85702))
        self.assertEqual(brief.title, "Revenue fell 44.43%")
        data = " ".join(brief.evidence)
        for term in ["38 to 3", "16 to 0", "35,184", "76,965", "Coimbatore, Madurai and Salem",
                     "88 to 104", "824.06", "2,199"]:
            self.assertIn(term, data)
        self.assertIn("inventory", brief.checks[1])
        self.assertIn("do not prove", brief.limit)
        self.assertEqual(len(brief.checks), 3)

    def test_context_from_investigation(self):
        self.ask("Why did Electronics revenue decrease for Chennai in November?")
        self.assertEqual(self.ask("What should we do next?").action, "REPORT")
        result = self.chat.brief
        self.assertIn("Chennai", result.scope)
        self.assertIn("Electronics", result.scope)
        self.assertEqual(result.totals, (49470, 25383))
        self.assertNotIn("Coimbatore", str(result))
        self.assertNotIn("fell to zero", str(result))

    def test_different_leading_product(self):
        self.ask("Recommendations for Office in November")
        result = self.chat.brief
        self.assertIn("Notebook set", str(result))
        self.assertNotIn("Headphones", str(result))
        self.assertIn("87.76%", result.title)

    def test_growth_is_different(self):
        self.ask(NOV)
        self.ask("What about October?")
        self.assertEqual(self.chat.brief.title, "Revenue rose 64.95%")
        self.assertIn("campaign", str(self.chat.brief.checks))
        self.assertNotIn("stockout", self.chat.brief.limit)

    def test_pending_and_clear(self):
        self.assertEqual(self.ask("Recommendations for Electronics").action, "CLARIFY")
        self.assertEqual(self.ask("November").action, "REPORT")
        self.assertEqual(self.chat.brief.totals, (130824, 46860))
        self.ask("/clear")
        self.assertEqual(self.ask("Recommend").action, "CLARIFY")
        self.assertIsNone(self.chat.brief)
        self.assertEqual(self.ask("/save").action, "CLARIFY")

    def test_missing_costs_and_unsupported_dates(self):
        self.ask(NOV)
        self.assertEqual(self.ask("Recommendations for profit in November").action, "MISSING DATA")
        self.assertIsNone(self.chat.brief)
        self.assertEqual(self.ask("Recommendations for next year").action, "UNSUPPORTED")

    def test_unrecognised_filters(self):
        for question in ("Recommendations for Mumbai in November",
                         "Recommendations for Chennai and Coimbatore in November"):
            self.assertEqual(self.ask(question).action, "CLARIFY")
            self.assertIsNone(self.chat.brief)

    def test_no_stale_report_after_data_failure(self):
        self.ask(NOV)
        with patch("agent_recommend.check_data_quality", side_effect=ValueError("Invalid rows")):
            self.assertEqual(self.ask("Recommend").action, "STOP")
            self.assertIsNone(self.chat.brief)

    def test_no_change(self):
        clean = check_data_quality().copy()
        clean["unit_price"] = 0
        result = recommend(clean, MONTHS, {})
        self.assertIn("flat", result.title)
        self.assertEqual(len(result.checks), 1)
        self.assertNotIn("stock", result.limit)

    def test_zero_completed_orders(self):
        self.ask("Recommendations for Headphones in Coimbatore in November")
        self.assertEqual(self.chat.brief.totals, (35184, 0))
        self.assertNotIn("Average order value", str(self.chat.brief.evidence))
        self.assertNotIn("Madurai", str(self.chat.brief))

    def test_inconsistent_evidence(self):
        def inconsistent(*args):
            cities, totals = group_orders(*args)
            totals[1] = totals[1]._replace(units=99999)
            return cities, totals
        with patch("agent_recommend.group_orders", side_effect=inconsistent):
            self.assertEqual(self.ask(NOV).action, "STOP")
        self.assertIsNone(self.chat.brief)

    def test_report_is_local_and_escaped(self):
        self.ask(NOV)
        with TemporaryDirectory() as directory:
            copy = replace(self.chat.brief, scope="<b>sample</b>")
            one = save_report(copy, directory)
            html = one.read_text(encoding="utf-8")
            self.assertIn("&lt;b&gt;sample&lt;/b&gt;", html)
            self.assertIn("85,702", html)
            self.assertIn("What to check next", html)
            self.assertNotIn("<script", html)
            self.assertNotIn("https:", html)
            self.assertEqual(len(list(Path(directory).glob("*.html"))), 1)

    def test_live_recommendations_stay_offline(self):
        self.chat.live = True
        with patch("http.client.HTTPConnection") as http:
            self.ask("Show revenue in November")
            self.assertEqual(self.ask("Recommend").action, "REPORT")
            http.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2, buffer=True)
