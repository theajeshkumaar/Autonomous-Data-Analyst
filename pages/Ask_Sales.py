"""Step 20. Save this file as pages/Ask_Sales.py under the project root.
From the project root, run: python -m streamlit run dashboard.py

This page uses a small English vocabulary. It never runs the question as SQL.
For ordinary questions, read parse_question(), build_sql() and answer().
For revenue investigations, start at diagnose_question().
"""
import calendar
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from html import escape

import pandas as pd

from data_cleaner import FIELDS, SOURCE, clean_sales
from sales_insights import money
from sales_intent import (MODEL, REPORTS, EXAMPLES_AI, ModelError, classify, filter_defaults,
                          outside_scope, period_choices, period_label, propose_period,
                          report_intro, run_review)
from revenue_diagnostics import amount, investigate, month_label, narrative


# One row in this project represents one order. Only completed orders count.
DIMENSIONS = {"city": "city", "category": "category", "product": "product",
              "month": "substr(order_date, 1, 7)"}
METRICS = {
    "revenue": ("Revenue", "SUM(quantity * unit_price)", r"revenue|sales"),
    "orders": ("Completed orders", "COUNT(*)", r"order count|orders?"),
    "units": ("Units sold", "SUM(quantity)", r"units?(?: sold)?|quantity(?: sold)?"),
    "aov": ("Average order value", "AVG(quantity * unit_price)", r"average order value|avg order value|aov"),
}
EXAMPLES = [
    "Why did revenue decrease in November?",
    "Why did revenue increase in October?",
    "What was the revenue in October 2026?",
    "Show revenue by month",
    "Which city had the most revenue in November?",
    "How many orders were completed in Coimbatore in October?",
    "Show units sold by product in Electronics",
    "Average order value by category in November",
]


@dataclass
class Question:
    metric: str
    group: str | None
    filters: dict
    rank: str = ""


def parse_question(question, sales):
    """Recognise a metric, an optional breakdown and exact names in the file."""
    text = " ".join(question.lower().strip().rstrip("?.!").split())
    if not text or len(text) > 240:
        raise ValueError("Enter one short question about completed sales.")

    # Replace known phrases with spaces. Unrecognised words are checked at the end.
    def take(pattern):
        nonlocal text
        pattern = r"(?<!\w)(?:" + pattern + r")(?!\w)"
        found = re.findall(pattern, text)
        text = re.sub(pattern, " ", text)
        return found

    # A month without a year is safe only when exactly one year matches.
    filters = {}
    months = sorted(sales.order_date.str[:7].unique())
    aliases = {name.lower(): f"{i:02d}" for i in range(1, 13)
               for name in (calendar.month_name[i], calendar.month_abbr[i])}
    dates = take(r"\d{4}-\d{2}|(?:" + "|".join(aliases) + r")(?: \d{4})?")
    if len(dates) > 1:
        raise ValueError("Choose one month, or ask for revenue by month.")
    if dates:
        date = dates[0]
        if date[0].isdigit():
            options = [date] if date in months else []
        else:
            name, *year = date.split()
            options = [m for m in months if m[5:] == aliases[name] and (not year or m[:4] == year[0])]
        if len(options) != 1:
            raise ValueError("Please choose one available month, including its year. " + ", ".join(months))
        filters["month"] = options[0]

    for field in ("product", "city", "category"):
        for value in sorted(sales[field].unique(), key=len, reverse=True):
            if take(re.escape(value.lower())):
                if field in filters:
                    raise ValueError(f"Please use one {field} filter at a time.")
                filters[field] = value

    # Recognise phrases like "by city" or "which city had the most revenue".
    text = " ".join(text.split())
    groups = take(r"(?:by|per|each|which|what) (city|category|product|month)")
    if take("monthly"):
        groups.append("month")
    if len(groups) > 1:
        raise ValueError("Please use one breakdown, such as by city.")
    group = groups[0] if groups else None
    high = take("highest|most|largest|maximum|top")
    low = take("lowest|least|smallest|minimum|fewest|bottom")
    if (high and low) or ((high or low) and not group):
        raise ValueError("Try asking which city had the highest revenue.")
    rank = "highest" if high else "lowest" if low else ""

    # Find AOV first, so the word "order" in the phrase is not counted twice.
    take("completed")
    text = " ".join(text.split())
    found = [key for key in ("aov", "units", "orders", "revenue") if take(METRICS[key][2])]
    if len(found) != 1:
        raise ValueError("Ask for one measure at a time. Try revenue, orders, units sold or average order value.")

    take(r"what|how many|how much|show|me|the|is|was|were|in|for|of|from|during|at|"
         r"total|number|please|give|had|has|did|we|make|earn|earned|generate|generated|"
         r"there|recorded|received|placed|sold|our|can|you|get|list|tell")
    extra = " ".join(text.split())
    if extra:
        raise ValueError(f"I couldn't match “{extra}”. Check the names or try a suggested question.")
    return Question(found[0], group, filters, rank)


