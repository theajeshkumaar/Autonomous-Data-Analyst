"""Step 54. Remove just one sales filter, keeping the measure and dates.

Place next to agent_filters.py. Read remove_filter() first.
    python agent_scope.py --demo
    python agent_scope.py
    python agent_scope.py --live

The session is temporary. Reports are rebuilt from the current practice CSV.
"""
import argparse
import re

from agent_chat import display
from agent_context import COMMANDS
from agent_decision import DATE, ERRORS, Decision
from agent_filters import FilterChat, literal
from agent_tools import check_data_quality
from sales_intent import filter_defaults
from sales_rag import show

FIELDS = {"cities": "city", "categories": "category", "products": "product"}
START = "How was Electronics revenue for Chennai in November?"


def removal_request(text):
    """Recognise a complete instruction. Never partly apply 'all cities except ...'."""
    words = text.casefold().rstrip(" ?!.")
    words = re.sub(r"^(?:what about|how about|and|switch to) ", "", words)
    words = re.sub(r",? please$", "", words)
    if words in ("remove all filters", "clear all filters"):
        return "all"
    match = re.fullmatch(r"all (cities|categories|products)", words)
    if match:
        return FIELDS[match[1]]
    match = re.fullmatch(r"(?:remove|clear) (?:the )?(city|category|product)(?: filter)?", words)
    return match[1] if match else None


def describe(filters):
    return " | ".join(f"{key}={filters.get(key, 'All')}" for key in FIELDS.values())


def remove_filter(question, filters, field, clean):
    """Build a new question, then check that only the requested filters changed."""
    target = filters.copy()
    updated = question
    fields = tuple(target) if field == "all" else (field,)
    for key in fields:
        # pop returns the removed value, or None when the key was already absent.
        name = target.pop(key, None)
        if name is not None:
            pattern = r"(?:\b(?:in|for|from)\s+)?" + literal(name)
            updated = re.sub(pattern, " ", updated, flags=re.I)

    updated = re.sub(r"\s+([?!.])", r"\1", " ".join(updated.split()))
    _, actual = filter_defaults(updated, clean)
    if actual != target or re.findall(DATE, updated, re.I) != re.findall(DATE, question, re.I):
        raise ValueError("I could not preserve the other filters and months. Please ask a full question.")
    return updated


class ScopeChat(FilterChat):
    def reply(self, text):
        text = " ".join(text.split())
        self.resolved = ""
        command = text.casefold()
        field = removal_request(text)
        if field is None and command != "/filters":
            return super().reply(text)

        # The unfinished question takes priority, as in Step 52.
        base = self.pending or (self.last if self.can_follow else "")
        if not base:
            return Decision("CLARIFY", f"Ask a full sales question first. Try '{START}'")
        try:
            clean = check_data_quality()
        except ERRORS as error:
            return Decision("STOP", f"Sales data check failed. {error}")

        try:
            _, filters = filter_defaults(base, clean)
            if command == "/filters":
                return Decision("FILTERS", describe(filters))
            if not filters or (field != "all" and field not in filters):
                return Decision("UNCHANGED", "That filter is already off. " + describe(filters))
            updated = remove_filter(base, filters, field, clean)
        except ValueError as error:
            return Decision("CLARIFY", str(error))

        # Step 53 runs the existing quality, SQL and Pandas checks. Only successful
        # reports become /last. A question without a month stays pending.
        result = super().reply(updated)
        self.resolved = updated
        return result


def main():
    parser = argparse.ArgumentParser(description="Remove individual filters in a sales conversation.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Allow Step 50 to use local Ollama.")
    mode.add_argument("--demo", action="store_true", help="Show the offline Chennai example and exit.")
    args = parser.parse_args()
    chat = ScopeChat(live=args.live)
    print("Sales chat | " + ("Local AI enabled" if args.live else "Python only"))
    print("/filters  " + COMMANDS)
    print("Try '" + START + "' then 'What about all cities?'")
    print("Try 'all categories', 'all products' or 'remove all filters'. /clear resets the session.")

    def respond(text):
        result = chat.reply(text)
        if chat.resolved:
            show("Understood | " + chat.resolved)
        display(result)

    if args.demo:
        for text in (START, "/filters", "What about all cities?", "/filters", "/last",
                     "What about all categories?"):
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
