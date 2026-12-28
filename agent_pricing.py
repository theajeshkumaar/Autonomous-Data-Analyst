"""Milestone 3. Sales chat plus a verified November headphone pricing review.

    python agent_pricing.py --demo
    python agent_pricing.py --demo --save
    python agent_pricing.py "Which headphone discount meets a loss limit of INR 300?"
    python agent_pricing.py --check
    python agent_pricing.py

Plain English templates route pricing requests. Other questions use the existing
sales chat. Only --save or /save writes a new report. Amounts for the pricing
tools are in paise. Historical sales figures are in whole rupees.
"""
import argparse
import csv
import io
import re
import sys
from dataclasses import replace

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from agent_chat import display
from agent_decision import Decision, ERRORS
from agent_recommend import RecommendationChat, recommend as sales_review, save_report
from agent_tools import check_data_quality
from backtest_discount import DEMAND, FIXED_COST, MONTHS, PRODUCT, TRAIN_END, VARIABLE_COST
from compare_discounts import choose, compare, money
from data_cleaner import SOURCE
from discount_policy import parse_rupees, recommend, worst_loss
from investigate_hold import closest, investigate as explain_hold
from revenue_diagnostics import investigate as verify_sales
from sales_rag import show

DEMO = ("Why did revenue fall in November? "
        "Which headphone discount meets a loss limit of INR 500?")
HINT = ("Pricing covers all-store sales in October and November 2026, "
        "using simulated headphone demand. Try: " + DEMO)

# Match the whole request. Never drop a city, product or second limit.
AMOUNT = r"(?:inr\s*|rs\.?\s*|₹\s*)?([0-9]{1,9}(?:\.[0-9]{1,2})?)"
LOSS = r"(?:loss (?:cap|limit)|max(?:imum)? (?:allowed )?loss)(?: of| is)? "
PREFIX = (r"(?:why did (?:our )?(?:sales|revenue) (?:fall|drop|decrease|decline)"
          r" in nov(?:ember)?(?: 2026)?(?: despite (?:receiving )?more orders)?"
          r"(?:[?,.]| and)? )?")
ASK = (r"(?:(?:which|what) (?:headphones? )?discount "
       r"(?:meets|fits|should we (?:use|test|offer) (?:with|given))"
       r"|(?:recommend|compare|check|test) (?:a |the )?(?:headphones? )?discounts? (?:with|given)"
       r"|what should we do (?:to recover (?:it|revenue) )?(?:with|without exceeding))")
QUESTION = re.compile(PREFIX + ASK + r" (?:a |the )?" + LOSS + AMOUNT + r"\??", re.I)
REVERSED = re.compile(PREFIX + ASK + r" (?:a |the )?" + AMOUNT + r" loss (?:cap|limit)\??", re.I)
FOLLOW = re.compile(r"(?:what (?:if|about)|how about|try|use|set) "
                    r"(?:(?:the )?(?:loss )?(?:cap|limit)(?: is| was| to)? )?" + AMOUNT + r"\??", re.I)
PRICING = re.compile(r"\b(?:discounts?|pricing|loss (?:limit|cap)|max(?:imum)? (?:allowed )?loss)\b|₹|\binr\b", re.I)


def forecast(snapshot, rate):
    """Refit the existing train_demand.py model on the same split without its CLI prints."""
    import pandas as pd
    from sklearn.linear_model import LinearRegression
    from sklearn.metrics import mean_absolute_error

    df = pd.read_csv(io.BytesIO(snapshot)).sort_values("period")
    train, test = df.iloc[:TRAIN_END], df.iloc[TRAIN_END:]
    model = LinearRegression().fit(train[["discount_pct"]], train["units_sold"])
    units = model.predict(pd.DataFrame({"discount_pct": [rate]}))[0]
    mae = mean_absolute_error(test["units_sold"], model.predict(test[["discount_pct"]]))
    return units, mae


def inputs():
    return SOURCE.read_bytes(), DEMAND.read_bytes()


