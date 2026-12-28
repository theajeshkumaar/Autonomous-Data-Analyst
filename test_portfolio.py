"""End-to-end checks for the data, hold policy and shareable practice report."""
import csv
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import agent_pricing as agent
import backtest_discount as backtest
from pages import Pricing_Review as view
from agent_tools import check_data_quality
from compare_discounts import compare
from discount_policy import recommend
from main import analyse

ROOT = Path(__file__).resolve().parent


def payload(html):
    start = '<script id="model" type="application/json">'
    return json.loads(html.split(start, 1)[1].split('</script>', 1)[0])


class Portfolio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = view.build(35690)
        cls.scenarios = {s['limit']: s for s in cls.data['scenarios']}
        cls.demo = (ROOT / 'demo' / 'Pricing_Review.html').read_text(encoding='utf-8')

    def test_source_ledger(self):
        rows = list(csv.DictReader(io.StringIO(agent.inputs()[0].decode("utf-8-sig"))))
        completed = [r for r in rows if r["status"] == "Completed"]
        self.assertEqual((len(rows), len(completed)), (300, 262))
        self.assertEqual(sum(int(r['quantity']) * int(r['unit_price']) for r in completed), 333426)

    def test_product_bridge(self):
        summary, products = analyse(check_data_quality(), months=("2026-10", "2026-11"))
        phones = products.loc[products['product'].eq("Headphones"), "change_inr"].sum()
        net = summary["change_inr"].sum()
        self.assertEqual((phones, net - phones, net), (-76965, 8440, -68525))

    def test_loss_boundary_in_paise(self):
        _, offers = compare()
        for limit, expected in [(35689, None), (35690, 10), (115039, 10), (115040, 5)]:
            with self.subTest(limit=limit):
                result = recommend(offers, limit)
                self.assertEqual(result.discount if result else None, expected)

    def test_custom_amount_is_exported(self):
        exported = payload(view.page(self.data))
        self.assertEqual(exported["limit"], 35690)
        self.assertEqual([(s["limit"],s["selected"]) for s in exported['scenarios']],
                         [(30000, None), (35690, 10), (50000, 10), (120000, 5)])

    def test_demo_matches_current_inputs(self):
        # Facts and decisions must survive changes to the exported page's styling.
        packaged = payload(self.demo)
        self.assertEqual(packaged, self.data)

    def test_offline_resources(self):
        self.assertNotRegex(self.demo.lower(), r'<(?:script|img|link)\b[^>]*(?:src|href)\s*=')
        self.assertNotIn("fetch(", self.demo)
        self.assertNotIn("XMLHttpRequest", self.demo)

    def test_export_report_matches_selection(self):
        for cap, s in self.scenarios.items():
            with self.subTest(cap=cap):
                self.assertIn(s["action"], s["report"])
                self.assertIn(f"{cap / 100:,.2f}", s["report"])
                self.assertNotIn("<script", s["report"].lower())
                if s["selected"] is not None:
                    self.assertIn(f"{s['selected']}% off headphones", s["report"])

    def test_hold_has_no_selected_offer(self):
        case = self.scenarios[30000]
        self.assertEqual((case['action'], case["eligible"], case["selected"], case["focus"]),
                         ('HOLD', [], None, 10))
        self.assertEqual(case['alternatives']['periods'], [88])
        self.assertEqual(case['alternatives']['costProfit'], -30000)

    def test_stale_input_stops_save(self):
        chat = agent.Analyst()
        self.assertEqual(chat.reply(agent.DEMO).action, 'REVIEW FOR PILOT')
        with patch.object(agent, 'inputs', return_value=(b'changed', b'changed')), \
             patch.object(agent, 'save_report') as save:
            self.assertEqual(chat.reply('/save').action, 'STOP')
            save.assert_not_called()

    def test_repeated_period_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'duplicate.csv'
            data = agent.inputs()[1].splitlines()
            path.write_bytes(b'\n'.join(data + [data[-1]]) + b'\n')
            with self.assertRaisesRegex(ValueError, 'duplicate'):
                backtest.test_periods(path, 10, 219900)

    def test_hypothesis_is_not_a_cause(self):
        with patch('sales_rag.ask_qwen', return_value=['F1', 'F2']):
            lines = view.local_highlights()
        self.assertEqual(len(lines), 2)
        self.assertIn('38 to 3', lines[0])
        self.assertNotIn('stockout', ' '.join(lines).lower())

    def test_five_invalid_orders_pause_analysis(self):
        with self.assertRaisesRegex(ValueError, "5 rows need review"):
            check_data_quality(test_errors=True)


if __name__ == "__main__":
    unittest.main()