def build_sql(q):
    """SQL expressions come only from our dictionaries. Filter values stay separate."""
    metric_sql = METRICS[q.metric][1]
    columns = [f"{metric_sql} AS {q.metric}"]
    if q.metric != "orders":
        columns.append("COUNT(*) AS orders")
    if q.group:
        columns.insert(0, f"{DIMENSIONS[q.group]} AS {q.group}")
    sql = "SELECT " + ",\n       ".join(columns) + "\nFROM sales\nWHERE status = :status"
    params = {"status": "Completed", **q.filters}
    for key in q.filters:
        sql += f"\n  AND {DIMENSIONS[key]} = :{key}"
    if q.group:
        sql += "\nGROUP BY " + DIMENSIONS[q.group]
        if q.group == "month" and not q.rank:
            sql += "\nORDER BY month"
        else:
            direction = "ASC" if q.rank == "lowest" else "DESC"
            sql += f"\nORDER BY {q.metric} {direction}, {q.group}"
    return sql + ";", params


def verify(sales, q, rows):
    """Recalculate each displayed group using Pandas, independently of SQLite."""
    data = sales.loc[sales.status == "Completed"].copy()
    data["month"] = data.order_date.str[:7]
    for field, value in q.filters.items():
        data = data.loc[data[field] == value]
    groups = {k: frame for k, frame in data.groupby(q.group)} if q.group else {None: data}
    if len(groups) != len(rows):
        raise ValueError("Group counts differ. Results paused.")
    for row in rows:
        frame = groups[row[q.group] if q.group else None]
        sales_inr = int((frame.quantity * frame.unit_price).sum())
        expected = {"revenue": sales_inr, "orders": len(frame), "units": int(frame.quantity.sum()),
                    "aov": sales_inr / len(frame) if len(frame) else None}
        if row["orders"] != len(frame) or (len(frame) and row[q.metric] != expected[q.metric]):
            raise ValueError("SQL and Pandas disagree. Results paused.")


def answer(question, sales):
    q = parse_question(question, sales)
    sql, params = build_sql(q)
    with closing(sqlite3.connect(":memory:")) as db:
        sales[FIELDS].to_sql("sales", db, index=False)
        db.execute("PRAGMA query_only = ON")
        db.row_factory = sqlite3.Row
        rows = [dict(r) for r in db.execute(sql, params)]
    verify(sales, q, rows)
    return q, sql, params, [r for r in rows if r["orders"]]


def display_value(value, metric):
    if metric == "revenue":
        return money(value)
    if metric == "aov":
        return f"₹{value:,.2f}"
    return f"{value:,}"


def choose(text):
    import streamlit as st

    st.session_state.pop("ai_review", None)
    st.session_state["sales_question"] = text


