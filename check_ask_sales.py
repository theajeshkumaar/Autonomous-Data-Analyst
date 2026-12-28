"""Run python check_ask_sales.py from the project folder with the original practice CSV."""
import unittest

import pandas as pd

from data_cleaner import SOURCE, clean_sales, make_test_data
from pages.Ask_Sales import answer, diagnose_question
from revenue_diagnostics import investigate


class TestSales(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = pd.read_csv(SOURCE, dtype="string", keep_default_na=False,
                              encoding="utf-8-sig", skip_blank_lines=False)
        cls.sales, review, _ = clean_sales(cls.raw)
        if not review.empty:
            raise ValueError("The practice file has rows that need review.")

    def test_november(self):
        r = diagnose_question("Why did revenue decrease in November?", self.sales)
        self.assertEqual(r["months"], ("2026-10", "2026-11"))
        self.assertEqual((r["before"], r["after"], r["delta"]), (154227, 85702, -68525))
        self.assertEqual(r["categories"].iloc[0].delta, -83964)
        self.assertEqual(r["driver"]["product"], "Headphones")
        self.assertEqual((r["driver"].units0, r["driver"].units1), (38, 3))
        self.assertEqual((r["driver"].volume, r["driver"].price), (-76965, 0))
        self.assertEqual((r["gains"], r["losses"], r["rest"]), (22330, -13890, 8440))

    def test_check_the_question(self):
        r = diagnose_question("Why did revenue decrease in October?", self.sales)
        self.assertEqual((r["expected"], r["direction"], r["delta"]), ("decrease", "increase", 60730))

    def test_category_and_comparison(self):
        r = diagnose_question("Why did Office revenue grow in November?", self.sales)
        self.assertEqual(r["delta"], 10157)
        r = diagnose_question("Explain revenue from September to November in Chennai", self.sales)
        self.assertEqual(r["delta"], 38898 - 34115)

    def test_missing_month(self):
        with self.assertRaisesRegex(ValueError, "August 2026"):
            diagnose_question("Why did sales fall in September?", self.sales)

    def test_old_question(self):
        query = "What was the average order value in November?"
        self.assertIsNone(diagnose_question(query, self.sales))
        result = answer(query, self.sales)[3][0]
        self.assertEqual(round(result["aov"], 2), 824.06)

    def test_validation(self):
        _, flagged, _ = clean_sales(make_test_data(self.raw))
        self.assertEqual(len(flagged), 5)

    def test_price_and_quantity_both_change(self):
        # Two orders in December, with different prices, and one in January.
        # The weighted original price is (1*100 + 3*200)/4 = 175.
        data = pd.DataFrame([
            ["A","2026-12-01","Salem","Home","Cup",1,100,"Completed"],
            ["B","2026-12-02","Salem","Home","Cup",3,200,"Completed"],
            ["C","2027-01-02","Salem","Home","Cup",2,185,"Completed"],
            ["D","2027-01-02","Salem","Home","Cup",5,185,"Refunded"],
        ], columns=self.sales.columns)
        r = investigate(data, "2027-01")
        self.assertEqual((r["driver"].volume, r["driver"].price, r["delta"]), (-350, 20, -330))


if __name__ == "__main__":
    unittest.main(verbosity=2)
