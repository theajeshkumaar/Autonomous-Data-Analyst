"""Read-only Q&A about simulated pricing decisions, for Python 3.10+.

Put this file next to decision_report.py and sales_rag.py. Examples:
    python ask_decision.py --live
    python ask_decision.py "Why did the decision change?"
    python ask_decision.py "What if sales drop by 2 units?"

Python checks the saved reports and calculates the facts. With --live the
project's local Qwen connection selects evidence IDs. Nothing writes to
sales.csv, the pricing model, or report history.
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass
from decimal import Decimal
from html import unescape
from pathlib import Path

HISTORY = Path(__file__).resolve().parent / "outputs" / "history"
META = '<meta name="decision-history" content="'
EXAMPLES = (
    "Why did the decision change?",
    "Why was the 5% discount preferred?",
    "What if sales drop by 2 units?",
    "Which offer carries the lowest risk?",
    "Did actual customer demand improve?",
)


def money(paise):
    value = abs(paise)
    return f"{'-' if paise < 0 else ''}₹{value // 100:,}.{value % 100:02d}"


def paise(text):
    value = Decimal(text.strip().replace("−", "-").replace("₹", "").replace(",", "")) * 100
    if not value.is_finite() or value != int(value):
        raise ValueError("Invalid currency.")
    return int(value)


def units(n):
    return f"{n} unit" if n == 1 else f"{n} units"


def check(ok):
    if not ok:
        raise ValueError("Inconsistent saved figures.")


@dataclass(frozen=True)
class Offer:
    discount: float
    price: int
    forecast: Decimal
    predicted_profit: int
    base: int   # Whole units in the original zero-drop test


@dataclass(frozen=True)
class Run:
    path: Path
    product: str
    drop: int
    target: int
    cost: int
    fixed: int
    offers: tuple
    focus: Offer
    passed: bool

    @property
    def decision(self):
        return "REVIEW FOR PILOT" if self.passed else "HOLD"

    def test(self, offer, drop=None):
        """The original policy requires strictly positive profit and target revenue."""
        n = max(0, offer.base - (self.drop if drop is None else drop))
        sales = n * offer.price
        profit = sales - n * self.cost - self.fixed
        return n, sales, profit, profit > 0 and sales >= self.target

    def minimum(self, offer):
        margin = offer.price - self.cost
        if margin <= 0:
            return None
        return max(self.fixed // margin + 1, (self.target + offer.price - 1) // offer.price)

    def passing(self, drop):
        return sorted((o for o in self.offers if self.test(o, drop)[3]),
                      key=lambda o: self.test(o, drop)[2], reverse=True)

    def same_result(self, other):
        return (self.product, self.drop, self.target, self.cost, self.fixed,
                self.offers, self.focus, self.passed) == (
                    other.product, other.drop, other.target, other.cost, other.fixed,
                    other.offers, other.focus, other.passed)


def read_report(path):
    """Read only saved text. Check the zero-drop and default tables against each other."""
    page = path.read_text(encoding="utf-8-sig")
    if META not in page:
        if "decision-history" in page:
            raise ValueError("Unrecognised summary format.")
        return None  # A report from before the history feature
    item = json.loads(unescape(page.split(META, 1)[1].split('"', 1)[0]))
    product, drop = item["product"], item["drop"]
    check(isinstance(product, str) and product.isprintable() and 0 < len(product) < 150)
    check(type(drop) is int and drop >= 0 and type(item["passes"]) is bool)
    check(f"<h1>{product} pricing review</h1>" in unescape(page))
    check(re.findall(r'<article [^>]*data-case="(\d+)">', page) == [str(drop)])
    costs = re.search(r"Variable cost (₹[0-9,.]+) per unit · Fixed cost (₹[0-9,.]+)\. ", page)
    check(costs is not None)
    cost, fixed = map(paise, costs.groups())

    def table(d):
        part = page.split(f'data-case="{d}"', 1)[1].split("</article>", 1)[0]
        match = re.search(r"at least (₹[0-9,.]+) in revenue", part)
        check(match is not None)
        rows = []
        for attrs, raw in re.findall(r"<tr([^>]*)>(.*?)</tr>", part.split("<tbody>", 1)[1], re.S):
            cells = re.findall(r"<t[hd](?: [^>]*)?>(.*?)</t[hd]>", raw, re.S)
            check(len(cells) == 9)
            rows.append(('class="focus"' in attrs, [re.sub(r"<[^>]*>", "", c).strip() for c in cells]))
        check(rows and sum(flag for flag, _ in rows) == 1)
        return paise(match[1]), rows

    target, rows = table(drop)
    target0, base_rows = table(0)
    check(target == target0 and len(rows) == len(base_rows))
    offers, focus = [], None
    for (_, initial), (chosen, cells) in zip(base_rows, rows):
        check(initial[:5] == cells[:5])
        rate = float(cells[0].rstrip("%"))
        price, forecast = paise(cells[1]), Decimal(cells[2])
        forecast_rev, forecast_profit = paise(cells[3]), paise(cells[4])
        base = int(initial[5])
        check(0 <= rate <= 100 and price > 0 and base >= 0 and forecast.is_finite() and forecast >= 0)
        # Forecast demand is shown to two decimals, but money uses the full prediction.
        check(abs(forecast - base) <= Decimal("0.506"))
        check(abs(forecast_rev - price * forecast) <= Decimal(price) / 200 + 1)
        margin = price - cost
        check(abs(forecast_profit - (margin * forecast - fixed)) <= Decimal(abs(margin)) / 200 + 1)
        # The two amounts should describe the same unrounded demand to within half a paisa each.
        check(2 * abs(price * (forecast_profit + fixed) - margin * forecast_rev) <= price + abs(margin))
        offer = Offer(rate, price, forecast, forecast_profit, base)
        for reduction, row in ((0, initial), (drop, cells)):
            n = max(0, base - reduction)
            rev, profit = n * price, n * margin - fixed
            check((n, rev, profit) == (int(row[5]), paise(row[6]), paise(row[7])))
            label = ("Loss" if profit < 0 else "Break-even" if profit == 0 else
                     "Below target" if rev < target else "Pass")
            check(row[8] == label)
        if chosen:
            focus = offer
        offers.append(offer)
    check(len({o.discount for o in offers}) == len(offers))
    run = Run(path, product, drop, target, cost, fixed, tuple(offers), focus, item["passes"])
    allowed = run.passing(drop)
    n, rev, profit, passed = run.test(focus)
    check(focus.discount == item["discount"] and profit == item["profit_paise"])
    check(passed == run.passed == bool(allowed))
    if allowed:
        check(profit == run.test(allowed[0])[2])
    else:
        check(focus.predicted_profit == max(o.predicted_profit for o in offers))
    for key, value in (("units", n), ("revenue_paise", rev), ("price_paise", focus.price),
                       ("target_paise", target), ("forecast_profit_paise", focus.predicted_profit)):
        check(key not in item or item[key] == value)
    return run


def history(folder=HISTORY):
    """Use the latest two distinct results for one product, as the dashboard does."""
    latest = duplicate = None
    for path in sorted(folder.glob("decision_report_*.html"), reverse=True):
        if not re.fullmatch(r"decision_report_\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d_\d{6}(?:_\d+)?", path.stem):
            continue
        try:
            record = read_report(path)
        except (OSError, ValueError, IndexError, KeyError, TypeError, ArithmeticError) as exc:
            raise ValueError(f"Cannot verify {path.name}. Check that saved report before using its figures.") from exc
        if record is None:
            continue
        if latest is None:
            latest = record
        elif record.product == latest.product:
            if not record.same_result(latest):
                return latest, record
            duplicate = duplicate or record
    if latest is None:
        raise ValueError("No saved decisions found in outputs/history. Run python recommendation_checked.py first.")
    return latest, duplicate


def test_line(run, offer, drop):
    n, revenue, profit, _ = run.test(offer, drop)
    diff = revenue - run.target
    gap = ("exactly on target" if not diff else
           f"{money(abs(diff))} {'above' if diff > 0 else 'below'} the {money(run.target)} target")
    return (f"At {offer.discount:g}% off, {units(n)} {'brings' if n == 1 else 'bring'} in {money(revenue)}, "
            f"{gap}. Test profit is {money(profit)}.")


def compare(now, old):
    if old is None:
        return ("Only one saved decision is available for this product. A comparison needs two runs.", {})
    if now.same_result(old):
        return ("Both saved runs have the same tested figures and decision.", {})
    a, b = old.test(old.focus), now.test(now.focus)
    change = b[2] - a[2]
    change_text = ("stayed the same" if not change else
                   f"{'increased' if change > 0 else 'decreased'} by {money(abs(change))}")
    transition = (f"The decision stayed at {now.decision}." if now.passed == old.passed else
                  f"The decision changed from {old.decision} to {now.decision}.")
    line = transition
    if old.focus.discount == now.focus.discount:
        line += f" Both runs assessed the {now.focus.discount:g}% discount."
    line += f"\nTest profit {change_text}, from {money(a[2])} to {money(b[2])}."
    if old.drop != now.drop:
        line += (f"\nThe assumed shortfall changed from {units(old.drop)} to {units(now.drop)}. "
                 f"Simulated sales went from {a[0]} to {units(b[0])}.")
    else:
        line += f" Both tests used a drop of {units(now.drop)}."
    if old.focus.discount != now.focus.discount:
        line += f" The assessed discount also changed from {old.focus.discount:g}% to {now.focus.discount:g}%."
    if (old.target, old.cost, old.fixed) != (now.target, now.cost, now.fixed):
        line += " The revenue target or cost assumptions also changed."
    forecast = (f"Forecast profit stayed at {money(now.focus.predicted_profit)}."
                if old.focus.predicted_profit == now.focus.predicted_profit else
                f"Forecast profit changed from {money(old.focus.predicted_profit)} to {money(now.focus.predicted_profit)}.")
    line += " " + forecast
    facts = {"latest_check": "Latest run - " + test_line(now, now.focus, now.drop),
             "earlier_check": "Earlier run - " + test_line(old, old.focus, old.drop),
             "rule": rule(now)}
    if (old.cost, old.fixed, old.focus.price) == (now.cost, now.fixed, now.focus.price) and a[0] != b[0]:
        facts["margin"] = (f"Each unit contributes {money(now.focus.price - now.cost)} after variable costs. "
                           f"The difference was {units(abs(a[0] - b[0]))}.")
    return line, facts


def rule(run):
    return f"An offer must earn a positive profit and at least {money(run.target)} in revenue."


def selection(run, rate=None):
    chosen = run.focus
    offer = next((o for o in run.offers if o.discount == rate), None) if rate is not None else chosen
    if offer is None:
        return ("That discount was not tested in this report.", {})
    passed = run.test(offer)[3]
    if not run.passed:
        reason = (f"HOLD. No offer passed both checks. {chosen.discount:g}% had the highest "
                  "forecast profit, but the test did not qualify it for a pilot.")
    else:
        qualifying = run.passing(run.drop)
        reason = (f"{chosen.discount:g}% was the only discount to pass both checks." if len(qualifying) == 1 else
                  f"{chosen.discount:g}% earned the highest test profit among the offers that passed both checks.")
        if not passed:
            reason += f" The {offer.discount:g}% option failed at least one check."
        elif offer != chosen:
            reason += f" The {offer.discount:g}% option also passed."
    lead = reason + " " + test_line(run, offer, run.drop)
    facts = {"rule": rule(run), "forecast": f"At {offer.discount:g}% off, forecast profit was {money(offer.predicted_profit)}."}
    minimum = run.minimum(offer)
    if minimum is not None:
        facts["threshold"] = (f"The {offer.discount:g}% offer needs at least {units(minimum)}. "
                              f"The rounded forecast was {units(offer.base)}.")
    rivals = [o for o in run.offers if o != offer]
    if rivals:
        other = max(rivals, key=lambda x: run.test(x)[2])
        facts["alternative"] = "For comparison - " + test_line(run, other, run.drop)
    return lead, facts


def risk_answer(run):
    margins = [(o.base - run.minimum(o), o) for o in run.offers if run.minimum(o) is not None]
    if not margins or max(n for n, _ in margins) < 0:
        return ("No tested offer clears both checks even at its rounded forecast.", {"rule": rule(run)})
    buffer = max(n for n, _ in margins)
    leaders = [o for n, o in margins if n == buffer]
    rates = " and ".join(f"{o.discount:g}%" for o in leaders)
    lead = (f"{rates} can tolerate the largest drop from forecast while passing both checks "
            f"({units(buffer)}). This buffer does not estimate the probability of a loss.")
    first = leaders[0]
    facts = {"minimum": f"At {first.discount:g}% off, at least {units(run.minimum(first))} are needed out of {first.base} forecast sales.",
             "next_drop": f"With a drop of {units(buffer + 1)}, no tested offer passes both checks.",
             "rule": rule(run)}
    return lead, facts


def stress(run, drop, rate=None):
    offer = next((o for o in run.offers if o.discount == rate), None) if rate is not None else run.focus
    if offer is None:
        return ("That discount was not tested in this report.", {})
    allowed = run.passing(drop)
    result = (f"{allowed[0].discount:g}% qualifies for pilot review." if allowed else
              "HOLD. No discount passes both checks.")
    lead = (f"Testing a total drop of {units(drop)} from the rounded forecast. {result}\n"
            + test_line(run, offer, drop))
    return lead, {"rule": rule(run), "starting_point": f"The {offer.discount:g}% option starts at {units(offer.base)} after rounding.",
                  "saved_test": "For comparison, the saved test used a drop of " + units(run.drop) + "."}


def explain(question, now, old):
    """Choose an analysis. Keep any numeric scenario inputs explicit."""
    q = " ".join(question.lower().split())
    if len(q) > 350:
        raise ValueError("Please ask one short question at a time.")
    products = ("headphone", "speaker", "notebook", "desk lamp", "mouse",
                "bottle", "organiser", "organizer", "laptop", "keyboard", "earbud")
    if (any(name in q and name not in now.product.lower() for name in products)
            or re.search(r"\b(city|chennai|coimbatore|madurai|salem|category)\b", q)):
        return (f"This analysis covers {now.product} across the full pricing scenario only.", {}), False
    if re.search(r"\b(actual|really|real|customers?|inventory|stock|probability|likelihood|guarantee)\b", q):
        return ("These reports simulate demand. They cannot establish actual customer demand, "
                "inventory, causes or probabilities. Check observed orders and stock records.", {}), False

    q = re.sub(r"\bpercent(?:age)?\b", "%", q)
    rates = re.findall(r"([+-]?\d+(?:\.\d+)?)\s*%", q)
    if len(rates) > 1:
        raise ValueError("Ask about one tested discount at a time.")
    rate = float(rates[0]) if rates else None
    if re.search(r"\b(no|zero|without a) discount\b|full price", q):
        rate = 0
    if re.search(r"(?:drop|fall|decrease|decline|down|lower|below)\w*\s+(?:by\s+)?\d+(?:\.\d+)?\s*%|%\s+(?:drop|decline|decrease|lower|fewer)", q):
        raise ValueError("Specify a sales shortfall in whole units. Percentages refer to discounts.")
    if re.search(r"\b(risk\w*|safer|safest|safety|resilient|buffer|cushion)\b", q):
        return risk_answer(now), False

    # 'Drop by 2 units' is measured from the forecast. 'Another 2' adds to the last test.
    for i, word in enumerate("zero one two three four five six seven eight nine ten".split()):
        q = re.sub(rf"\b{word}\b(?=\s+(?:more |fewer |less |additional )?(?:unit|sale)s?\b)", str(i), q)
    scenario = re.search(r"\b(what if|what happens if|suppose|below forecast|further|fewer|shortfall|another|less than|stress test|simulate|sold only)\b", q)
    amount = re.search(r"([+-]?\d+(?:\.\d+)?)\s+(?:(?:more|fewer|less|additional)\s+)?(?:units?|sales?)\b", q)
    if scenario or amount:
        if amount:
            raw = amount[1]
            if not raw.isdigit() or len(raw) > 6 or re.search(r"\d,\d", q):
                raise ValueError("Use a whole number of units between 0 and 999999, without commas.")
            drop = int(raw)
            if re.search(r"\b(sell|sold|selling|reach|at|to)\s+(?:only\s+)?" + raw + r"\b", q) and not re.search(r"\b(fewer|less|below)\b", q):
                offer = now.focus if rate is None else next((o for o in now.offers if o.discount == rate), None)
                if not offer:
                    return ("That discount was not tested in this report.", {}), False
                n = drop
                if n > offer.base:
                    raise ValueError("This stress test only covers sales at or below the rounded forecast.")
                drop = offer.base - n
            elif re.search(r"\b(another|additional|extra|further)\b", q):
                drop += now.drop
            elif re.search(r"\b(more|increase\w*|rise\w*|gain\w*)\b", q) and "drop" not in q:
                raise ValueError("This test models a shortfall. Try 'What if sales drop by 2 units?'")
        elif re.search(r"\b(further|again|another|lower|decrease\w*|drop\w*|fall\w*|decline\w*)\b", q):
            if re.search(r"\d", re.sub(r"\d+(?:\.\d+)?\s*%", "", q)):
                raise ValueError("Write the number with its unit, for example 'drop by 2 units'.")
            drop = now.drop + 1
        elif rate is not None:
            return selection(now, rate), False
        else:
            raise ValueError("Try 'What if sales drop by 2 units?'")
        return stress(now, drop, rate), False
    if re.search(r"\b(chang\w*|compar\w*|different|difference|switch\w*|shift\w*|earlier|previous|improv\w*|moved|went from|from hold|from review)\b", q):
        return compare(now, old), True
    if rate is not None or re.search(r"\b(offer|discount|prefer\w*|selected|strategy|price|pricing|decision|summary|recommend\w*|profit|revenue|pilot|hold|forecast|target|threshold|minimum)\b", q):
        return selection(now, rate), False
    return ("I can explain the saved decision, a discount, a sales drop or the sales buffer. Type help for examples.", {}), False


def evidence(question, lead, facts, live):
    """Only allow the project's local Qwen model to select existing evidence."""
    fallback = list(facts)[:2]
    if not live or not facts:
        return fallback, "Python only"
    try:
        from sales_rag import ask_qwen, MODEL
        ids = ask_qwen({
            "scope": "Saved pricing decisions with simulated 30-day demand",
            "current_question": question,
            "verified_revenue": lead,
            "supporting_facts": facts,
        })
        if ids and all(isinstance(k, str) and k in facts for k in ids):
            return list(dict.fromkeys(ids))[:2], f"{MODEL} selected evidence. Python checked the numbers."
        reason = "no usable evidence selected"
    except ImportError:
        reason = "sales_rag.py or one of its imports is unavailable"
    except (ValueError, OSError, KeyError, TypeError, AttributeError, RuntimeError):
        reason = "Ollama unavailable or its response could not be validated"
    return fallback, f"Python only ({reason})"