def diagnose_question(question, clean):
    """Recognise a request to investigate, then reuse Step 18 to read its filters."""
    text = " ".join(question.lower().strip().rstrip("?.!").split())
    start = re.match(r"^(?:why|explain|what caused|what drove)\b", text)
    if not start:
        return None  # A normal question continues through the original SQL route.

    text = text[start.end():].strip()
    down = r"\b(?:decrease[ds]?|decreasing|drop|dropped|dropping|decline[ds]?|fall|fell|fallen|lower|down)\b"
    up = r"\b(?:increase[ds]?|increasing|rise|rose|risen|grow|grew|growth|higher|up)\b"
    if re.search(down, text) and re.search(up, text):
        raise ValueError("Please ask about one revenue change at a time.")
    expected = ("decrease" if re.search(down, text) else "increase" if re.search(up, text) else "")
    text = re.sub(down + "|" + up + r"|\b(?:change[ds]?|go|went|my|are)\b", " ", text)
    text = " ".join(text.split())
    if not re.search(r"\b(?:sales|revenue)\b", text):
        raise ValueError("This investigation compares sales revenue. Try ‘Why did revenue change in November?’")

    # A named comparison can override the automatic previous-calendar-month rule.
    names = [s.lower() for s in list(calendar.month_name)[1:] + list(calendar.month_abbr)[1:]]
    date = r"(?:\d{4}-\d{2}|(?:" + "|".join(names) + r")(?: \d{4})?)"
    pair = re.search(r"\bfrom (" + date + r") to (" + date + r")\b", text)
    earlier = None
    if pair:
        baseline = pair[1]
        text = text[:pair.start()] + pair[2] + text[pair.end():]
    else:
        pair = re.search(r"\b(?:compared to|compared with|vs|versus) (" + date + r")\b", text)
        if pair:
            baseline = pair[1]
            text = text[:pair.start()] + text[pair.end():]
    if pair:
        earlier = parse_question("revenue in " + baseline, clean).filters["month"]

    q = parse_question(text, clean)
    later = q.filters.get("month")
    if q.metric != "revenue" or q.group or not later:
        raise ValueError("Name a month and a revenue change. Try ‘Why did revenue fall in November?’")
    filters = {k: v for k, v in q.filters.items() if k != "month"}
    return investigate(clean, later, filters, earlier, expected)


def show_diagnosis(r, intro=None, overview=False):
    """Summarise the change first. Leave the detailed evidence available for inspection."""
    import streamlit as st

    lines = narrative(r)
    intro = intro or []
    if r["expected"] and r["expected"] != r["direction"]:
        actual = "no change" if not r["delta"] else "an increase" if r["delta"] > 0 else "a decrease"
        assumption = "an increase" if r["expected"] == "increase" else "a decrease"
        st.info(f"The question assumes {assumption}. The completed orders show {actual}.")
    st.caption(lines[0])
    st.subheader(lines[1])
    lead = r["driver"]
    net = r["delta"]
    if len(r["products"]) > 1 and int(lead.delta):
        def card(title, number, final=False):
            shade = "total" if final else ("loss" if number < 0 else "gain" if number > 0 else "")
            return (f'<div class="part {shade}"><span>{escape(title)}</span>'
                    f'<strong>{amount(number, True)}</strong></div>')
        st.markdown('<div class="bridge">' + card(str(lead["product"]), lead.delta)
                    + '<b>+</b>' + card("Other products", r["rest"]) + '<b>=</b>'
                    + card("Net change", net, True) + '</div>', unsafe_allow_html=True)

    story, by_product, by_category, query = st.tabs(["Findings", "Products", "Categories", "SQL"])
    first, last = r["months"]
    names = [month_label(m) for m in (first, last)]
    with story:
        for sentence in intro:
            st.write(sentence)
        if overview:
            comparison = {"Metric": ["Revenue", "Completed orders", "Units sold", "Avg. order value"]}
            for label, (_, row) in zip(names, r["monthly"].iterrows()):
                orders = int(row.orders)
                comparison[label] = [money(row.revenue), str(orders), str(row.units),
                                     amount(int(row.revenue) / orders) if orders else "N/A"]
            st.dataframe(pd.DataFrame(comparison), hide_index=True, width="stretch")
        for sentence in lines[2:-1]:
            st.write(sentence)
        st.caption(lines[-1])
        st.download_button("Download findings", "\n\n".join(lines[:2] + intro + lines[2:]) + "\n",
                           f"revenue_{first}_to_{last}.txt", "text/plain", on_click="ignore")

    def breakdown(table, field):
        items = []
        for _, row in table.iterrows():
            item = {field.capitalize(): row[field], names[0]: money(row.before),
                    names[1]: money(row.after), "Change": amount(row.delta, True)}
            if field == "product":
                item["Category"] = row.category
            items.append(item)
        st.dataframe(pd.DataFrame(items), hide_index=True, width="stretch")

    with by_product:
        breakdown(r["products"], "product")
        st.markdown("**Units and average price per unit**")
        st.caption("Each arrow runs from " + names[0] + " to " + names[1] + ".")
        effects = []
        for _, row in r["products"].iterrows():
            effects.append({"Product": row["product"], "Units": f"{row.units0} → {row.units1}",
                            "Price": f"{amount(row.price0)} → {amount(row.price1)}",
                            "Unit effect": amount(row.volume, True),
                            "Price effect": amount(row.price, True), "Category": row.category})
        st.dataframe(pd.DataFrame(effects), hide_index=True, width="stretch")
        st.caption("Unit effect = change in units × earlier average price. Price effect = change "
                   "in average price × later units. Prices are weighted by units. N/A means no "
                   "observed price in one month. Effects are rounded to the nearest paise for display.")
    with by_category:
        breakdown(r["categories"], "category")
        st.caption("Categories include their products. Each table separately sums to the same net change.")
    with query:
        st.code(r["sql"], language="sql")
        st.text("  ·  ".join(f"{k} = {v}" for k, v in r["params"].items()))
        st.write("SQL groups completed orders by month, category and product. Pandas checks each group "
                 "against the cleaned rows, then compares the two months.")
    st.caption("Checked in Pandas  ·  Product and category changes match total revenue.")


