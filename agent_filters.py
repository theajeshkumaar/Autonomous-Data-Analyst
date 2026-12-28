"""Step 53. Change a filter while keeping the rest of the question.

Put this beside agent_context.py. Start with update_question().
    python agent_filters.py --demo
    python agent_filters.py
    python agent_filters.py --live

Only this terminal session holds the current question. Start a fresh, full
question to drop earlier filters. /clear resets the conversation.
"""
import argparse
import re

from agent_chat import MONTH_REPLY, display
from agent_context import COMMANDS, ContextChat, change_month
from agent_decision import DATE, ERRORS, Decision
from agent_tools import check_data_quality
from sales_intent import filter_defaults, outside_scope
from sales_rag import show

FOLLOW_UP = re.compile(r"(?:what about|how about|and|switch to) (.+?)\s*[?!.]*", re.I)
TOPIC = re.compile(r"\b(business|performance|sales|revenue|orders?|units?|earnings|loss|losses|profit\w*|cogs)\b", re.I)
CONNECTORS = {"in", "for", "and", "from", "to", "vs", "between", "please"}


def literal(name):
    """Match a complete name, including names with spaces like Notebook set."""
    return r"(?<!\w)" + re.escape(name) + r"(?!\w)"


def add_filter(question, name):
    """Insert the new name before a trailing month when possible."""
    text = question.rstrip(" .?!")
    end = re.search(rf" (?:in|from|between) {DATE}(?: (?:and|to|vs) {DATE})?$", text, re.I)
    cut = end.start() if end else len(text)
    return f"{text[:cut]} for {name}{text[cut:]}?"


def update_question(base, fragment, clean):
    """Replace matching fields, preserve other fields, and verify the new scope."""
    _, previous = filter_defaults(base, clean)
    _, changes = filter_defaults(fragment, clean)
    dates = re.findall(DATE, fragment, re.I)

    # Check the whole reply. Never ignore an unknown name and run a wider report.
    rest = re.sub(DATE, " ", fragment, flags=re.I)
    for name in changes.values():
        rest = re.sub(literal(name), " ", rest, flags=re.I)
    extra = [word for word in re.findall(r"\w+", rest) if word.casefold() not in CONNECTORS]
    if extra or not changes:
        detail = f"I could not match '{extra[0]}'. " if extra else ""
        raise ValueError(detail + "Use an exact category, city or product from the sales file.")
    if len(dates) > 2:
        raise ValueError("Use one or two months at a time.")

    # Example: {"category": "Office", "city": "Chennai"} updated with
    # {"category": "Electronics"} keeps Chennai and changes the category.
    target = previous.copy()
    target.update(changes)
    if "category" in target and "product" in target:
        valid = (clean.category == target["category"]) & (clean["product"] == target["product"])
        if not valid.any():
            raise ValueError(f"{target['product']} is outside {target['category']}. "
                             "Name a matching product and category or ask a new full question.")

    question = base
    if dates:
        question = change_month(base, {"first": dates[0], "second": dates[1] if len(dates) == 2 else None})
    for field, name in changes.items():
        if field in previous:
            question = re.sub(literal(previous[field]), lambda match: name, question, flags=re.I)
        else:
            question = add_filter(question, name)

    _, actual = filter_defaults(question, clean)
    if actual != target or len(question) > 240:
        raise ValueError("Please restate the full question with your filters.")
    return question


class FilterChat(ContextChat):
    def reply(self, text):
        text = " ".join(text.split())
        self.resolved = ""
        follow = FOLLOW_UP.fullmatch(text)
        # Keep the existing rules for complete questions, months, commands and profit.
        if (not follow or MONTH_REPLY.fullmatch(text) or len(text) > 240
                or TOPIC.search(text) or outside_scope(text)):
            return super().reply(text)

        base = self.pending or (self.last if self.can_follow else "")
        if not base:
            return Decision("CLARIFY", "Ask a full question first. Try 'How was Office revenue in October?'")
        try:
            clean = check_data_quality()
        except ERRORS as error:
            return Decision("STOP", f"Sales data check failed. {error}")
        try:
            question = update_question(base, follow[1], clean)
        except ValueError as error:
            return Decision("CLARIFY", str(error))

        # Re-run Step 52, including its SQL and Pandas checks. Never reuse old totals.
        result = super().reply(question)
        self.resolved = question
        return result


def main():
    parser = argparse.ArgumentParser(description="Change the month, category, city or product.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Use Step 50's optional local Ollama path.")
    mode.add_argument("--demo", action="store_true", help="Show a short offline conversation.")
    args = parser.parse_args()
    chat = FilterChat(live=args.live)
    print("Sales chat | " + ("Local AI enabled" if args.live else "Python only"))
    print(COMMANDS)
    print("Try 'How was Office revenue in October?' then 'What about Electronics?'")

    def respond(text):
        result = chat.reply(text)
        if chat.resolved:
            show("Understood | " + chat.resolved)
        display(result)

    if args.demo:
        for text in ("How was Office revenue in November?", "What about October?",
                     "What about Electronics?", "What about Chennai?", "/last"):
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