def review(limit):
    """Calculate a verified sales brief and an independent, simulated pricing decision."""
    snapshot = inputs()
    clean = check_data_quality()
    history = verify_sales(clean, MONTHS[1], earlier=MONTHS[0])
    brief = sales_review(clean, MONTHS, {})
    if brief.totals != (history["before"], history["after"]):
        raise ValueError("The two revenue calculations disagree.")
    lead = history["driver"]
    if history["delta"] >= 0 or lead["product"] != PRODUCT or not lead.fixed:
        raise ValueError("This recovery scenario requires a decline led by fixed-price headphones.")

    target, offers = compare()
    needed = history["before"] - (history["after"] - int(lead.after))
    if target != needed * 100:
        raise ValueError("The sales and pricing targets disagree.")
    initial = choose(offers)
    pick = recommend(offers, limit)
    focus = pick or closest(offers)
    if pick is None:
        action, reason = "HOLD", "No offer meets all requirements."
    elif pick.discount == 0:
        action, reason = "KEEP LIST PRICE", "The 0% baseline ranked first."
    else:
        action, reason = "REVIEW FOR PILOT", f"{pick.discount}% off headphones"

    # The first fact is also represented by the HTML report's revenue cards.
    facts = list(brief.evidence)
    facts += [
        f"Other products combined changed by INR {history['rest']:+,}.",
        f"Simulated pricing | Loss limit INR {money(limit)} per 30 days.",
        f"Headphone revenue target INR {money(target)} if other sales stay flat.",
        f"Assumed costs INR {money(VARIABLE_COST)} per unit plus INR {money(FIXED_COST)} per period.",
        "Pass = meet the revenue target and earn a positive profit.",
    ]
    if initial is not None and initial != pick:
        facts.append(f"Without the cap, {initial.discount}% ranked first. "
                     f"Its worst loss was INR {money(worst_loss(initial))}.")
    if focus is None:
        facts.append("Even without the cap, no offer has a positive mean and a pass.")
    else:
        units, mae = forecast(snapshot[1], focus.discount)
        label = "Closest offer" if pick is None else "Selected offer"
        facts.extend([
            f"{label} | {focus.discount}% off | {focus.passed}/{focus.periods} simulated periods passed.",
            f"Average profit INR {money(focus.average)} | Worst loss INR {money(worst_loss(focus))}.",
            f"Forecast {units:.2f} units | Mean absolute error {mae:.2f} units.",
            f"Minimum sales to pass both checks = {focus.minimum_units} units.",
        ])
        if pick is not None:
            facts.append(f"Worst loss was INR {money(limit - worst_loss(pick))} below the allowed maximum."
                         if limit > worst_loss(pick) else "Worst loss equaled the allowed maximum.")
        else:
            rows, _, gap, floor, sales, costs = explain_hold(target, focus, limit)
            facts.append(f"Worst loss exceeded the cap by INR {money(gap)}.")
            for row in rows:
                if row.profit < -limit:
                    facts.append(f"Period {row.period} | {row.sold} units | Loss INR {money(-row.profit)}.")
            facts += [
                f"What if sales reached at least {floor} units in every period? "
                f"Worst profit INR {money(sales.lowest)}. Passes {sales.passed}/{sales.periods}.",
                f"Separately, saving INR {money(gap)} in fixed costs per period "
                f"would give {costs.passed}/{costs.periods} passes. The original decision stays HOLD.",
            ]

    if inputs() != snapshot:
        raise ValueError("An input changed during analysis. Run the question again.")
    advice = ("Verify any proposed change before reconsidering the hold." if pick is None else
              "Validate demand and actual costs with fresh data before acting.")
    summary = replace(brief, title=f"{action} | {reason}",
                      evidence=tuple(facts), checks=(advice, *brief.checks),
                      limit=brief.limit + " Pricing uses simulated_demand.csv. "
                      "Future losses may exceed these observed losses.")
    return Decision(action, reason, (summary.lines()[0], brief.title, *facts,
                                     advice, brief.checks[0], summary.limit)), summary, snapshot


class Analyst:
    """Keep pricing follow-ups separate from ordinary sales filters and memory."""
    def __init__(self, live=False):
        self.sales = RecommendationChat(live=live)
        self.pricing = None

    def reply(self, text):
        text = " ".join(text.split())
        command = text.casefold()
        previous = self.pricing
        if previous is not None and command in ("/save", "/last"):
            if command == "/last":
                return Decision("LAST", previous[0].action + " | " + previous[0].reason,
                                previous[0].lines)
            try:
                if inputs() != previous[2]:
                    self.pricing = None
                    return Decision("STOP", "Inputs changed. Recalculate before saving.")
                return Decision("SAVED", str(save_report(previous[1])))
            except OSError as error:
                self.pricing = None
                return Decision("STOP", f"Unable to save. {error}")

        match = QUESTION.fullmatch(text) or REVERSED.fullmatch(text)
        follow = FOLLOW.fullmatch(text)
        if not (match or follow or PRICING.search(text)):
            if command not in ("/pending", "/filters"):
                self.pricing = None
            return self.sales.reply(text)

        self.pricing = None
        self.sales = RecommendationChat(live=self.sales.live)
        if follow and previous is not None:
            match = follow
        if not match or len(text) > 240:
            return Decision("CLARIFY", HINT)
        try:
            self.pricing = review(parse_rupees(match[1]))
            return self.pricing[0]
        except ERRORS + (ArithmeticError, csv.Error, ImportError, argparse.ArgumentTypeError) as error:
            return Decision("STOP", f"Could not verify the pricing review. {error}")


