"""Generate a self-contained pricing report from recommendation_checked.py.

Save this module beside recommendation_checked.py. In its Headphones branch,
after 'from train_demand import mae', use:

    from decision_report import save_decision_report
    print(save_decision_report(priority, plans, required_revenue,
                               variable_cost, fixed_cost, max_drop, mae))

Every run saves the latest report and adds a timestamped copy to outputs/history/.
Run python decision_report.py --compare to refresh Report history from existing archives.
The report is local. No web server, internet connection or new package is needed.
"""
import json
import re
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from itertools import count
from tempfile import NamedTemporaryFile
from urllib.parse import quote
from html import escape, unescape
from math import isfinite
from pathlib import Path


def _paise(value):
    """Keep money in integer paise for the whole-unit stress tests."""
    return int((Decimal(str(value)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _money(paise, places=2):
    sign = "−" if paise < 0 else ""
    return f"{sign}₹{abs(paise) / 100:,.{places}f}"


def _amount(paise):
    return _money(paise, 0 if paise % 100 == 0 else 2)


def _units(n):
    return f"{n} unit" if n == 1 else f"{n} units"


def _profit_points(plan, drop, fixed):
    units = max(0, plan["base"] - drop)
    return units, plan["price"] * units, plan["margin"] * units - fixed


def _scenario(plans, drop, fixed, target):
    """Rank only offers that clear both checks. The forecast leader is
    shown for diagnosis if there is no qualifying offer."""
    results = []
    for plan in plans:
        units, revenue, profit = _profit_points(plan, drop, fixed)
        results.append(dict(plan, units=units, revenue=revenue, profit=profit,
                            passes=profit > 0 and revenue >= target))
    allowed = [p for p in results if p["passes"]]
    if allowed:
        return results, max(allowed, key=lambda p: p["profit"]), True
    return results, max(results, key=lambda p: p["forecast_profit"]), False


def _chart(plan, drops, active, fixed, target):
    """Sales volume vs. profit. Round only labels to keep the chart readable."""
    values = [_profit_points(plan, d, fixed) for d in drops]
    profits = [v[2] for v in values]
    top, bottom = max(0, max(profits)), min(0, min(profits))
    if top == bottom:
        top = 100
    def y(v):
        return 29 + 114 * (top - v) / (top - bottom)

    x = [54 + 390 * i / (len(values) - 1) for i in range(len(values))] if len(values) > 1 else [249]
    title = f"Profit at {plan['discount']:g}% off as sales fall"
    alt = " · ".join(f"{_units(u)} sold, {_money(p)} profit" for u, _, p in values)
    parts = [f'<svg class="chart" viewBox="0 0 498 200" role="img" aria-label="{escape(title + ". " + alt)}">']
    for line in (29, 86, 143):
        parts.append(f'<path d="M17 {line}H481" stroke="#ffffff" opacity=".10"/>')
    zero = y(0)
    parts.append(f'<path d="M17 {zero}H481" stroke="#99bdb7" stroke-dasharray="4 4" opacity=".8"/>')
    coords = " ".join(f"{xx},{y(p)}" for xx, p in zip(x, profits))
    parts.append(f'<polyline points="{coords}" fill="none" stroke="#cde7df" stroke-width="2.5"/>')
    # Use fewer labels on unusually long stress tests.
    stride = max(1, (len(values) + 4) // 5)
    for i, (d, xx, (n, revenue, profit)) in enumerate(zip(drops, x, values)):
        yy = y(profit)
        color = "#85e2c5" if revenue >= target and profit > 0 else "#ffcc88"
        if d == active:
            parts.append(f'<circle cx="{xx}" cy="{yy}" r="10" fill="none" stroke="{color}" stroke-width="2"/>')
        parts.append(f'<circle cx="{xx}" cy="{yy}" r="5.5" fill="{color}" stroke="#103834" stroke-width="2"/>')
        if (i % stride == 0 and (d == active or abs(i - drops.index(active)) >= stride)) or d == active:
            parts.append(f'<text x="{xx}" y="{yy - 16}" fill="{color}" font-size="14" font-weight="700">{_money(profit, 0)}</text>')
            parts.append(f'<text x="{xx}" y="182" fill="#e3f0eb" font-size="13">{_units(n)}</text>')
    parts.append('</svg>')
    return "".join(parts)


def _section(plans, drops, drop, fixed, target, default):
    rows, pick, passes = _scenario(plans, drop, fixed, target)
    discount = f"{pick['discount']:g}%"
    minimum = pick["minimum"]
    buffer = pick["base"] - minimum if minimum is not None else None
    start = f"If sales fall {_units(drop)} short of the rounded forecast" if drop else "At the rounded forecast"
    if passes:
        status, state = "Review for pilot", "pass"
        title = f"Review the {discount} offer" if pick["discount"] else "Review the full-price option"
        detail = (f"{start}, this option earns {_money(pick['profit'])} "
                  f"and meets the {_amount(target)} revenue target. It has the highest profit among qualifying offers.")
        action = "Test demand on a small scale before a wider launch."
    else:
        status, state = "Hold", "hold"
        title = "Hold the launch"
        effect = (f"a loss of {_money(-pick['profit'])}" if pick["profit"] < 0
                  else f"revenue of {_money(pick['revenue'])}")
        detail = (f"{start}, no offer earns a profit and reaches {_amount(target)} in revenue. "
                  f"At {discount} off, {_units(pick['units'])} sold would mean {effect}.")
        action = "Validate demand before committing to a discount."
    if buffer is None:
        buffer_value, buffer_note = "None", "No positive unit margin"
    elif buffer < 0:
        buffer_value, buffer_note = "None", f"Short by {_units(-buffer)} at forecast"
    else:
        buffer_value, buffer_note = _units(buffer), f"{minimum} sales needed for both checks"

    def stat(label, value, note, negative=False):
        return (f'<div><dt>{label}</dt><dd class="{"neg" if negative else ""}">{value}</dd>'
                f'<div class="note">{note}</div></div>')

    stats = "".join([
        stat("Forecast demand", f'{pick["forecast"]:.2f}', f'{pick["base"]} units after rounding'),
        stat("Forecast profit", _money(pick["forecast_profit"]), "Uses unrounded demand", pick["forecast_profit"] < 0),
        stat("Sales buffer", buffer_value, buffer_note),
        stat("Profit in this test", _money(pick["profit"]), f'{pick["units"]} sold at {_amount(pick["price"])} each', pick["profit"] < 0)
    ])
    tr = []
    for p in rows:
        result = ("Pass" if p["passes"] else "Loss" if p["profit"] < 0 else
                  "Break-even" if p["profit"] == 0 else "Below target")
        color = "good" if p["passes"] else "loss" if p["profit"] < 0 else "miss"
        focus = ' class="focus"' if p is pick else ''
        def money_cell(v):
            return f'<td class="{"neg" if v < 0 else ""}">{_money(v)}</td>'
        tr.append(f'<tr{focus}><th scope="row">{p["discount"]:g}%</th><td>{_amount(p["price"])}</td>'
                  f'<td>{p["forecast"]:.2f}</td>{money_cell(p["forecast_revenue"])}{money_cell(p["forecast_profit"])}'
                  f'<td>{p["units"]}</td>{money_cell(p["revenue"])}{money_cell(p["profit"])}'
                  f'<td><span class="result {color}">{result}</span></td></tr>')
    role = "Selected offer" if passes else "Forecast leader"
    heading = (f"{drop} fewer units" if drop > 1 else "1 fewer unit") if drop else "No drop"
    hidden = "" if drop == default else " hidden"
    return f"""
    <article id="case-{drop}" data-case="{drop}"{hidden}>
      <div class="hero">
        <div class="decision">
          <div class="kicker"><span class="badge {state}">{status}</span><span>{role} · {discount} off</span></div>
          <h2>{title}</h2><p>{detail}</p>
          <p class="action"><span aria-hidden="true">→</span>{action}</p>
        </div>
        <figure><figcaption>Profit at {discount} off <small>INR · rounded</small></figcaption>
        {_chart(pick, drops, drop, fixed, target)}
        <div class="legend"><span>Both checks passed</span><span>Check failed</span></div>
        </figure>
      </div>
      <dl class="stats">{stats}</dl>
      <section class="comparison">
        <div class="section-title"><h2>Offer comparison</h2><span>30 days · INR</span></div>
        <div class="scroll" role="region" tabindex="0" aria-label="Offer comparison, scroll to see every column">
        <table>
        <thead>
          <tr><th colspan="2" scope="colgroup">Pricing</th><th colspan="3" scope="colgroup">Model forecast</th>
              <th colspan="4" scope="colgroup">Stress test · {heading}</th></tr>
          <tr><th>Discount</th><th>Price</th><th>Units</th><th>Revenue</th><th>Profit</th>
              <th>Units</th><th>Revenue</th><th>Profit</th><th>Result</th></tr>
        </thead>
        <tbody>{''.join(tr)}</tbody></table></div>
        <p class="caption">The highlighted row shows the {role.lower()}. A pass requires positive profit and at least {_amount(target)} in revenue.</p>
      </section>
    </article>"""


# Each archived report stores its own summary. Rebuild the index from these
# files so a deleted index can be restored by running the analysis again.
_META = '<meta name="decision-history" content="'


def _atomic_write(path, payload):
    """Avoid replacing a working page with a partial file."""
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        staging = Path(temp.name)
        try:
            temp.write(payload)
        except BaseException:
            temp.close()
            staging.unlink(missing_ok=True)
            raise
    try:
        staging.replace(path)
    finally:
        staging.unlink(missing_ok=True)


def _archive(folder, when, payload):
    """Use local time and exclusive creation to keep even rapid repeat runs."""
    stem = when.strftime("decision_report_%Y-%m-%d_%H-%M-%S_%f")
    for number in count():
        extra = f"_{number:04d}" if number else ""
        path = folder / f"{stem}{extra}.html"
        try:
            stream = path.open("xb")
        except FileExistsError:
            continue
        try:
            with stream:
                stream.write(payload)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return path


def _old_values(path, entry):
    """Read the highlighted row in the saved default scenario of a v1 report."""
    # Never execute HTML or scripts. Ignore all other what-if tables.
    page = path.read_text(encoding="utf-8")
    section = page.split(f'data-case="{entry["drop"]}">', 1)[1].split('</article>', 1)[0]
    row = section.split('<tr class="focus">', 1)[1].split('</tr>', 1)[0]
    cells = re.findall(r"<t[hd](?: [^>]*)?>([^<>]*)</t[hd]>", row)

    def rupees(s):
        return _paise(s.strip().replace("₹", "").replace(",", "").replace("−", "-"))

    if (len(cells) < 8 or float(cells[0].strip("%")) != entry["discount"]
            or rupees(cells[7]) != entry["profit_paise"]):
        return {}
    details = dict(forecast_profit_paise=rupees(cells[4]), units=int(cells[5]),
                   revenue_paise=rupees(cells[6]), price_paise=rupees(cells[1]))
    target = re.search(r"at least ₹([0-9,.]+) in revenue", section)
    if target:
        details["target_paise"] = rupees(target.group(1))
    return details


def _read_entry(path):
    """Summaries belong to the original saved scenario, never the open tab."""
    try:
        with path.open("rb") as f:
            head = f.read(16384).decode("utf-8", errors="ignore")
        encoded = head.split(_META, 1)[1].split('"', 1)[0]
        item = json.loads(unescape(encoded))
        if not isinstance(item["passes"], bool) or not isinstance(item["product"], str):
            return None
        entry = dict(product=item["product"], passes=item["passes"],
                     drop=int(item["drop"]), discount=float(item["discount"]),
                     profit_paise=int(item["profit_paise"]))
        if not 0 <= entry["discount"] <= 100 or entry["drop"] < 0:
            return None
        for field in ("forecast_profit_paise", "units", "revenue_paise", "price_paise", "target_paise"):
            if field in item:
                entry[field] = int(item[field])
    except (OSError, IndexError, ValueError, KeyError, TypeError, OverflowError):
        return None

    if "forecast_profit_paise" not in entry:
        try:
            entry.update(_old_values(path, entry))
        except (OSError, IndexError, ValueError, TypeError, OverflowError, ArithmeticError):
            pass  # Preserve the original summary if an older layout is unfamiliar.
    return entry


def _decision(entry):
    return "Review for pilot" if entry["passes"] else "Hold"


def _history_row(path, date_text, entry):
    if entry is None:
        cells = '<td colspan="5">Earlier report · Open to view the original details</td>'
    else:
        style = "good" if entry["passes"] else "miss"
        cells = (f'<td>{escape(entry["product"])}</td><td>{entry["discount"]:g}%</td>'
                 f'<td>{entry["drop"]}</td><td>{_money(entry["profit_paise"])}</td>'
                 f'<td><span class="result {style}">{_decision(entry)}</span></td>')
    return (f'<tr><th scope="row">{date_text}</th>{cells}<td>'
            f'<a href="{quote(path.name)}" aria-label="Open report from {date_text}">Open →</a></td></tr>')


def _explain_test(entry):
    """Show why a test passed or failed using its own revenue target."""
    revenue, target = entry.get("revenue_paise"), entry.get("target_paise")
    profit = entry["profit_paise"]
    if revenue is None or target is None:
        return ("The tested offer passed both checks." if entry["passes"]
                else "No offer met both requirements in this test.")
    difference = revenue - target
    if difference == 0:
        position = "met"
    else:
        position = f"{_money(abs(difference))} {'above' if difference > 0 else 'below'}"
    description = (f"Revenue met the {_amount(target)} target." if difference == 0 else
                   f"Revenue was {position} the {_amount(target)} target.")
    if profit < 0:
        return f"The offer lost {_money(-profit)}. {description}"
    if profit == 0:
        return f"The offer broke even. {description}"
    return f"The offer earned {_money(profit)} in profit. {description}"


def _profit_change(paise):
    if paise == 0:
        return "Unchanged"
    return ("+" if paise > 0 else "") + _money(paise)


def _comparison_panel(previous, latest, index, selected):
    earlier_time, a = previous
    current_time, b = latest
    change = b["profit_paise"] - a["profit_paise"]
    drop_change = b["drop"] - a["drop"]
    if drop_change == 0:
        severity = "Both runs assumed the same sales drop."
    else:
        direction = "less" if drop_change < 0 else "more"
        severity = (f'The latest test was {direction} severe. The assumed sales drop '
                    f'changed from {_units(a["drop"])} to {_units(b["drop"])}.')
    if a["discount"] != b["discount"]:
        severity += " The reports also assessed different discounts."
    if b["passes"] and not a["passes"]:
        verdict = "The latest offer passed both checks"
    elif a["passes"] and not b["passes"]:
        verdict = "No offer passed the latest test"
    else:
        verdict = "The decision stayed the same"
    forecast_a, forecast_b = a.get("forecast_profit_paise"), b.get("forecast_profit_paise")
    forecast_delta = ("Unavailable" if forecast_a is None or forecast_b is None
                      else _profit_change(forecast_b - forecast_a))

    def currency(amount):
        return "—" if amount is None else _money(amount)

    def badge(entry):
        style = "good" if entry["passes"] else "miss"
        return f'<span class="result {style}">{_decision(entry)}</span>'

    def metric(title, old, new):
        return f'<tr><th scope="row">{title}</th><td>{old}</td><td>{new}</td></tr>'

    body = "".join([
        metric("Decision", badge(a), badge(b)),
        metric("Discount assessed", f'{a["discount"]:g}%', f'{b["discount"]:g}%'),
        metric("Assumed unit drop", a["drop"], b["drop"]),
        metric("Units in test", a.get("units", "—"), b.get("units", "—")),
        metric("Forecast profit", currency(forecast_a), currency(forecast_b)),
        metric("Test revenue", currency(a.get("revenue_paise")), currency(b.get("revenue_paise"))),
        metric("Test profit", _money(a["profit_paise"]), _money(b["profit_paise"])),
    ])
    hidden = "" if index == selected else " hidden"
    return f"""
    <div class="pair" data-pair="{index}"{hidden}>
      <div class="insight">
        <p class="eyebrow">{escape(b["product"])} · Simulated demand</p>
        <h3>{verdict}</h3>
        <p>{severity}</p><p>{_explain_test(b)}</p>
        <div class="diffs">
          <div>Test profit change<strong>{_profit_change(change)}</strong></div>
          <div>Forecast profit change<strong>{forecast_delta}</strong></div>
        </div>
      </div>
      <div class="scroll" tabindex="0" role="region" aria-label="Earlier and latest figures">
      <table class="pair-table">
        <thead><tr><th scope="col">Measure</th>
        <th scope="col">Earlier<small>{earlier_time}</small></th>
        <th scope="col">Latest<small>{current_time}</small></th></tr></thead>
        <tbody>{body}</tbody>
      </table></div>
    </div>"""


def _compare(records):
    if not records:
        return '<p class="empty">Run the analysis to start recording decisions.</p>'
    latest = records[0]
    same_product = [item for item in records[1:] if item[1]["product"] == latest[1]["product"]]
    if not same_product:
        return ('<p class="empty">Comparison starts after two saved runs for the same product. '
                'Reports without a saved decision remain available below.</p>')

    # A repeat run should not hide the last change. All other baselines are selectable.
    selected = next((i for i, (_, old) in enumerate(same_product) if old != latest[1]), 0)
    choices, panels = [], []
    for i, (stamp, old) in enumerate(same_product):
        attr = " selected" if i == selected else ""
        choices.append(f'<option value="{i}"{attr}>{stamp} · Drop {old["drop"]} · {_decision(old)}</option>')
        panels.append(_comparison_panel((stamp, old), latest, i, selected))
    return f"""
    <section class="comparison compare">
      <div class="pair-head"><h2>Decision comparison</h2>
        <label>Compare latest with
          <select id="baseline">{''.join(choices)}</select>
        </label>
      </div>
      <div aria-live="polite">{''.join(panels)}</div>
      <p class="caption">The comparison starts with the most recent different result for this product when available.
      Test profit reflects the selected sales drop. Changing that assumption alone tells us nothing new about actual demand.</p>
    </section>
    <script>
      const baseline = document.getElementById("baseline");
      function compareRuns() {{
        document.querySelectorAll("[data-pair]").forEach(panel => {{
          panel.hidden = panel.dataset.pair !== baseline.value;
        }});
      }}
      baseline.addEventListener("change", compareRuns);
      compareRuns();
    </script>"""


COMPARISON_CSS = """
.compare,.empty{margin-bottom:20px}
.empty{padding:15px 20px;border:1px solid var(--line);border-radius:12px;background:#fff;color:var(--muted)}
.pair-head{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:18px 22px;border-bottom:1px solid var(--line)}
.pair-head h2{font-size:21px;letter-spacing:-.5px}
.pair-head label{display:flex;gap:10px;align-items:center;flex-wrap:wrap;font-size:13px;font-weight:600;max-width:100%;color:var(--muted)}
.pair-head select{font:inherit;color:var(--ink);background:#f8fbf9;padding:9px;border-radius:7px;max-width:100%;border:1px solid #bfd4cd}
.pair{display:grid;grid-template-columns:0.95fr 1.25fr;align-items:center;gap:20px;padding:20px}
.pair>*{min-width:0}
.insight{padding:23px;border-radius:14px;color:#e0efe9;background:var(--dark);font-size:14px;line-height:1.5}
.insight h3{font:normal 29px/1.1 Georgia,serif;margin:11px 0 14px;color:white}
.insight p{margin:7px 0}
.insight .eyebrow{font-size:10px;color:#99e6c9;overflow-wrap:anywhere}
.diffs{display:flex;flex-wrap:wrap;gap:10px;margin-top:16px;padding-top:14px;border-top:1px solid #ffffff42;font-size:12px}
.diffs>div{flex:1 1 130px}.diffs strong{display:block;color:white;font-size:20px;margin-top:3px}
.log .pair-table td,.log .pair-table th{padding:10px 12px;font-size:13px}
.log .pair-table td,.log .pair-table thead th:not(:first-child){text-align:right}
.log .pair-table small{display:block;font-size:11px;color:var(--muted);text-transform:none;font-weight:400;letter-spacing:0}
.log .pair-table tr:last-child{background:#eff7f4;font-weight:650}
.log .pair-table thead th{white-space:normal}
@media(max-width:1050px){.pair{grid-template-columns:1fr}.insight h3{font-size:26px}}
@media(max-width:600px){.pair,.pair-head{padding:12px}.insight{padding:16px}.log .pair-table td,.log .pair-table th{white-space:normal;padding:9px 5px;font-size:12px}.pair-table .result{display:inline-block;padding:3px 4px}.log .pair-table small{font-size:10px}}
@media print{.pair-head label{display:none}.insight{padding:10px 17px}.pair{padding:8px}.log .pair-table td,.log .pair-table th{padding:6px}.compare{break-inside:avoid}}
"""


def _history_index(folder):
    pages = sorted(folder.glob("decision_report_*.html"), key=lambda p: p.stem, reverse=True)
    records = []
    table_rows = []
    for page in pages:
        if not page.is_file():
            continue
        raw = page.stem[len("decision_report_"):]
        if not re.fullmatch(r"[0-9-]{10}_[0-9-]{8}_[0-9]{6}(?:_[0-9]+)?", raw):
            continue
        try:
            stamp = datetime.strptime(raw[:26], "%Y-%m-%d_%H-%M-%S_%f")
        except ValueError:
            continue
        date_text = stamp.strftime("%d %b %Y · %H:%M:%S")
        entry = _read_entry(page)
        if entry is not None:
            records.append((date_text, entry))
        table_rows.append(_history_row(page, date_text, entry))
    rows = "".join(table_rows)
    comparison = _compare(records)
    back = ('<a class="history-link" href="../decision_report.html">Latest report →</a>'
            if (folder.parent / "decision_report.html").is_file() else "")
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Report history · Autonomous Data Analyst</title><style>{CSS}
.log td:nth-child(2),.log tr:first-child th,.log td[colspan]{{text-align:left}}
.log thead tr:first-child th{{background:#edf3ee;color:var(--ink);white-space:nowrap}}
.log td{{padding-top:15px;padding-bottom:15px}}
.log tbody tr:hover{{background:#ebf7f2}}
.log table a{{color:#06634f;font-weight:600}}
.log h1{{margin-bottom:12px}}
.log .intro p:last-child{{color:var(--muted);max-width:680px}}
.log header{{display:flex;gap:12px;flex-wrap:wrap}}
{COMPARISON_CSS}
</style></head>
<body><main class="log">
<header><div class="brand">Autonomous Data Analyst</div>
{back}</header>
<div class="intro"><div><p class="eyebrow">Pricing decisions &nbsp; / &nbsp; Simulated demand</p>
<h1>Report history</h1>
<p>Each row records the decision when the analysis ran. Exploring other sales scenarios leaves these results unchanged.</p></div></div>
{comparison}
<section class="comparison"><div class="section-title"><h2>Saved reports</h2><span>Newest first</span></div>
<div class="scroll" role="region" aria-label="Decision history" tabindex="0"><table>
<thead><tr><th>Saved · local time</th><th>Product</th><th>Discount</th><th>Unit drop</th><th>Test profit</th><th>Decision</th><th>Report</th></tr></thead>
<tbody>{rows}</tbody></table></div>
<p class="caption">All amounts are in INR. For a hold, the discount and test profit refer to the forecast leader. Earlier reports use the file’s last modified time.</p>
</section></main></body></html>"""


def _save_pages(dest, html, when):
    dest.mkdir(parents=True, exist_ok=True)
    folder = dest / "history"
    folder.mkdir(exist_ok=True)
    latest = dest / "decision_report.html"
    latest_link = 'href="history/index.html"'
    archived_link = 'href="index.html"'

    # Before the upgrade, a run only produced the latest page. Save that page
    # once before updating it. Recover it too if its archive was removed.
    if latest.is_file():
        old = latest.read_bytes()
        archived_old = old.replace(latest_link.encode(), archived_link.encode(), 1)
        saved_at = datetime.fromtimestamp(latest.stat().st_mtime)
        if _META.encode() in old:
            key = old.split(b'data-snapshot="', 1)
            if len(key) == 2:
                try:
                    saved_at = datetime.strptime(key[1].split(b'"', 1)[0].decode('ascii'), "%Y%m%d%H%M%S%f")
                except ValueError:
                    pass
        prefix = saved_at.strftime("decision_report_%Y-%m-%d_%H-%M-%S_%f")
        if not any(p.read_bytes() == archived_old for p in folder.glob(prefix + "*.html") if p.is_file()):
            _archive(folder, saved_at, archived_old)

    snapshot = _archive(folder, when, html.replace(latest_link, archived_link, 1).encode("utf-8"))
    _atomic_write(folder / "index.html", _history_index(folder).encode("utf-8"))
    _atomic_write(latest, html.encode("utf-8"))
    print("Report archived at", snapshot)
    return latest


def save_decision_report(product, plans, required_revenue, variable_cost,
                         fixed_cost, max_drop, mae, *, output_dir=None):
    """Save the pricing report next to the project, under outputs/. Return its path."""
    if not isinstance(max_drop, int) or max_drop < 0:
        raise ValueError("max_drop must be a nonnegative integer.")
    if not all(isfinite(float(x)) and float(x) >= 0 for x in (required_revenue, variable_cost, fixed_cost, mae)):
        raise ValueError("Use nonnegative, finite values for revenue target, costs and MAE.")
    if plans.empty or not {"discount", "price", "forecast"}.issubset(plans.columns):
        raise ValueError("Expected a nonempty table with discount, price and forecast.")
    target, cost, fixed = map(_paise, (required_revenue, variable_cost, fixed_cost))
    offers = []
    for row in plans.to_dict("records"):
        discount, raw_price, forecast = (float(row[k]) for k in ("discount", "price", "forecast"))
        if not all(map(isfinite, (discount, raw_price, forecast))) or not 0 <= discount <= 100 or raw_price <= 0 or forecast < 0:
            raise ValueError("Check discount, price and demand values.")
        price = _paise(raw_price)
        if price == 0:
            raise ValueError("Price must be at least one paisa.")
        margin = price - cost
        minimum = max((target + price - 1) // price, fixed // margin + 1) if margin > 0 else None
        offers.append(dict(discount=discount, price=price, margin=margin, forecast=forecast,
                           base=round(forecast), minimum=minimum,
                           forecast_revenue=round(price * forecast),
                           forecast_profit=round(margin * forecast - fixed)))
    # Exhaustive for the standard exercise. Sample evenly for larger scenario ranges.
    drops = list(range(max_drop + 1)) if max_drop <= 12 else sorted({round(max_drop * i / 10) for i in range(11)})
    controls = "".join(f'<button type="button" data-drop="{d}" aria-label="Sales drop of {_units(d)}" '
                       f'aria-pressed="{str(d == max_drop).lower()}">{d}</button>' for d in drops)
    sections = "".join(_section(offers, drops, d, fixed, target, max_drop) for d in drops)
    name = escape(str(product))
    when = datetime.now()
    _, reviewed, passes = _scenario(offers, max_drop, fixed, target)
    entry = {
        "product": str(product), "discount": reviewed["discount"],
        "drop": max_drop, "profit_paise": reviewed["profit"], "passes": passes,
        "forecast_profit_paise": reviewed["forecast_profit"], "units": reviewed["units"],
        "price_paise": reviewed["price"], "revenue_paise": reviewed["revenue"],
        "target_paise": target,
    }
    metadata = escape(json.dumps(entry, ensure_ascii=False))
    html = f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
{_META}{metadata}" data-snapshot="{when:%Y%m%d%H%M%S%f}">
<title>{name} pricing review · Autonomous Data Analyst</title>
<style>{CSS}</style>
<noscript><style>.controls,.print{{display:none}}</style></noscript></head>
<body>
<main>
  <header>
    <div class="brand"><svg viewBox="0 0 36 36" aria-hidden="true"><rect width="36" height="36" rx="9" fill="#103834"/><path d="M9 26v-8M17 26V12M25 26V7" stroke="#90e6cc" stroke-width="4.5"/></svg>Autonomous Data Analyst</div>
    <div class="tools"><a class="history-link" href="history/index.html">Report history</a>
    <button type="button" class="print" onclick="window.print()"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M6 9V3h12v6M6 18H3V9h18v9h-3M6 14h12v7H6zM16 11.5h2"/></svg>Print / Save PDF</button></div>
  </header>
  <div class="intro">
    <div><p class="eyebrow">Pricing decision &nbsp; / &nbsp; Simulated demand</p><h1>{name} pricing review</h1><p class="saved">Saved {when:%d %b %Y · %H:%M:%S} local time</p></div>
    <div class="controls" role="group" aria-label="Units below the rounded forecast">
      <div>Units below forecast</div><div class="choices">{controls}</div>
    </div>
  </div>
  <div id="analysis" aria-live="polite">{sections}</div>
  <footer>
    <div><h3>How to read the numbers</h3>
    <p>The forecast uses the model’s full estimate. Each test rounds demand to whole units, then subtracts the selected drop. The sales buffer is the largest drop that still meets both checks.</p></div>
    <div><h3>Assumptions and limits</h3>
    <p>Variable cost {_amount(cost)} per unit · Fixed cost {_amount(fixed)}. Average absolute prediction error was {float(mae):.2f} units on simulated test data. Actual demand remains unverified.</p></div>
  </footer>
</main>
<script>
const buttons = document.querySelectorAll('[data-drop]');
const cases = document.querySelectorAll('[data-case]');
buttons.forEach(button => button.addEventListener('click', () => {{
  buttons.forEach(b => b.setAttribute('aria-pressed', String(button === b)));
  cases.forEach(panel => panel.hidden = panel.dataset.case !== button.dataset.drop);
}}));
</script></body></html>"""
    dest = Path(output_dir) if output_dir is not None else Path(__file__).resolve().parent / "outputs"
    return _save_pages(dest, html, when)


CSS = """
:root{--dark:#103834;--ink:#142f2c;--muted:#516965;--line:#dbe5df;--green:#08725d;--rust:#ac442d;--paper:#f5f7f4}
*{box-sizing:border-box} [hidden]{display:none!important}
body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.45 "Segoe UI",Arial,sans-serif;font-variant-numeric:tabular-nums}
main{width:min(1130px,93%);margin:0 auto;padding:24px 0 26px}button{font:inherit;cursor:pointer;color:inherit}
button:focus-visible,.scroll:focus-visible{outline:3px solid #158369;outline-offset:3px}
h1,h2,h3,p,dl,figure,dd{margin:0}header,.brand,.print,.intro,.choices,.kicker,figcaption,.legend,.section-title,.action{display:flex;align-items:center}
header,.intro,.section-title,figcaption{justify-content:space-between}
header{padding-bottom:18px;border-bottom:1px solid #d2ded7}.brand{gap:11px;font-weight:700;letter-spacing:-.35px;font-size:17px}.brand svg{width:33px}
.print{gap:8px;padding:9px 15px;white-space:nowrap;background:#fff;border:1px solid #c6d4ce;border-radius:8px;font-size:13px;font-weight:600}
.print:hover,.choices button:hover{background:#e2efe9}.print svg{width:17px}
.intro{margin:27px 0 23px;gap:20px;align-items:end}
.eyebrow,.kicker,.section-title span{font-size:11px;letter-spacing:1.45px;font-weight:700;text-transform:uppercase}
.eyebrow{color:var(--green);margin-bottom:6px}
h1{font-size:clamp(26px,3.65vw,43px);font-weight:650;line-height:1.1;letter-spacing:-1.6px;overflow-wrap:anywhere}
.controls{flex-shrink:0;text-align:right;color:var(--muted);font-size:12px;font-weight:600}
.choices{gap:3px;padding:3px;background:#fff;border:1px solid #d3e0d8;border-radius:10px;margin-top:5px;max-width:min(340px,89vw);overflow:auto}
.choices button{border:none;padding:6px;min-width:37px;font-weight:650;border-radius:7px;font-size:14px;background:#fff}
.choices button[aria-pressed=true]{background:var(--dark);color:white}.choices button:focus-visible{outline-offset:-2px}
.hero{background:var(--dark);color:#fff;border-radius:18px;display:grid;grid-template-columns:1fr 1.02fr;align-items:center;padding:27px 32px 28px;gap:32px}
.kicker{gap:13px;letter-spacing:1.15px;color:#c3dcd4;flex-wrap:wrap}
.badge{display:inline-flex;font-size:11px;align-items:center;gap:6px;color:#392c13;padding:5px 10px;border-radius:5px;background:#ffd28f}
.badge.hold:before{content:"";width:3px;height:10px;border:solid currentColor;border-width:0 3px}
.badge.pass{background:#85e2c5;color:#103834}
.decision h2{margin:14px 0 9px;font:normal clamp(32px,3.5vw,44px)/1.07 Georgia,"Times New Roman",serif;letter-spacing:-1.1px}
.decision p{color:#d6e8e2;font-size:15px;line-height:1.55;max-width:495px}
.decision .action{align-items:baseline;gap:8px;margin-top:14px;font-weight:600;color:#fff;font-size:14px}.action span{color:#8fe9cb}
figure{border-left:1px solid #ffffff2e;padding-left:29px}figcaption{font-size:14px;font-weight:600;gap:8px}
figcaption small{font-size:11px;color:#b4cdc7;font-weight:400}.chart{width:100%;display:block;margin:8px 0 0;text-anchor:middle;overflow:visible}
.legend{gap:19px;justify-content:center;font-size:11px;color:#dcedea}.legend span:before{content:"";display:inline-block;background:#85e2c5;width:8px;height:8px;margin-right:6px;border-radius:50%}.legend span+span:before{background:#ffcc88}
.stats{display:grid;grid-template-columns:repeat(4,1fr);margin:17px 0;background:#fff;border:1px solid var(--line);border-radius:14px;padding:19px 0}
.stats>div{padding:0 23px}.stats>div+div{border-left:1px solid var(--line)}
dt{font-size:13px;font-weight:600;color:var(--muted)}
dd{font-size:clamp(23px,2.2vw,30px);line-height:1.45;font-weight:650;letter-spacing:-.8px}.note,.caption,footer p{color:var(--muted);font-size:12px}
.comparison{background:#fff;border:1px solid var(--line);border-radius:14px;overflow:hidden}
.section-title{padding:19px 23px 15px}.section-title h2{font-size:20px;letter-spacing:-.5px}
.section-title span{color:var(--muted);letter-spacing:1px;font-size:11px}
.scroll{overflow:auto}.scroll:focus-visible{outline-offset:-3px}
table{border-collapse:collapse;width:100%;font-size:14px;text-align:right;white-space:nowrap}th,td{padding:10px 13px}
tr>*:first-child{text-align:left;padding-left:23px}tr>*:last-child{padding-right:23px}
thead tr:first-child{background:#edf3ee;font-size:11px;letter-spacing:1px;text-transform:uppercase;color:#35534d}
thead tr:first-child th{text-align:center}thead tr:first-child th+th{border-left:1px solid #d3dfd7}
thead tr:first-child th:last-child{background:#e0efe9;color:#0a654f}
thead tr+tr th{font-weight:600;color:#536963;font-size:12px}
tr:not(:first-child)>*:nth-child(3),tr:not(:first-child)>*:nth-child(6),tbody tr>*:nth-child(3),tbody tr>*:nth-child(6){border-left:1px solid #e1eae5}
tbody tr{border-top:1px solid #e5ece7}tbody .focus{background:#ebf7f2}tbody .focus th{box-shadow:inset 4px 0 var(--green);color:#06634f}
.neg{color:var(--rust)}.result{font-weight:600;padding:4px 9px;border-radius:6px;font-size:12px}
.good{color:#006048;background:#d4f1e5}.loss{color:#9a3825;background:#fceae4}.miss{color:#805515;background:#fff0d8}
.caption{padding:12px 23px 15px;border-top:1px solid #e5ece7}
footer{display:grid;grid-template-columns:1fr 1fr;gap:45px;padding:21px 5px 0}footer h3{font-size:13px;font-weight:650;margin-bottom:4px}footer p{line-height:1.55}
@media(max-width:1000px){.stats>div{padding:0 14px}.hero{padding:23px;gap:22px}figure{padding-left:21px}th,td{padding:10px 8px}table{font-size:13px}tr>*:first-child{padding-left:12px}tr>*:last-child{padding-right:12px}}
@media(max-width:800px){.hero{grid-template-columns:1fr}.decision p{max-width:none}figure{border:0;border-top:1px solid #ffffff2e;padding:18px 0 0}.chart{max-width:490px;margin:15px auto 0}.stats{grid-template-columns:repeat(2,1fr);row-gap:16px}.stats>div:nth-child(3){border:0}.intro{align-items:flex-start;flex-direction:column;gap:16px}.controls{text-align:left}.choices button{min-width:42px}.choices{width:fit-content}footer{gap:15px;grid-template-columns:1fr}.section-title{padding:15px}.caption{padding:13px 15px}.comparison h2{font-size:18px}}
@media(max-width:520px){main{padding-top:15px;width:92%}.brand{gap:7px;font-size:13px}.brand svg{width:26px;flex-shrink:0}.print{padding:7px;gap:4px;font-size:11px}.print svg{width:14px}.intro{margin:20px 0 16px}.hero{padding:20px 16px}.kicker{font-size:9px;gap:8px}.badge{font-size:10px}.stats>div{padding:0 10px}.stats dt{font-size:12px}.note{font-size:11px}.stats dd{font-size:21px}.decision p{font-size:14px}.decision .action{font-size:13px}.section-title span{font-size:9px}.eyebrow{font-size:10px}.legend{font-size:10px}.chart text{font-size:16px}}
header,.tools{flex-wrap:wrap;gap:10px}.tools{display:flex;align-items:center}.history-link{font-size:13px;font-weight:600;padding:9px 14px;line-height:1.45;text-decoration:none;border-radius:8px;color:#fff;background:#103834}.history-link:hover{background:#0b6855}.saved{color:var(--muted);font-size:12px;margin-top:6px}
@media(max-width:520px){.tools{gap:7px}.history-link{font-size:11px;padding:8px 11px}}
@media print{.tools,.history-link{display:none}}
@page{size:A4 portrait;margin:10mm}
@media print{
*{print-color-adjust:exact;-webkit-print-color-adjust:exact}body{background:#fff;color:#122f2b}main{width:100%;padding:0}
.print,.controls{display:none}header{padding-bottom:8px}.intro{margin:14px 0}.brand{font-size:14px}.brand svg{width:26px}
h1{font-size:29px}.hero{grid-template-columns:1fr 1fr;padding:18px;gap:20px;border-radius:12px}
.decision h2{font-size:30px;margin:11px 0 6px}.decision p,.decision .action{font-size:12px}.kicker,.badge{font-size:9px;letter-spacing:.6px}
figure{border:0;border-left:1px solid #ffffff2e;padding:0 0 0 15px}.chart{margin:8px auto}.chart text{font-size:16px}
figcaption{font-size:12px}.legend,figcaption small{font-size:9px}
.stats{grid-template-columns:repeat(4,1fr);padding:13px 0;margin:12px 0}.stats>div{padding:0 11px}.stats dt,.note{font-size:10px}.stats dd{font-size:20px}.stats>div:nth-child(3){border-left:1px solid var(--line)}
.section-title{padding:12px}.section-title h2{font-size:16px}
.scroll{overflow:visible}table{font-size:11px}th,td{padding:9px 4px}thead tr+tr th,thead tr:first-child th,.result{font-size:10px}.result{padding:3px 4px}
tr>*:first-child{padding-left:9px}tr>*:last-child{padding-right:9px}.caption{font-size:10px;padding:10px}
footer{grid-template-columns:1fr 1fr;gap:22px;padding:15px 0 0}footer h3{font-size:12px}footer p{font-size:10px}
.hero,.stats,.comparison{break-inside:avoid}
}
"""

def refresh_history(output_dir=None):
    """Rebuild only the history index, leaving the saved report files unchanged."""
    dest = Path(output_dir) if output_dir is not None else Path(__file__).resolve().parent / "outputs"
    folder = dest / "history"
    if not folder.is_dir() or not any(folder.glob("decision_report_*.html")):
        raise FileNotFoundError("No saved reports found. Run python recommendation_checked.py first.")
    index = folder / "index.html"
    _atomic_write(index, _history_index(folder).encode("utf-8"))
    return index


if __name__ == "__main__":
    import argparse
    import webbrowser

    parser = argparse.ArgumentParser(description="Review saved pricing decisions.")
    parser.add_argument("--compare", action="store_true", help="Update and open the existing report history.")
    args = parser.parse_args()
    if args.compare:
        try:
            index = refresh_history()
        except OSError as error:
            raise SystemExit(str(error)) from None
        print("Report history updated:", index)
        webbrowser.open(index.resolve().as_uri())
    else:
        print("For existing reports, run python decision_report.py --compare")
        print("For a new analysis, run python recommendation_checked.py")