def answer(question, live=False, folder=HISTORY):
    """Read fresh snapshots for each question. Never run a report or change one."""
    now, old = history(folder)
    (lead, facts), comparison = explain(question, now, old)
    ids, mode = evidence(question, lead, facts, live)
    lines = [f"{now.product} | SIMULATED DEMAND", lead]
    lines.extend("- " + facts[key] for key in ids)
    lines.extend(["", "Actual demand remains unverified.", f"Mode: {mode}",
                  f"Latest:  {now.path.name}"])
    if comparison and old is not None:
        lines.append(f"Earlier: {old.path.name}")
    return "\n".join(lines)


def show(text):
    try:
        print(text)
    except UnicodeEncodeError:
        print(text.replace("₹", "INR ").encode(sys.stdout.encoding or "ascii",
                                             errors="replace").decode(sys.stdout.encoding or "ascii"))


def main():
    parser = argparse.ArgumentParser(description="Explain saved pricing tests. Reads outputs/history.")
    parser.add_argument("--live", action="store_true", help="Use Qwen through sales_rag.py for evidence selection.")
    parser.add_argument("question", nargs="*", help="One question, or omit for chat mode.")
    args = parser.parse_args()
    interactive = not args.question
    query = " ".join(args.question).strip() or EXAMPLES[0]
    menu = "\n".join(f"{i}. {q}" for i, q in enumerate(EXAMPLES, 1))
    if interactive:
        show("ASK DECISION  |  Read-only report history\n" + query)
    while True:
        if query.lower() in ("exit", "quit", "q"):
            return 0
        if query.lower() in ("?", "help", "examples"):
            show(menu)
        elif query:
            if query in {str(i) for i in range(1, len(EXAMPLES) + 1)}:
                query = EXAMPLES[int(query) - 1]
                show(query)
            try:
                show(answer(query, live=args.live))
            except (ValueError, OSError) as exc:
                show(f"Could not answer. {exc}")
                if not interactive:
                    return 1
        if not interactive:
            return 0
        try:
            query = input("\nAsk a question, type help or exit > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