def review_ai(question, clean, *, submitted=False):
    """Ask the model once. Form edits and data calculations remain local to Python."""
    import streamlit as st

    state = st.session_state
    if submitted:
        state.pop("ai_review", None)
        if not question.strip():
            st.warning("Please enter a sales question.")
            return
        if outside_scope(question):
            st.info("This page compares completed sales. Profit needs cost data. Refunds, forecasts "
                    "and customer-level questions need a separate analysis.")
            return
        with st.spinner("Interpreting the question on this computer…"):
            message = ""
            try:
                suggestion = classify(question)
            except ModelError as exc:
                message, suggestion = str(exc), None
        state["ai_round"] = state.get("ai_round", 0) + 1
        state["ai_review"] = (question, suggestion, message)

    review = state.get("ai_review")
    if not review or review[0] != question:
        return
    _, suggestion, message = review
    months, pairs = period_choices(clean)
    if not pairs:
        st.info("This analysis requires at least two months of data.")
        return
    period, date_note = propose_period(question, months)
    options, defaults = filter_defaults(question, clean)
    prefix = "ai_" + str(state["ai_round"]) + "_"
    with st.container(border=True):
        if message:
            st.warning(message + " You can also select a report manually.")
        elif suggestion == "unsupported":
            st.info("The model could not match this question. Choose a report only if it fits.")
        else:
            st.markdown(f"**Review the suggestion** &nbsp; · &nbsp; {MODEL}")
        reports = list(REPORTS)
        report_box, date_box = st.columns(2)
        kind = report_box.selectbox("Report", reports, format_func=REPORTS.get, key=prefix+"type",
                            index=reports.index(suggestion) if suggestion in REPORTS else None,
                            placeholder="Select a report")
        if kind == "orders_vs_revenue":
            st.caption("‘Earning less’ is interpreted as lower sales revenue. This file has no cost data for profit.")
        elif kind == "performance":
            st.caption("Review revenue, completed orders, units sold and average order value.")
        pair = date_box.selectbox("Comparison", pairs, format_func=period_label, key=prefix+"pair",
                            index=pairs.index(period) if period in pairs else None,
                            placeholder="Choose two months")
        if not pair:
            st.info(date_note)
        selected = {}
        filters_box, button_box = st.columns([1.4, 1])
        with filters_box.expander("Edit filters"):
            for field, names in options.items():
                items = [None] + names
                v = st.selectbox(field.capitalize(), items, index=items.index(defaults.get(field)),
                                 format_func=lambda name: name or "All", key=prefix+field)
                if v is not None:
                    selected[field] = v
        st.caption("Scope · " + (" / ".join(selected.values()) or "All cities, categories and products"))
        run = button_box.button("Run analysis", key=prefix+"go", type="primary", width="stretch",
                                disabled=not (kind and pair))
        if not run:
            return
    r = run_review(clean, kind, pair, selected)
    intro = report_intro(kind, r)
    show_diagnosis(r, intro=intro, overview=kind == "performance")


