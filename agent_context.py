"""Step 52. Follow up on a completed monthly sales report.

Save next to agent_chat.py. Start by reading ContextChat.reply().
    python agent_context.py --demo    # See the November to October example
    python agent_context.py           # Interactive, no Ollama
    python agent_context.py --live    # Allow Step 50 to use local Ollama

The last completed question belongs to this session only. Each report is
calculated again from the current sales CSV. This module never writes to SQLite.
"""
import argparse
import re
from dataclasses import dataclass

from agent_chat import Chat, MONTH_REPLY, display, without_period
from agent_decision import DATE, Decision
from sales_rag import show

COMMANDS = "/pending  /last  /cancel  /clear  /exit"


def change_month(question, reply):
    """Keep the original subject and filters. Only the dates change."""
    period = reply["first"]
    if reply["second"]:
        period += " and " + reply["second"]
    if len(re.findall(DATE, question, re.I)) == 1:
        return re.sub(DATE, period, question, flags=re.I)
    return f"{without_period(question)} in {period}?"


@dataclass
class ContextChat(Chat):
    # Step 51 provides self.live and self.pending.
    last: str = ""            # Last successful question, never the old figures
    can_follow: bool = False  # Avoid using an earlier topic after a failed request
    resolved: str = ""        # Show how the current month reply was interpreted

    def reply(self, text):
        text = " ".join(text.split())
        command = text.casefold()
        self.resolved = ""

        if command == "/last":
            return Decision("LAST", self.last or "No report has been completed in this session.")
        if command == "/clear":
            self.pending = self.last = ""
            self.can_follow = False
            return Decision("READY", "Session cleared. Your saved SQLite history is unchanged.")
        if command == "/cancel":
            if not self.pending:
                return Decision("READY", "No pending question to cancel.")
            self.pending = ""
            self.can_follow = bool(self.last)
            return Decision("READY", "Pending question cancelled. Use /last to see the previous topic.")
        if command == "/pending":
            return super().reply(text)
        if command.startswith("/"):
            return Decision("HELP", COMMANDS)
        if not 1 <= len(text) <= 240:
            return Decision("CLARIFY", "Enter a question or a month, up to 240 characters.")

        # 1. A pending question always takes priority over a completed one.
        month = MONTH_REPLY.fullmatch(text)
        if month:
            base = self.pending or (self.last if self.can_follow else "")
            if not base:
                return Decision("CLARIFY", "Ask a full question first. Try 'How was business in November?'")
            text = change_month(base, month)
            if len(text) > 240:
                return Decision("CLARIFY", "Please ask a shorter question including the month.")
            self.resolved = text

        # 2. Run the same validation, SQL, Pandas and optional AI path as before.
        result = super().reply(text)

        # 3. A verified fallback is also a completed report. A failed request
        # must never replace the last success or silently inherit an older topic.
        if result.action in ("REPORT", "FALLBACK") and result.lines:
            self.last = text
            self.can_follow = True
        elif not self.pending:
            self.can_follow = False
        return result


def main():
    parser = argparse.ArgumentParser(description="Follow up on the last sales report by month.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Use the Step 50 live path with local Ollama.")
    mode.add_argument("--demo", action="store_true", help="Show an offline example and exit.")
    args = parser.parse_args()
    chat = ContextChat(live=args.live)
    print("Sales chat | " + ("Local AI enabled" if args.live else "Python only"))
    print(COMMANDS)
    print("Try 'How was business in November?' then 'What about October?'")

    def respond(text):
        result = chat.reply(text)
        if chat.resolved:
            show("Understood | " + chat.resolved)
        display(result)

    if args.demo:
        for text in ("How was business?", "November", "/pending", "/last",
                     "What about October?", "/last"):
            print(f"\nYou> {text}")
            respond(text)
        return
    while True:
        text = input("\nYou> ").strip()
        if text.casefold() in ("/exit", "exit", "/quit"):
            break
        if text:
            respond(text)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nSession ended.")