def check():
    """Run the practice scenarios offline. The checks never call /save."""
    from unittest.mock import patch
    import tempfile

    original = inputs()
    agent = Analyst()
    tests = []

    def expect(label, ok):
        tests.append((label, bool(ok)))

    selected = agent.reply(DEMO)
    text = " ".join(selected.lines)
    expect("INR 500 decision", selected.action == "REVIEW FOR PILOT" and "10%" in selected.reason)
    expect("sales evidence", "68,525" in text and "88 to 104" in text and "38 to 3" in text)
    expect("estimated demand", "42.50 units" in text and "3.08 units" in text)
    expect("simulation metrics", "1,080.40" in text and "356.90" in text and "143.10" in text)
    with tempfile.TemporaryDirectory() as folder:
        page = save_report(agent.pricing[1], folder).read_text(encoding="utf-8")
        expect("temporary HTML report", all(t in page for t in ("10%", "356.90", "simulated_demand.csv")))
    held = agent.reply("What if the limit is 300?")
    expect("follow-up holds", held.action == "HOLD")
    expect("hold explanation", all(s in " ".join(held.lines) for s in ("Period 88", "56.90", "122.20")))
    expect("one paisa below the cap", agent.reply("What about 356.89?").action == "HOLD")
    expect("equality allowed", agent.reply("What about 356.90?").action == "REVIEW FOR PILOT")
    expect("larger limit restores 5%", "5% off" in agent.reply("What about 1150.40?").reason)
    expect("unsupported scope", agent.reply(DEMO.replace("November", "October")).action == "CLARIFY")
    expect("no stale report", agent.reply("/save").action == "CLARIFY")
    expect("two limits refused", agent.reply(DEMO + " Or 300?").action == "CLARIFY")
    expect("ordinary sales chat", agent.reply("Recommendations for November").action == "REPORT")
    expect("no assumed actual profit", agent.reply("What was profit in November?").action == "MISSING DATA")
    with patch(__name__ + ".check_data_quality", side_effect=ValueError("bad orders")):
        expect("invalid sales stop the review", agent.reply(DEMO).action == "STOP")
    expect("unchanged data", inputs() == original)
    for label, ok in tests:
        print("PASS" if ok else "FAIL", label)
    if not all(ok for _, ok in tests):
        raise SystemExit("Results differ from the original exercise.")
    print(f"{len(tests)}/{len(tests)} integration checks passed.")


def main():
    parser = argparse.ArgumentParser(description="Sales chat and simulated pricing reviews.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("question", nargs="?")
    group.add_argument("--demo", action="store_true", help="Run the INR 500 example.")
    group.add_argument("--check", action="store_true", help="Test the integrated exercise.")
    parser.add_argument("--save", action="store_true", help="Save a one-off recommendation as HTML.")
    parser.add_argument("--live", action="store_true", help="Use local AI for supported general sales reviews.")
    args = parser.parse_args()
    if args.save and not (args.demo or args.question):
        parser.error("Use --save with --demo or a quoted question.")
    if args.check:
        check()
        return 0
    agent = Analyst(live=args.live)
    if args.demo or args.question:
        question = DEMO if args.demo else args.question
        show(question)
        answer = agent.reply(question)
        display(answer)
        if answer.action in ("STOP", "CLARIFY", "UNSUPPORTED", "MISSING DATA"):
            return 1
        if args.save:
            saved = agent.reply("/save")
            display(saved)
            return int(saved.action != "SAVED")
        return 0
    show("Ask a sales question or try this example.")
    show(DEMO)
    show("Then try 'What if the limit is 300?'  /last  /save  /clear  /exit")
    while True:
        text = input("\nYou> ").strip()
        if text.casefold() in ("/exit", "/quit", "exit"):
            return 0
        if text:
            display(agent.reply(text))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (EOFError, KeyboardInterrupt):
        print("\nSession ended.")
