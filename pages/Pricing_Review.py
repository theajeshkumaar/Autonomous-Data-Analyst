"""M4 | Pricing review for Sales explorer. Add this file to the existing pages folder.

From the project root:
    python -m streamlit run dashboard.py       (select Pricing Review)
    python pages/Pricing_Review.py             (standalone browser version)
    python pages/Pricing_Review.py --check     (offline checks)
The dashboard reads the original project CSVs and uses the Milestone 3 agent.
Running directly saves a timestamped snapshot in outputs/agent. No existing
reports, code, sales records or conversation memory are replaced.
"""
import argparse
import csv
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
import sys
import webbrowser

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if __name__ == "__main__" and "streamlit" not in sys.modules:
    sys.dont_write_bytecode = True

import agent_pricing as agent
from backtest_discount import backtest, DISCOUNTS, PRODUCT, MONTHS, FIXED_COST, VARIABLE_COST
from compare_discounts import compare, choose, money
from discount_policy import parse_rupees, recommend, worst_loss
from investigate_hold import closest, investigate as explain_hold, simulate
from recommendation_report import render
from revenue_diagnostics import investigate
from agent_tools import check_data_quality

LIMITS = (30000, 50000, 120000)  # Paise, including the two exercise limits.
ERRORS = agent.ERRORS + (ArithmeticError, csv.Error, ImportError, argparse.ArgumentTypeError)


