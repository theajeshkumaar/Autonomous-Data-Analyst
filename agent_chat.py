"""Step 51. Finish a sales question by replying with a month.

Place this file beside agent_decision.py. Read Chat.reply() first.
    python agent_chat.py             # Terminal conversation, no Ollama
    python agent_chat.py --live      # Allow Step 50 to consult local memory and Qwen
    python agent_chat.py --demo      # Short offline example

Only an unfinished question is held in this session. It is never written to disk.
"""
import argparse
import re
from dataclasses import dataclass

from agent_decision import DATE, Decision, decide
from sales_rag import show

# Only a complete month reply can fill the gap. A new question starts a new request.
MONTH_REPLY = re.compile(
    rf"(?:(?:what about|how about|in|for|from|between|and) )?"
    rf"(?P<first>{DATE})(?:(?: (?:to|and|vs|versus|through) |, *)"
    rf"(?P<second>{DATE}))?(?:,? please)?[.?!]*", re.I
)
# Step 50 includes this phrase only when the comparison period needs attention.
PERIOD_HINT = "Available months include "
PROMPT = ("Which month would you like to analyse? I'll compare it with the previous month. "
          "You can also give two months, like October and November.")


def without_period(question):
    """Replace a missing or unavailable period while retaining city and product names."""
    text = re.sub(DATE, " ", question, flags=re.I)
    text = " ".join(text.split()).rstrip(" .?!,")
    return re.sub(r"(?:\s+(?:in|for|from|to|and|between|vs|during|,))+$", "", text, flags=re.I)


@dataclass
class Chat:
    live: bool = False
    pending: str = ""  # Empty means that we are ready for a new question.

    def reply(self, text):
        text = " ".join(text.split())
        command = text.casefold()
        if command in ("/cancel", "/clear"):
            self.pending = ""
            return Decision("READY", "Pending question cleared. Saved history is unchanged.")
        if command == "/pending":
            return Decision("PENDING", self.pending or "No question is waiting.")
        if command.startswith("/"):
            return Decision("HELP", "Use /pending, /cancel or /exit.")
        if not 1 <= len(text) <= 240:
            return Decision("CLARIFY", "Enter one question or month, up to 240 characters.")

        # 1. A reply such as 'November.' completes only an unfinished question.
        month = MONTH_REPLY.fullmatch(text)
        if month:
            if not self.pending:
                return Decision("CLARIFY", "Ask a sales question first. Try 'How was business?'")
            period = month["first"]
            if month["second"]:
                period += " and " + month["second"]
            question = f"{without_period(self.pending)} in {period}?"
        else:
            question = text

        # 2. Always let Step 50 validate the whole question and the current CSV.
        result = decide(question, live=self.live)
        if result.action == "CLARIFY":
            reason, marker, options = result.reason.partition(PERIOD_HINT)
            if marker:
                if not month:
                    self.pending = question
                lead = reason if re.search(DATE, question, re.I) else ""
                return Decision("CLARIFY", lead + PROMPT + " " + marker + options)
            if self.pending and not month and not re.search(
                    r"\b(?:business|performance|sales|revenue|orders?|units?|loss|losses)\b", text, re.I):
                return Decision("CLARIFY", "I still need a month for the pending question. "
                                "Try November, ask a new sales question, or enter /cancel.")

        # 3. Close the pending request after a report, cancellation, stop or topic change.
        self.pending = ""
        return result


def display(result):
    show(f"{result.action} | {result.reason}")
    for line in result.lines:
        show(line)


def main():
    parser = argparse.ArgumentParser(description="Ask a monthly sales question in two turns.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Use Step 50 with local memory and Ollama.")
    mode.add_argument("--demo", action="store_true", help="Show the offline November example and exit.")
    args = parser.parse_args()
    chat = Chat(live=args.live)
    if args.demo:
        for text in ("How was business?", "/pending", "November.", "/pending"):
            print(f"\nYou> {text}")
            display(chat.reply(text))
        return

    print("Sales chat | " + ("Local AI enabled" if args.live else "Python only"))
    print("Try 'How was business?' then 'November'. Commands: /pending, /cancel, /exit")
    while True:
        text = input("\nYou> ").strip()
        if text.casefold() in ("/exit", "exit", "/quit"):
            break
        if text:
            display(chat.reply(text))


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nSession ended.")
