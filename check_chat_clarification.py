"""Test chat clarification using the practice CSV, simulated memory and simulated Ollama replies.

Place beside agent_chat.py and run python check_chat_clarification.py. No model is needed.
"""
import json
import unittest
from unittest.mock import patch

from agent_chat import Chat
from data_cleaner import SOURCE

QUESTION = "How was business?"


class ChatChecks(unittest.TestCase):
    def setUp(self):
        self.chat = Chat()
        self.original = SOURCE.read_bytes()

    def tearDown(self):
        self.assertEqual(SOURCE.read_bytes(), self.original)

    def test_november(self):
        self.assertEqual(self.chat.reply(QUESTION).action, "CLARIFY")
        self.assertEqual(self.chat.reply("/pending").reason, QUESTION)
        result = self.chat.reply("November.")
        self.assertEqual(result.action, "REPORT")
        self.assertIn("October 2026 to November 2026", result.lines[0])
        self.assertIn("fell 44.43%", result.lines[1])
        self.assertFalse(self.chat.pending)

    def test_city_and_category(self):
        self.chat.reply("How was Home revenue in Chennai?")
        result = self.chat.reply("Nov 2026")
        self.assertIn("Chennai", result.lines[0])
        self.assertIn("Home", result.lines[0])
        self.assertIn("5,537", result.lines[1])

    def test_product(self):
        self.chat.reply("How was Headphones revenue?")
        result = self.chat.reply("2026-11")
        self.assertIn("Headphones", result.lines[0])
        self.assertIn("76,965", result.lines[1])

    def test_two_months(self):
        self.chat.reply(QUESTION)
        result = self.chat.reply("September and November")
        self.assertIn("September 2026 to November 2026", result.lines[0])
        self.assertIn("fell 8.34%", result.lines[1])

    def test_bad_month_then_correction(self):
        self.chat.reply("How was Office revenue?")
        for text in ("Novembr", "December", "September", "October and October"):
            self.assertEqual(self.chat.reply(text).action, "CLARIFY")
            self.assertIn("Office", self.chat.pending)
        result = self.chat.reply("November")
        self.assertIn("Office", result.lines[0])
        self.assertIn("rose 87.76%", result.lines[1])

    def test_missing_month_in_original(self):
        self.chat.reply("How was revenue in Chennai in December?")
        result = self.chat.reply("November")
        self.assertIn("Chennai", result.lines[0])
        self.assertIn("38,898", result.lines[1])

    def test_cancel(self):
        self.chat.reply(QUESTION)
        self.chat.reply("/cancel")
        self.assertFalse(self.chat.pending)
        self.assertEqual(self.chat.reply("November").action, "CLARIFY")

    def test_replace_question(self):
        self.chat.reply("How was revenue in Chennai?")
        self.chat.reply("How was Office revenue?")
        result = self.chat.reply("November")
        self.assertIn("Office", result.lines[0])
        self.assertNotIn("Chennai", result.lines[0])

    def test_profit_question_closes_pending(self):
        self.chat.reply(QUESTION)
        result = self.chat.reply("What was our profit in November?")
        self.assertEqual(result.action, "MISSING DATA")
        self.assertFalse(self.chat.pending)
        self.assertFalse(result.lines)

    def test_invalid_filter(self):
        self.chat.reply("How was revenue in Mumbai?")
        result = self.chat.reply("November")
        self.assertEqual(result.action, "CLARIFY")
        self.assertFalse(result.lines)

    def test_sessions_do_not_share_pending_questions(self):
        self.chat.reply(QUESTION)
        self.assertEqual(Chat().reply("November").action, "CLARIFY")
        self.assertEqual(self.chat.pending, QUESTION)

    def test_first_question_already_complete(self):
        result = self.chat.reply("How was business in October?")
        self.assertIn("rose 64.95%", result.lines[1])
        self.assertFalse(self.chat.pending)

    def test_live_path_waits_for_month(self):
        chat = Chat(live=True)
        saved = dict(question="How did our business perform in November?",
                     intent="performance", months=("2026-10", "2026-11"), filters={})
        with patch("agent_decision.read_history", return_value=[(1, saved)]) as history, \
             patch("agent_decision.rank_history", return_value=[(0.9091, 1, saved)]) as rank, \
             patch("sales_rag.http.client.HTTPConnection") as connection:
            chat.reply(QUESTION)
            history.assert_not_called()
            rank.assert_not_called()
            connection.assert_not_called()
            client = connection.return_value
            response = client.getresponse.return_value
            response.status = 200
            ids = json.dumps(dict(first="F1", second="F3"))
            response.read.return_value = json.dumps(dict(done=True, message=dict(content=ids))).encode()
            result = chat.reply("November.")
            self.assertEqual(rank.call_args.args[0], "How was business in November?")
            client.request.assert_called_once()
            self.assertIn("[F3]", result.lines[-1])
            self.assertIn("76,965", result.lines[-1])
            self.assertFalse(chat.pending)


if __name__ == "__main__":
    unittest.main(verbosity=2, buffer=True)