def paise(value):
    return int(Decimal(value).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def scenario(limit, target, offers, snapshot):
    answer, brief, files = agent.review(limit)
    selected = recommend(offers, limit)
    focus = selected or closest(offers)
    expected = ("HOLD" if selected is None else
                "KEEP LIST PRICE" if not selected.discount else "REVIEW FOR PILOT")
    if files != snapshot or answer.action != expected:
        raise ValueError("The agent and dashboard disagree. Reload the source data.")
    if selected and selected.discount and answer.reason != f"{selected.discount}% off headphones":
        raise ValueError("The selected discounts disagree. Analysis paused.")
    row = dict(limit=limit, action=answer.action, selected=selected.discount if selected else None,
               focus=focus.discount if focus else None,
               eligible=[o.discount for o in offers if recommend([o], limit) is not None],
               report=render(brief), checks=list(brief.checks), alternatives=None)
    if not selected and focus:
        records, _, gap, floor, sales, costs = explain_hold(target, focus, limit)
        row["alternatives"] = dict(
            gap=gap, floor=floor, profit=sales.lowest, costProfit=costs.lowest,
            salesPass=sales.passed, costsPass=costs.passed,
            periods=[int(r.period) for r in records if r.profit < -limit])
    return row


def build(limit=50000):
    """Calculate a coherent snapshot. The browser only switches Python results."""
    if type(limit) is not int or not 0 <= limit <= 99999999999:
        raise ValueError("Enter a loss limit between 0 and 999999999.99 INR.")
    snapshot = agent.inputs()
    clean = check_data_quality()
    history = investigate(clean, MONTHS[1], earlier=MONTHS[0])
    target, offers = compare()
    baseline = next(o for o in offers if o.discount == 0)
    unconstrained = choose(offers)
    items = []
    for o in offers:
        goal, price, minimum, periods = backtest(o.discount)
        if goal != target or simulate(o.discount, target, price, periods) != o:
            raise ValueError("The detailed test rows do not match the comparison.")
        units, mae = agent.forecast(snapshot[1], o.discount)
        items.append(dict(
            off=o.discount, price=price, passed=o.passed, n=o.periods, minimum=minimum,
            forecast=round(float(units), 2), mae=round(float(mae), 2),
            mean=paise(o.average), diff=paise(o.average - baseline.average), loss=worst_loss(o),
            periods=[dict(id=r.period, units=r.sold, revenue=r.revenue, profit=r.profit,
                          passed=r.passed, reasons=list(r.failures)) for r in periods]))
    months = [dict(orders=int(r.orders), revenue=int(r.revenue)*100, units=int(r.units),
                   aov=paise(Decimal(int(r.revenue)*100)/int(r.orders)) if r.orders else None)
              for r in history["monthly"].itertuples()]
    products = [dict(name=str(r["product"]), before=int(r.before)*100, after=int(r.after)*100,
                     delta=int(r.delta)*100, earlier=int(r.units0), later=int(r.units1))
                for _, r in history["products"].iterrows()]
    if sum(p["delta"] for p in products) != months[1]["revenue"] - months[0]["revenue"]:
        raise ValueError("Product totals failed the revenue check.")
    scenarios = [scenario(k, target, offers, snapshot) for k in sorted(set((*LIMITS, limit)))]
    if snapshot != agent.inputs():
        raise ValueError("The CSVs changed while loading. Please try again.")
    return dict(limit=limit, scenarios=scenarios, offers=items, target=target,
                fixed=FIXED_COST, unitCost=VARIABLE_COST, product=PRODUCT,
                best=unconstrained.discount if unconstrained else None, months=months,
                products=products, rows=len(clean), rest=int(history["rest"])*100)


def page(data):
    # Encode data once. Dynamic labels are also escaped at display time in JS.
    payload = json.dumps(data, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    payload = payload.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    return TEMPLATE.replace("__PAYLOAD__", payload)


def local_highlights():
    """Optional local Qwen check, limited to historical sales evidence."""
    from sales_rag import ask_qwen
    evidence = agent.sales_review(check_data_quality(), MONTHS, {}).evidence
    facts = {f"F{i}": value for i, value in enumerate(evidence[1:], 1)}
    ids = ask_qwen({"question": "Why did revenue fall despite more orders in November 2026?",
                    "verified_revenue": evidence[0], "supporting_facts": facts})
    return [facts[key] for key in ids]


def streamlit_page():
    import streamlit as st
    import streamlit.components.v1 as components
    from sales_intent import MODEL

    st.set_page_config(page_title="Pricing review | Sales explorer", layout="wide",
                       initial_sidebar_state="collapsed")
    st.markdown("""<style>.block-container{padding:3.75rem 1rem 0;max-width:1520px}
    iframe[title="streamlit.components.v1.html"]{border-radius:16px}</style>""",
                unsafe_allow_html=True)
    with st.sidebar:
        st.subheader("Pricing review")
        st.caption("October to November 2026 · All cities · Practice sales and simulated demand")
        with st.form("custom_limit"):
            custom = st.text_input("Extra loss limit in INR", value="500", max_chars=12)
            st.form_submit_button("Apply limit")
        st.caption("Choose a preset on the page or add a custom amount here.")
    try:
        amount = parse_rupees(custom.strip())
        key = (agent.inputs(), amount)
        saved = st.session_state.get("m4_snapshot")
        if not saved or saved[0] != key:
            with st.spinner("Checking revenue, demand and all five offers..."):
                doc = page(build(amount))
            if agent.inputs() != key[0]:
                raise ValueError("Sales files changed. Reload the page.")
            st.session_state["m4_snapshot"] = (key, doc)
        else:
            doc = saved[1]
    except ERRORS as error:
        st.session_state.pop("m4_snapshot", None)
        st.error(f"Review paused. {error}")
        return
    with st.sidebar:
        st.download_button("Download interactive review", doc.encode("utf-8"),
                           "Pricing_Review.html", "text/html")
        st.divider()
        st.subheader("Local AI check")
        st.caption(f"Optional. Ask {MODEL} through your local Ollama service to pick supporting sales facts. Python decides eligibility.")
        if st.button("Ask Qwen about November"):
            try:
                with st.spinner("Checking the local model..."):
                    lines = local_highlights()
                if lines:
                    st.success("Qwen selected verified sales evidence.")
                    for line in lines:
                        st.write(line)
                else:
                    st.warning("The model skipped this question. Review the sales figures directly.")
            except ERRORS as error:
                st.warning(f"Local model unavailable. {error} Python results are still available.")
    components.html(doc, height=1090, scrolling=True)


def checks():
    data = build(35690)
    lookup = {s["limit"]: s for s in data["scenarios"]}
    info = {o["off"]: o for o in data["offers"]}
    hold, pilot = lookup[30000], lookup[50000]
    tests = [
        ("Five offers", tuple(info) == DISCOUNTS),
        ("20 unique test periods", sorted(p["id"] for o in info.values() for p in o["periods"]) == list(range(81, 101))),
        ("Verified sales change", sum(p["delta"] for p in data["products"]) == -6852500),
        ("Recovery target", data["target"] == 7512200),
        ("INR 500 review", pilot["selected"] == 10 and pilot["eligible"] == [10]),
        ("INR 300 hold", hold["action"] == "HOLD" and hold["selected"] is None),
        ("INR 1200 review", lookup[120000]["selected"] == 5),
        ("Loss exactly at cap", lookup[35690]["selected"] == 10),
        ("Recovery options", hold["alternatives"]["profit"] == 12220 and hold["alternatives"]["gap"] == 5690),
        ("Agent and report agree", "10% off headphones" in pilot["report"] and "HOLD" in hold["report"]),
        ("Forecast", info[10]["forecast"] == 42.5 and info[10]["mae"] == 3.08),
        ("Worst period", info[10]["loss"] == 35690 and info[10]["passed"] == 3),
    ]
    for name, ok in tests:
        print("PASS" if ok else "FAIL", name)
    if not all(ok for _, ok in tests):
        raise SystemExit("Dashboard checks differ from the original practice exercise.")
    print(f"{len(tests)}/{len(tests)} dashboard checks passed.")


def standalone():
    parser = argparse.ArgumentParser(description="Build the offline pricing dashboard.")
    parser.add_argument("--check", action="store_true", help="Run the original data checks.")
    parser.add_argument("--no-open", action="store_true", help="Save without opening the browser.")
    parser.add_argument("--max-loss", default="500", type=parse_rupees, help="Extra cap in rupees.")
    args = parser.parse_args()
    if args.check:
        checks()
        return
    print("Checking sales and simulated offers...")
    content = page(build(args.max_loss))
    folder = ROOT / "outputs" / "agent"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"Pricing_Review_{datetime.now():%Y%m%d_%H%M%S_%f}.html"
    with target.open("x", encoding="utf-8") as output:
        output.write(content)
    print("Dashboard saved:", target)
    if not args.no_open:
        webbrowser.open(target.as_uri())


TEMPLATE = r'''<!doctype html>
<html lang="en-IN">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pricing review · Sales explorer</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f6f8;color:#172f3c;font:14px/1.45 "Segoe UI",Arial,sans-serif;font-variant-numeric:tabular-nums;--t:#087969;--m:#566d7a;--r:#b54234;--line:#dfe7eb}button,select{font:inherit;color:inherit;cursor:pointer}button{padding:0;border:0;background:none}button:focus-visible,select:focus-visible{outline:3px solid #3395ca;outline-offset:3px}.wrap{width:94%;max-width:1272px;margin:auto}header{background:white;border-bottom:1px solid var(--line)}.row,nav,.brand,.top,.toolbar,.tag,.legend,.cta,.title,.meta{display:flex;align-items:center}.top{min-height:70px;gap:clamp(24px,5vw,76px)}.brand{font-size:20px;font-weight:700;letter-spacing:-.8px;gap:10px;white-space:nowrap}.mark{background:#103e47;border-radius:10px;width:35px;height:35px;padding:7px;display:block}.top nav{align-self:stretch;gap:26px;white-space:nowrap}nav button{height:100%;border-bottom:3px solid transparent;padding:4px 0 1px;color:var(--m);font-weight:600}nav button[aria-pressed=true]{color:var(--t);border-color:#07977f}nav button:hover{color:#101e26}.cta{gap:8px;border:1px solid #d6e1e5;color:#183946;padding:9px 15px;font-weight:600;font-size:13px;white-space:nowrap;letter-spacing:.05px;background:white;border-radius:9px;margin-left:auto;box-shadow:0 2px 3px #14374206}.cta:hover,.cap:hover{border-color:#5a8988;background:#f5faf9}.toolbar{flex-wrap:wrap;justify-content:space-between;gap:18px;margin:26px auto 21px}h1,h2,h3,p{margin:0}h1{font-size:30px;line-height:1.2;letter-spacing:-1.15px}h2{font-size:18px;letter-spacing:-.45px}h3{font-size:15px;letter-spacing:-.2px}.sub,small{color:var(--m);font-size:13px}.sub{margin-top:5px}.controls{display:flex;align-items:center;gap:14px}.control-label{font-size:13px;color:var(--m);font-weight:600}.seg{display:flex;align-items:center;background:white;border:1px solid #d5e0e5;gap:3px;padding:4px;border-radius:10px}.cap{padding:7px 15px;border-radius:7px;white-space:nowrap;font-weight:600;color:#526977;font-size:14px}.cap[aria-pressed=true]{background:#0b7065;color:white;box-shadow:0 2px 3px #14374220}.grid{display:grid;grid-template-columns:1.08fr 1fr;gap:18px}.card{background:white;border:1px solid var(--line);border-radius:16px;box-shadow:0 2px 4px #0c2b3504;min-width:0}.hero{background:linear-gradient(111deg,#103841 0%,#12444e 63%,#12685f);position:relative;overflow:hidden;padding:26px 28px;isolation:isolate;color:white;border:0;display:flex;flex-direction:column;justify-content:center;min-height:222px}.hero.hold{background:linear-gradient(111deg,#233446,#2e4154 65%,#456673)}.hero .tag{font-size:11px;letter-spacing:1.2px;text-transform:uppercase;font-weight:700;color:#a5f4df;gap:8px}.hero p{overflow-wrap:anywhere}.tag i,.dot{width:8px;height:8px;border-radius:50%;background:#54e1b9;display:inline-block}.hold .tag{color:#ffdda2}.hold .tag i{background:#ffbd5a}.hero h2{font-size:clamp(38px,4vw,52px);letter-spacing:-2px;margin:10px 0 6px;line-height:1.1}.hero p{font-size:14px;color:#dcf3f1;max-width:60%;line-height:1.5}.hero b{color:white}.hero .art{position:absolute;height:105%;width:43%;right:0;top:-1%;z-index:-1}.metrics{display:grid;grid-template-columns:1fr 1fr;gap:14px;min-width:0}.metric{padding:17px 21px;display:flex;flex-direction:column;justify-content:center}.metric .name{color:var(--m);font-weight:550;font-size:13px}.metric strong{overflow-wrap:anywhere;font-size:clamp(24px,2vw,30px);letter-spacing:-1.05px;line-height:1.15;display:block;margin:6px 0 5px}.metric small{font-size:12.5px}.pos{color:var(--t)}.neg{color:var(--r)}.section{margin-top:19px}.title{justify-content:space-between;gap:10px;padding:20px 23px 16px}.legend{gap:14px;color:var(--m);font-size:12px}.legend span{display:flex;align-items:center;gap:6px}.dot{border-radius:2px;background:#159b87}.dot.red{background:#ed917a}.scroll{overflow:auto;border-radius:0 0 16px 16px}table{border-collapse:collapse;white-space:nowrap;width:100%;font-size:14px;text-align:right}th,td{padding:13px 16px;border-bottom:1px solid #e9eef1}th{color:#506774;background:#f8fafb;font-weight:600;font-size:12px;padding-top:10px;padding-bottom:10px;border-top:1px solid #e7edf0}tbody tr:last-child td{border-bottom:0}td:first-child,th:first-child{text-align:left;padding-left:23px}td:last-child,th:last-child{padding-right:23px;text-align:left}th.left,td.left{text-align:left}tbody tr[data-open]{cursor:pointer}tbody tr[data-open]:hover{background:#f2f7fa}.chosen,.chosen:hover{background:#eaf8f3!important}.chosen td:first-child{box-shadow:inset 4px 0 #138474}.link{text-decoration:underline;text-decoration-color:#adc9ca;text-underline-offset:4px;font-weight:650}.status{display:inline-block;font-size:12px;font-weight:600;background:#edf1f4;color:#4a606b;border-radius:6px;padding:4px 9px}.status.selected{background:#087668;color:white}.status.near{color:#885005;background:#ffefd1}.status.good{background:#def4ec;color:#076553}.bars{display:grid;grid-template-columns:minmax(90px,1fr) 95px;align-items:center;gap:12px}.axis{background:#f1f5f7;border-radius:3px;height:10px;position:relative}.axis:before{position:absolute;content:'';left:50%;top:-4px;height:18px;background:#a9b8c0;width:1px}.axis i{display:block;height:100%;position:absolute;border-radius:3px;background:#159b87}.axis i.minus{background:#ed917a}.barcol{width:31%}.tablefoot{padding:12px 23px 14px;border-top:1px solid var(--line);font-size:12.5px;color:var(--m)}.note{display:flex;align-items:flex-start;gap:12px;padding:16px 21px;background:#e7f0f5;border-radius:12px;margin-top:16px;color:#354f5e;font-size:13px}.note svg{flex-shrink:0;margin-top:1px}.note b{color:#183946}.note.hot{background:#fff1db;color:#7c4e09}.note.hot b{color:#693c00}.k4{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}.k4 .metric{padding:20px 22px}details{font-size:13px;line-height:1.55;color:#445966;padding:14px 21px;margin-top:16px}summary{cursor:pointer;font-weight:600;color:#284755}details p{padding-top:10px}footer{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;margin:18px 0 28px;font-size:12px;color:#607886}footer span{display:flex;align-items:center;gap:6px}.select{padding:7px 12px;border-radius:8px;border:1px solid var(--line);background:#fff;color:#194550;font-weight:600}.status.fail{color:#a03e2f;background:#ffebe6}.screenread{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}.detailsGrid{display:grid;grid-template-columns:1fr 1fr;gap:14px}.detailsGrid .card{padding:18px 21px}.detailsGrid p{margin-top:7px;color:#455e69}.detailsGrid .value{font-size:22px;color:#0d7164;font-weight:700;letter-spacing:-.5px}.meta{gap:7px;font-size:12px;color:var(--m);margin-top:5px}
@media(max-width:1040px){.hero{padding:21px}.hero p{max-width:65%}.top{gap:20px}.top nav{gap:16px}.metric{padding:16px}.grid{gap:12px}.wrap{width:96%}.brand{font-size:18px}.toolbar{flex-wrap:wrap}.cap{padding:6px 11px}.controls{gap:8px}th,td{padding:12px}.title{padding:18px}.metric strong{font-size:24px}}
@media(max-width:840px){.wrap{width:93%}.top{flex-wrap:wrap;gap:0;padding-top:13px}.top nav{order:3;flex-basis:100%;height:48px;justify-content:flex-start;gap:24px;font-size:13px}.toolbar{margin:21px auto 15px;gap:13px}.grid{grid-template-columns:1fr}.k4{grid-template-columns:1fr 1fr}.metrics{gap:10px}.hero{min-height:195px;padding:24px}.hero h2{font-size:40px}.hero p{max-width:63%}.hero .art{right:-1%}.title{flex-wrap:wrap;padding:14px 16px}.cta{padding:8px 10px}.legend{display:none}.control-label{font-size:12px}.controls{flex-wrap:wrap;gap:9px}.controls .cap{font-size:13px}.metric,.k4 .metric{padding:14px 15px}.metric strong{font-size:23px}.detailsGrid{grid-template-columns:1fr}h1{font-size:25px}h2{font-size:17px}th,td{padding:11px}.section{margin-top:14px}.tablefoot{padding:12px 16px}}
@media(max-width:510px){.top nav{justify-content:space-between;gap:7px;font-size:12px}.brand{font-size:17px;gap:7px}.mark{height:31px;width:31px}.cta{font-size:12px}.hero{padding:19px;min-height:191px}.hero h2{font-size:35px}.hero .art{width:46%;right:-5%}.hero p{font-size:13px;max-width:65%}.metric strong{font-size:21px}.metric small{font-size:11.5px}.metric .name{font-size:12px}.controls{width:100%;justify-content:space-between}.seg{max-width:100%;overflow:auto}.controls .cap{padding:6px 10px}.sub{font-size:12px}.barcol{min-width:210px}.note{padding:14px}.k4{gap:10px}.mainTable .optional{display:none}.mainTable td:first-child,.mainTable th:first-child{padding-left:12px}.mainTable td:last-child,.mainTable th:last-child{padding-right:11px}.mainTable td,.mainTable th{padding:11px 6px}.mainTable{font-size:12px}.mainTable .status{font-size:11px;padding:3px 5px}.mainTable .barcol{min-width:0;width:auto;text-align:right}.mainTable .bars{display:block}.mainTable .axis{display:none}.top nav button{letter-spacing:-.1px}}
</style></head>
<body>
<header><div class="wrap top"><div class="brand"><svg class="mark" viewBox="0 0 24 24" aria-hidden="true"><path fill="#78dfc3" d="M2 13h5v9H2zM10 8h5v14h-5z"/><path fill="#fff" d="M18 2h5v20h-5z"/></svg>Sales explorer</div>
<nav aria-label="Review sections"><button data-tab="pricing">Pricing review</button><button data-tab="sales">Revenue drivers</button><button data-tab="periods">Test periods</button></nav>
<button type="button" class="cta" id="export"><svg width="16" height="16" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" aria-hidden="true"><path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5"/></svg>Export report</button></div></header>
<main class="wrap"><div class="toolbar"><div><h1 id="heading"></h1><p class="sub" id="caption"></p></div>
<div class="controls"><span class="control-label">30-day loss limit</span><div class="seg" role="group" aria-label="30-day loss limit" id="caps"></div></div></div>
<div id="live" role="status" class="screenread"></div><div id="content"></div>
<footer><span><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#14806e" stroke-width="2"><path d="M12 2 3 6v6c0 5 9 10 9 10s9-5 9-10V6Z"/><path d="m8 12 3 3 5-6"/></svg>Sales cross-checked with SQLite and Pandas</span><span id="source"></span></footer></main>
<template id="headset"><svg class="art" viewBox="0 0 270 246" fill="none" aria-hidden="true">
<defs>
<linearGradient id="outer" x1="0" y1="0" x2=".74" y2=".95"><stop stop-color="#dcfcf6"/><stop offset=".24" stop-color="#7cc4c0"/><stop offset=".64" stop-color="#478d8e"/><stop offset="1" stop-color="#275c66"/></linearGradient>
<linearGradient id="steel" x1=".1" y1=".1" x2=".89" y2=".87"><stop stop-color="#dbf4ef"/><stop offset=".42" stop-color="#79aaa9"/><stop offset=".61" stop-color="#41777e"/><stop offset="1" stop-color="#1a4a55"/></linearGradient>
<linearGradient id="pad"><stop stop-color="#08232d"/><stop offset=".48" stop-color="#37616d"/><stop offset="1" stop-color="#0c2e3b"/></linearGradient>
<radialGradient id="cover" cx=".34" cy=".23" r=".8"><stop stop-color="#b1ded5"/><stop offset=".61" stop-color="#619d9e"/><stop offset="1" stop-color="#326573"/></radialGradient>
<filter id="s"><feGaussianBlur stdDeviation="6"/></filter></defs>
<g stroke="#bcf0dd" opacity=".13"><circle cx="154" cy="116" r="98"/><circle cx="154" cy="116" r="119"/><circle cx="154" cy="116" r="140"/><circle cx="154" cy="116" r="161"/></g>
<ellipse cx="146" cy="215" rx="72" ry="6" fill="#082b30" opacity=".6" filter="url(#s)"/>
<g transform="rotate(14 143 126)">
<path d="M62 164C11 17 237-28 211 143" stroke="#103843" stroke-width="16"/>
<path d="M49 129C36 15 193-15 209 91" stroke="#396971" stroke-width="18" stroke-linecap="round"/>
<path d="M45 118C38 6 199-14 213 94" stroke="url(#outer)" stroke-width="15" stroke-linecap="round"/>
<path d="M39 104C43 12 162-5 203 60" stroke="#cef0e7" stroke-opacity=".7" stroke-width="1.6" />
<path d="M46 120l8 36m159-65-4 53" stroke="url(#steel)" stroke-width="10" stroke-linecap="round"/>
<path d="M44 125l6 25m158-51-3 35" stroke="#b8dcd5" stroke-width="2"/>
<g transform="rotate(-18 78 173)"><rect x="48" y="133" width="46" height="78" rx="22" fill="url(#steel)"/><rect x="59" y="128" width="55" height="88" rx="26" fill="url(#pad)"/><ellipse cx="94" cy="172" rx="21" ry="43" fill="#163744" stroke="#638489"/><ellipse cx="95" cy="172" rx="11" ry="29" fill="#071e2a"/></g>
<g transform="rotate(14 184 164)"><rect x="142" y="121" width="64" height="96" rx="30" fill="url(#pad)" stroke="#183d48"/>
<rect x="157" y="121" width="56" height="95" rx="29" fill="#183f4b"/><rect x="162" y="119" width="63" height="95" rx="31" fill="url(#steel)"/>
<rect x="171" y="122" width="59" height="89" rx="29" fill="url(#cover)" stroke="#81b1ac"/><rect x="178" y="130" width="45" height="73" rx="22" stroke="#bee2d9" stroke-opacity=".43"/>
<g stroke="#d6f4eb" stroke-width="3" stroke-linecap="round" opacity=".84"><path d="M193 170v-5M200 173v-13M207 168v-4"/></g></g></g></svg></template>
<script id="model" type="application/json">__PAYLOAD__</script>
<script>
'use strict';
const el=id=>document.getElementById(id);
const data=JSON.parse(el('model').textContent);
const esc=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money=(v,d=2)=>v==null?'N/A':(v<0?'−':'')+'₹'+(Math.abs(v)/100).toLocaleString('en-IN',{minimumFractionDigits:d,maximumFractionDigits:d});
const cash=v=>money(v,v%100?2:0);
const signed=v=>(v>0?'+':'')+cash(v);
const cls=v=>v===0?'':v>0?'pos':'neg';
const change=(a,b)=>a==null||!a||b==null?'No baseline':((b>a?'+':'')+((b-a)*100/a).toFixed(2)+'%');
const offer=off=>data.offers.find(o=>o.off===off);
let active=data.scenarios.find(s=>s.limit===data.limit),tab='pricing',selected=active.focus??0;
const metric=(name,value,detail,style='')=>'<div class="card metric"><span class="name">'+name+'</span><strong>'+value+'</strong><small class="'+style+'">'+detail+'</small></div>';
const info=(txt,warn=false)=>'<div class="note'+(warn?' hot':'')+'"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.3"/></svg><div>'+txt+'</div></div>';
const status=(txt,style='')=>'<span class="status '+style+'">'+txt+'</span>';
const legend='<div class="legend"><span><i class="dot"></i>Positive</span><span><i class="dot red"></i>Negative</span></div>';
function bar(v,max,label){
 const w= Math.abs(v)/Math.max(1,max)*50;
 return '<div class="bars"><div class="axis" aria-hidden="true"><i class="'+(v<0?'minus':'')+'" style="width:'+w+'%;'+(v<0?'right':'left')+':50%"></i></div><b class="'+cls(v)+'">'+label+'</b></div>';
}
function tag(o){
 if(active.selected===o.off)return status('Selected','selected');
 if(active.eligible.includes(o.off))return status('Eligible','good');
 if(!o.passed||o.mean<=0)return status(o.passed?'Low profit':'No passes');
 return status('Over limit',o.off===active.focus?'near':'');
}
function pricing(){
 const o=offer(active.focus),hold=active.selected===null,a=active.alternatives;
 const best=offer(data.best),max=Math.max(...data.offers.map(x=>Math.abs(x.mean)));
 const intro=hold?(o?'The '+o.off+'% offer came closest. Its worst loss exceeded the limit by <b>'+money(a.gap)+'</b>.':'No offer met the minimum profit and pass rules.'):
 '<b>'+money(o.price)+'</b> per pair · '+o.passed+' of '+o.n+' periods passed. The worst loss '+(active.limit===o.loss?'matched the limit.':'was <b>'+money(active.limit-o.loss)+'</b> under the limit.');
 const hero='<section class="card hero '+(hold?'hold':'')+'"><div class="tag"><i></i>'+(hold?'Decision on hold':active.action)+'</div><h2>'+(hold?'No offer':o.off?o.off+'% off':'List price')+'</h2><p>'+intro+'</p>'+el('headset').innerHTML+'</section>';
 const stats=o?metric('Avg. profit / 30 days',money(o.mean),signed(o.diff)+' vs list price',cls(o.diff))+
 metric('Worst loss',money(o.loss),'Limit '+cash(active.limit),o.loss>active.limit?'neg':'')+
 metric('Forecast demand',o.forecast.toFixed(2)+' <span style="font-size:15px">units</span>','Mean absolute error '+o.mae.toFixed(2)+' units')+
 metric('Minimum sales',o.minimum+' <span style="font-size:15px">units</span>','For revenue and profit'):
 metric('Offers tested',data.offers.length,'No eligible result')+metric('Revenue goal',cash(data.target),'Per 30-day period');
 let html='<div class="grid">'+hero+'<div class="metrics">'+stats+'</div></div>';
 if(a){
  html+='<div class="detailsGrid section"><article class="card"><h3>What if sales reached '+a.floor+' units?</h3><p class="value">'+money(a.profit)+' worst profit</p><p>Raise sales to at least '+a.floor+' units in each period. '+a.salesPass+' of '+o.n+' periods would pass at '+o.off+'% off.</p></article>'+
  '<article class="card"><h3>What if fixed costs fell by '+money(a.gap)+'?</h3><p class="value">'+money(a.costProfit)+' worst profit</p><p>Save that amount every 30 days with sales unchanged. '+a.costsPass+' of '+o.n+' periods would pass. The limit allows equality.</p></article></div>';
 }
 html+='<section class="section card"><div class="title"><div><h2>Discount comparison</h2><p class="sub">Select a discount to inspect its test periods.'+(hold&&o?' Metrics above show the closest offer, '+o.off+'% off.':'')+'</p></div>'+legend+'</div><div class="scroll"><table class="mainTable"><thead><tr><th>Discount</th><th class="optional">Unit price</th><th class="barcol">Avg. profit</th><th>Worst loss</th><th class="optional">Passes</th><th>Status</th></tr></thead><tbody>';
 for(const x of data.offers){
  html+='<tr data-open="'+x.off+'" class="'+(x.off===active.selected?'chosen':'')+'"><td><button class="link" aria-label="View test periods for '+x.off+' percent">'+x.off+'%</button></td><td class="optional">'+money(x.price)+'</td><td>'+bar(x.mean,max,money(x.mean))+'</td><td>'+money(x.loss)+'</td><td class="optional">'+x.passed+' / '+x.n+'</td><td>'+tag(x)+'</td></tr>';
 }
 html+='</tbody></table></div><div class="tablefoot">A period passes with at least '+cash(data.target)+' in revenue and positive profit. Each offer uses different simulated periods.</div></section>';
 let note=hold?'No offer meets every rule. Test any proposed change separately. Check what is achievable before reconsidering.':
 best&&best.off!==o.off?'The '+best.off+'% offer ranked first without a cap, but its '+money(best.loss)+' loss exceeded the current limit. Validate demand before launching a pilot.':
 'This offer ranked first even without a loss cap. Confirm costs and demand with fresh data before acting.';
 html+=info('<b>'+(hold?'Why hold?':'Why this offer?')+'</b> '+note,hold);
 return html+'<details class="card"><summary>Model, costs and decision rules</summary><p>Fixed costs are '+cash(data.fixed)+' per period. Variable cost is '+cash(data.unitCost)+' per unit. The target restores October revenue if sales of other products stay at November levels.</p><p>A qualifying offer needs at least one pass, a positive average profit and no loss above the cap. Rank by passes, average profit, lowest profit, then smaller discount. A HOLD keeps sales changes and cost reductions hypothetical.</p><p>Linear regression uses simulated periods 1–80. Mean absolute error uses 81–100. These same 20 periods supply the comparison, so test a selected offer on fresh data. The forecast provides context. Eligibility comes from the test periods.</p></details>';
}
function sales(){
 const [before,after]=data.months,lead=data.products[0],max=Math.max(...data.products.map(p=>Math.abs(p.delta)));
 let html='<div class="k4">'+[['revenue','Revenue',cash],['orders','Completed orders',String],['aov','Avg. order value',money],['units','Units sold',String]].map(([key,title,fmt])=>metric(title,fmt(after[key]),change(before[key],after[key])+' from '+fmt(before[key]),cls(after[key]-before[key]))).join('')+'</div>';
 html+=info('<b>Revenue fell by '+cash(before.revenue-after.revenue)+'.</b> '+esc(lead.name)+' sales moved from '+lead.earlier+' to '+lead.later+' units ('+signed(lead.delta)+'). All other products contributed '+signed(data.rest)+' combined.');
 html+='<section class="card section"><div class="title"><div><h2>Revenue by product</h2><p class="sub">Completed orders across all cities</p></div>'+legend+'</div><div class="scroll"><table><thead><tr><th>Product</th><th>October</th><th>November</th><th class="barcol">Revenue change</th><th>Units</th></tr></thead><tbody>';
 for(const p of data.products)html+='<tr><td>'+esc(p.name)+'</td><td>'+cash(p.before)+'</td><td>'+cash(p.after)+'</td><td>'+bar(p.delta,max,signed(p.delta))+'</td><td>'+p.earlier+' → '+p.later+'</td></tr>';
 return html+'</tbody></table></div></section><details class="card" open><summary>What to investigate next</summary><p>'+active.checks.slice(1).map(esc).join('</p><p>')+'</p></details>';
}
function periods(){
 const o=offer(selected);
 const order=o.periods.slice().sort((a,b)=>a.id-b.id);
 let html='<section class="card"><div class="title"><div><h2>'+o.off+'% off · '+money(o.price)+' per pair</h2><p class="sub">Each period represents 30 days of simulated demand.</p></div><select aria-label="Discount" class="select" id="off">'+data.offers.map(x=>'<option '+(x.off===o.off?'selected':'')+' value="'+x.off+'">'+x.off+'% off</option>').join('')+'</select></div>';
 html+='<div class="scroll"><table><thead><tr><th>Period</th><th>Units</th><th>Revenue</th><th>Profit</th><th>Period test</th><th>Loss limit</th></tr></thead><tbody>';
 for(const r of order)html+='<tr><td>'+r.id+'</td><td>'+r.units+'</td><td>'+money(r.revenue)+'</td><td class="'+cls(r.profit)+'">'+money(r.profit)+'</td><td>'+(r.passed?status('Passed','good'):status('Miss','fail'))+'</td><td>'+(r.profit< -active.limit?status('Over by '+money(-active.limit-r.profit),'fail'):status('Within limit','good'))+'</td></tr>';
 html+='</tbody></table></div><div class="tablefoot">Passes require revenue of '+cash(data.target)+' or more and positive profit. A loss of exactly '+cash(active.limit)+' is allowed by the policy.</div></section>';
 const worst=order.reduce((a,b)=>a.profit<=b.profit?a:b);
 html+=info('<b>Lowest profit · Period '+worst.id+'.</b> '+worst.units+' units sold for '+money(worst.revenue)+'. '+(worst.passed?'Both targets were met.':esc(worst.reasons.join(' and '))+'. '+(o.minimum?'At the same price, '+(o.minimum-worst.units)+' more unit'+(o.minimum-worst.units===1?'':'s')+' would meet both targets.':'')),!worst.passed);
 html+='<div class="k4 section">'+metric('Periods passed',o.passed+' / '+o.n,'For this discount')+metric('Average profit',money(o.mean),'Per simulated period')+metric('Worst loss',money(o.loss),'Limit '+cash(active.limit),o.loss>active.limit?'neg':'pos')+metric('Minimum sales',o.minimum??'N/A','Units for both checks')+'</div>';
 return html+info('<b>Simulation only.</b> Each discount was tested in different periods. Use the results to plan a pilot. Customer demand and actual costs still need verification.');
}
function render(){
 document.querySelectorAll('[data-tab]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.tab===tab));
 document.querySelectorAll('[data-cap]').forEach(b=>b.setAttribute('aria-pressed',+b.dataset.cap===active.limit));
 el('heading').textContent={pricing:'Headphone pricing',sales:'November performance',periods:'Test periods'}[tab];
 el('caption').textContent=tab==='sales'?'October → November 2026 · All cities · Practice sales':'November 2026 · All cities · Simulated demand';
 el('content').innerHTML=tab==='sales'?sales():tab==='periods'?periods():pricing();
 el('source').textContent=data.rows+' practice orders · '+data.offers.reduce((t,o)=>t+o.n,0)+' simulated test periods';
 el('live').textContent=el('heading').textContent+' · '+cash(active.limit)+' limit · '+active.action+(active.selected===null?'':' · '+active.selected+'%');
 document.querySelectorAll('[data-open]').forEach(row=>row.onclick=()=>{selected=+row.dataset.open;tab='periods';render();el('off').focus();window.scrollTo(0,0)});
 if(el('off'))el('off').onchange=e=>{selected=+e.target.value;render();el('off').focus()};
}
el('caps').innerHTML=data.scenarios.map(s=>'<button class="cap" data-cap="'+s.limit+'">'+cash(s.limit)+'</button>').join('');
document.querySelectorAll('[data-cap]').forEach(b=>b.onclick=()=>{active=data.scenarios.find(s=>s.limit===+b.dataset.cap);if(tab!=='periods')selected=active.focus??0;render()});
document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>{tab=b.dataset.tab;render()});
el('export').onclick=()=>{
 const url=URL.createObjectURL(new Blob([active.report],{type:'text/html;charset=utf-8'}));
 const a=document.createElement('a');a.href=url;a.download='Headphone_review_INR_'+(active.limit/100).toFixed(2)+'.html';
 document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000);
};
render();
</script></body></html>
'''

if __name__ == "__main__":
    if "streamlit" in sys.modules:
        streamlit_page()
    else:
        try:
            standalone()
        except ERRORS as error:
            raise SystemExit(f"Review paused. {error}") from None
