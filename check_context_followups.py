"""Run python check_context_followups.py beside agent_context.py. No Ollama required.

The practice CSV, quality checks, SQL and Pandas are real. The two tests of
the live path simulate local memory results and responses from Ollama.
"""
import json
import unittest
from unittest.mock import patch

from agent_context import ContextChat
from agent_tools import check_data_quality
from data_cleaner import SOURCE

NOV = "How was business in November?"
OCT = "How was business in October?"
FOLLOW = "What about October?"


class ContextTests(unittest.TestCase):
    def setUp(self):
        self.chat = ContextChat()
        self.before = SOURCE.read_bytes()

    def tearDown(self):
        self.assertEqual(self.before, SOURCE.read_bytes())

    def test_original_conversation(self):
        self.assertEqual(self.chat.reply("How was business?").action, "CLARIFY")
        self.assertIn("fell 44.43%", self.chat.reply("November").lines[1])
        self.assertEqual(self.chat.reply("/pending").reason, "No question is waiting.")
        self.assertEqual(self.chat.reply("/last").reason, NOV)
        result = self.chat.reply(FOLLOW)
        self.assertEqual(self.chat.resolved, OCT)
        self.assertIn("September 2026 to October 2026", result.lines[0])
        self.assertIn("rose 64.95%", result.lines[1])
        self.assertIn("60,730", result.lines[1])
        self.assertEqual(self.chat.reply("/last").reason, OCT)
        self.assertFalse(self.chat.pending)

    def test_first_turn_needs_a_subject(self):
        self.assertEqual(self.chat.reply(FOLLOW).action, "CLARIFY")
        self.assertFalse(self.chat.last)

    def test_pending_question_takes_priority(self):
        self.chat.reply(NOV)
        self.chat.reply("How was Office revenue?")
        self.assertEqual(self.chat.last, NOV)
        result = self.chat.reply(FOLLOW)
        self.assertIn("Office", result.lines[0])
        self.assertIn("fell 10.73%", result.lines[1])

    def test_retain_city_and_category(self):
        self.chat.reply("How was Home revenue in Chennai in October?")
        result = self.chat.reply("And November?")
        self.assertIn("Chennai", result.lines[0])
        self.assertIn("Home", result.lines[0])
        self.assertIn("5,537", result.lines[1])

    def test_retain_product_over_multiple_turns(self):
        self.chat.reply("How was Headphones revenue in November?")
        self.assertIn("48,378", self.chat.reply("Oct").lines[1])
        self.assertIn("76,965", self.chat.reply("2026-11").lines[1])
        self.assertIn("Headphones", self.chat.last)

    def test_new_question_replaces_old_filter(self):
        self.chat.reply("How was revenue in Chennai in November?")
        self.chat.reply(NOV)
        self.assertIn("All sales", self.chat.reply(FOLLOW).lines[0])

    def test_explicit_pair_then_single_month(self):
        self.chat.reply(NOV)
        answer = self.chat.reply("September and November")
        self.assertIn("fell 8.34%", answer.lines[1])
        self.assertIn("rose 64.95%", self.chat.reply(FOLLOW).lines[1])

    def test_missing_period_then_correction(self):
        self.chat.reply(NOV)
        self.assertEqual(self.chat.reply("What about December?").action, "CLARIFY")
        self.assertEqual(self.chat.last, NOV)
        self.assertIn("December", self.chat.pending)
        self.assertIn("rose 64.95%", self.chat.reply("October").lines[1])

    def test_cancel_keeps_completed_report(self):
        self.chat.reply(NOV)
        self.chat.reply("How was Office revenue?")
        self.chat.reply("/cancel")
        self.assertFalse(self.chat.pending)
        self.assertEqual(self.chat.last, NOV)
        self.assertIn("All sales", self.chat.reply(FOLLOW).lines[0])

    def test_clear_and_session_isolation(self):
        self.chat.reply(NOV)
        self.assertEqual(ContextChat().reply(FOLLOW).action, "CLARIFY")
        self.chat.reply("How was revenue in Chennai?")
        self.chat.reply("/clear")
        self.assertFalse(self.chat.last or self.chat.pending)
        self.assertEqual(self.chat.reply(FOLLOW).action, "CLARIFY")

    def test_profit_never_inherits_revenue(self):
        self.chat.reply(NOV)
        self.assertEqual(self.chat.reply("What was our profit in November?").action, "MISSING DATA")
        self.chat.reply("/cancel")
        self.assertEqual(self.chat.reply(FOLLOW).action, "CLARIFY")
        self.assertEqual(self.chat.last, NOV)

    def test_recheck_data_before_follow_up(self):
        self.chat.reply(NOV)
        with patch("agent_decision.check_data_quality", side_effect=lambda **_: check_data_quality(test_errors=True)):
            result = self.chat.reply(FOLLOW)
        self.assertEqual(result.action, "STOP")
        self.assertIn("5 rows", result.reason)
        self.assertFalse(result.lines)
        self.assertEqual(self.chat.last, NOV)

    def simulated_october(self, pairs):
        self.chat.reply(NOV)
        self.chat.live = True
        turn = dict(question=OCT, months=("2026-09", "2026-10"), intent="performance", filters={})
        with patch("agent_decision.read_history", return_value=[(2, turn)]), \
             patch("agent_decision.rank_history", return_value=[(0.88, 2, turn)]) as rank, \
             patch("sales_rag.http.client.HTTPConnection") as conn:
            response = conn.return_value.getresponse.return_value
            response.status = 200
            response.read.side_effect = [
                json.dumps(dict(done=True, message=dict(content=json.dumps(
                    dict(first=a, second=b))))).encode() for a, b in pairs]
            result = self.chat.reply(FOLLOW)
            self.assertEqual(rank.call_args.args[0], OCT)
            self.assertEqual(conn.call_count, len(pairs))
            return result

    def test_live_path_uses_completed_question(self):
        result = self.simulated_october([("F1", "F3")])
        self.assertEqual(result.action, "REPORT")
        self.assertIn("48,378", result.lines[-1])
        self.assertEqual(self.chat.last, OCT)

    def test_verified_fallback_updates_context(self):
        result = self.simulated_october([("F1", "F9"), ("F1", "F9")])
        self.assertEqual(result.action, "FALLBACK")
        self.assertIn("rose 64.95%", result.lines[1])
        self.assertEqual(self.chat.last, OCT)


if __name__ == "__main__":
    unittest.main(verbosity=2, buffer=True)