def render():
    import streamlit as st

    st.set_page_config(page_title="Ask Sales", page_icon="🔎", layout="wide")
    st.markdown("""
    <style>
    .block-container {max-width:1330px;padding-top:3.9rem}
    [data-testid="stForm"] button[kind*="Primary"], [data-testid="stBaseButton-primary"]{
      background-color:#087965; border-color:#087965; color:white}
    @media(min-width:851px) and (max-width:1150px) {
      .block-container {padding-left:2rem;padding-right:2rem}
    }
    .eyebrow{color:#148875;font-weight:700;letter-spacing:1.5px;font-size:.78rem}
    .answer{background:#123a45;color:white;border-radius:15px;padding:22px 25px;margin-bottom:14px}
    .answer strong{display:block; font-size:2.1rem;line-height:1.3;margin:.28rem 0}
    .answer small {font-size:.91rem;color:#b0e9db;font-weight:600}
    .data-row{display:grid;grid-template-columns:1fr auto;gap:6px 16px;margin:12px 0}
    .track{grid-column:1/-1;background:#8598ae25;height:7px;border-radius:6px}
    .fill{background:#0a8b75;height:7px;border-radius:6px}
    .bridge{display:grid;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr) auto minmax(0,1fr);
            gap:13px;align-items:center;margin:2px 0 10px}
    .bridge>b{font-size:1.25rem;opacity:.6}
    .part{padding:16px 18px;border:1px solid #8294a442;border-radius:12px;overflow-wrap:anywhere}
    .part span{font-size:.94rem;font-weight:550}
    .part strong{display:block;font-size:clamp(1.35rem,2vw,1.8rem);letter-spacing:-.5px;margin-top:4px}
    .bridge .total{background:#123a45;color:white}
    .bridge .loss{background:#fff1ed;color:#9c3926}
    .bridge .gain{background:#e4f7f0;color:#076451}
    @media(max-width:1100px){.bridge{gap:5px}.part{padding:9px}.part span{font-size:.8rem}
    .part strong{font-size:1.1rem}}
    @media(max-width:850px){.bridge{display:flex;flex-direction:column;gap:5px}.bridge>b{display:none}
    .part{width:100%;display:flex;align-items:center;justify-content:space-between}}
    </style>""", unsafe_allow_html=True)
    st.markdown('<div class="eyebrow">SALES EXPLORER &nbsp; / &nbsp; SQL + LOCAL AI</div>', unsafe_allow_html=True)
    st.title("Ask Sales")
    st.write("Use **Ask** for direct questions or **Ask AI** for a monthly sales review.")
    try:
        raw = pd.read_csv(SOURCE, dtype="string", keep_default_na=False,
                          skip_blank_lines=False, encoding="utf-8-sig")
        clean, review, _ = clean_sales(raw)
    except (ValueError, OSError, KeyError, OverflowError) as error:
        st.error(f"Check the sales file. {error}")
        return
    if not review.empty:
        st.warning(f"{len(review)} rows need review. Answers are paused until the data is checked.")
        st.dataframe(review, hide_index=True)
        return
    if clean.empty:
        st.info("There are no orders to analyse.")
        return

    with st.sidebar:
        st.subheader("Try with Ask AI")
        for example in EXAMPLES_AI:
            st.button(example, on_click=choose, args=(example,), width="stretch")
        st.subheader("Try with Ask")
        for example in EXAMPLES:
            st.button(example, on_click=choose, args=(example,), width="stretch")
        st.caption("This page uses data/sales.csv. Include your filters in the question. "
                   "Dashboard selections and uploads stay on the other page.")
    if "sales_question" not in st.session_state:
        choose(EXAMPLES[0])
    with st.form("ask"):
        question = st.text_input("Sales question", key="sales_question", max_chars=240)
        normal, ai = st.columns(2)
        normal_submit = normal.form_submit_button("Ask", width="stretch")
        ai_submit = ai.form_submit_button("Ask AI", type="primary", width="stretch")
    if normal_submit:
        st.session_state.pop("ai_review", None)
    if ai_submit or st.session_state.get("ai_review", (None,))[0] == question:
        try:
            review_ai(question, clean, submitted=ai_submit)
        except (ValueError, sqlite3.Error, OverflowError) as error:
            st.warning(str(error))
        return
    st.caption("Ask AI sends only your question and fixed instructions to local Ollama. "
               "SQL and Pandas calculate the figures after you review the choices.")

    with st.expander("Available filters and question formats"):
        st.write("Choose revenue, orders, units sold or average order value. "
                 "Add a city, category, product or month. Use ‘by city’ or ‘by month’ to group results.")
        for key in ("city", "category", "product"):
            st.text(key.capitalize() + "  ·  " + ", ".join(sorted(clean[key].unique())))
        st.text("Month  ·  " + ", ".join(sorted(clean.order_date.str[:7].unique())))
        st.caption("Ask why revenue changed in a month, optionally for one city, category or product. "
                   "The default comparison is the previous calendar month. You can also say "
                   "‘Why did revenue change from September to November?’ Answers use the sales records and a fixed set of rules.")

    try:
        if question in EXAMPLES_AI:
            st.info("Click Ask AI to interpret this question, then review the months before running.")
            return
        report = diagnose_question(question, clean)
        if report is not None:
            show_diagnosis(report)
            return
        q, sql, params, rows = answer(question, clean)
    except (ValueError, sqlite3.Error, OverflowError) as error:
        st.warning(str(error))
        return

    result, explain = st.columns([1, 1], gap="large")
    with result:
        st.subheader("Answer")
        if not rows:
            st.info("No completed orders matched. Try a different filter.")
        else:
            label = METRICS[q.metric][0]
            if q.group:
                label += " by " + q.group
            first = rows[0][q.metric]
            scope = " · ".join(q.filters.values()) or "All available months and locations"
            if q.group and (q.rank or q.group != "month"):
                leaders = [r[q.group] for r in rows if r[q.metric] == first]
                label = (q.rank or "highest").capitalize() + " " + label.lower()
                scope = ", ".join(leaders) + "  ·  " + scope
            elif q.group == "month":
                scope = "Latest month " + rows[-1]["month"] + "  ·  " + scope
                first = rows[-1][q.metric]
            st.markdown(f'<div class="answer"><small>{escape(label)}</small>'
                        f'<strong>{display_value(first, q.metric)}</strong>{escape(scope)}</div>',
                        unsafe_allow_html=True)
            if q.group:
                peak = max(r[q.metric] for r in rows) or 1
                for r in rows:
                    pct = 100 * r[q.metric] / peak
                    st.markdown(f'<div class="data-row"><span>{escape(r[q.group])}</span>'
                                f'<b>{display_value(r[q.metric],q.metric)}</b>'
                                f'<div class="track"><div class="fill" style="width:{pct:.2f}%"></div>'
                                '</div></div>', unsafe_allow_html=True)
            count = sum(r["orders"] for r in rows)
            st.caption(f"Checked in Pandas  ·  {count:,} completed orders across the full result")

    with explain:
        st.subheader("Generated SQL")
        st.code(sql, language="sql")
        st.caption("Values used for the named parameters")
        st.text("   ·   ".join(f"{k} = {v}" for k, v in params.items()))
        notes = {"revenue": "SUM adds quantity × unit price across the matching orders.",
                 "orders": "COUNT(*) counts rows. Each row represents one order.",
                 "units": "SUM adds the quantities. One order can contain multiple units.",
                 "aov": "AVG averages the order totals. Each total is quantity × unit price."}
        st.write(notes[q.metric])
        if q.group:
            st.write(f"GROUP BY produces one result per {q.group} with completed orders.")
        elif "month" in q.filters:
            st.write("substr takes the first seven characters of each date to match the year and month.")


if __name__ == "__main__":
    render()
