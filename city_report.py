"""Step 61.35. Save a local HTML report from the numbers already in your script.

Place this file beside recommendation_checked.py. Call save_city_report inside
the 'if total_drop > 0' block, after the city comparison and classification.

    from city_report import save_city_report
    path = save_city_report(product, comparison, cities, monthly_revenue.loc[product])
    print("Report saved:", path)

No extra packages are needed. Orders include every status in the sample CSV.
Revenue includes completed orders only. The sample has one row per order.
"""
from datetime import datetime
from html import escape
from pathlib import Path


def money(value):
    """Format whole rupee values from the sales exercise."""
    return f"{'−' if value < 0 else ''}₹{abs(value):,.0f}"


def save_city_report(product, comparison, cities, product_totals):
    """Check both months, build a report and return its path."""
    previous, current = comparison.columns
    months = [previous, current]
    names = [datetime.strptime(m, "%Y-%m").strftime("%B %Y") for m in months]
    before, after = names

    # 1. Reconcile each month separately before writing anything.
    if comparison.empty or comparison.isna().any().any():
        raise ValueError("Check the order counts before saving.")
    if not cities.index.isin(comparison.index).all():
        raise ValueError("A revenue city is missing from the order comparison.")
    sales = cities[months].reindex(comparison.index, fill_value=0)
    if sales.isna().any().any():
        raise ValueError("A revenue value is missing.")
    for month in months:
        if sales[month].sum() != product_totals[month]:
            raise ValueError(f"City revenue for {month} does not match product revenue.")
    decline = product_totals[previous] - product_totals[current]
    if decline <= 0:
        raise ValueError("Select a product whose revenue declined.")

    # 2. Count two different things. A fall from 12 to 2 is a decline,
    # but only a fall from a positive count to zero belongs to both groups.
    old = comparison[previous]
    new = comparison[current]
    fewer = int((new < old).sum())
    to_zero = int(((old > 0) & (new == 0)).sum())
    total = len(comparison)
    if fewer == 0:
        scope = "No order decline"
    elif fewer == 1:
        scope = "Local decline"
    elif fewer == total:
        scope = "Widespread decline"
    else:
        scope = "Multi-city decline"

    # 3. Prioritise by revenue change. Order counts use all statuses.
    differences = (sales[current] - sales[previous]).sort_values()
    priority = differences.index[0]
    largest = abs(differences.iloc[0])
    priority_name = escape(str(priority))
    name = escape(str(product))
    rows = []
    for city, delta in differences.items():
        rows.append(f"""
        <tr><th scope="row">{escape(str(city))}</th>
        <td>{old[city]}</td><td>{new[city]}</td>
        <td>{money(sales.loc[city, previous])}</td>
        <td>{money(sales.loc[city, current])}</td>
        <td class="{'down' if delta < 0 else 'up'}">{money(delta)}</td></tr>""")

    # 4. Turn the findings into an offline page. No website or online API is used.
    html = f"""<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{name} · {after} sales investigation</title>
<style>{STYLE}</style>
<main>
<header><strong>SALES INVESTIGATION</strong><span>{before} → {after}</span></header>
<h1>{name}</h1>
<p class="lead">Revenue fell by <b>{money(decline)}</b>. {priority_name} recorded the largest
decrease, accounting for <b>{largest / decline:.2%}</b> of the net decline.</p>
<section class="metrics">
<div><small>Recorded orders</small><b>{old.sum()} → {new.sum()}</b></div>
<div><small>Cities with fewer orders</small><b>{fewer} of {total}</b></div>
<div><small>Cities falling to zero</small><b>{to_zero} of {total}</b></div>
</section>
<h2>{scope}</h2>
<p>Order counts include all statuses. Revenue includes completed orders only.</p>
<div class="scroll"><table>
<thead><tr><th scope="col">City</th><th colspan="2" scope="colgroup">Orders</th>
<th colspan="2" scope="colgroup">Revenue</th><th scope="col">Change</th></tr>
<tr><th scope="col">Ranked by decline</th><th>{before}</th><th>{after}</th>
<th>{before}</th><th>{after}</th><th>Revenue</th></tr></thead>
<tbody>{''.join(rows)}</tbody>
<tfoot><tr><th scope="row">Total</th><td>{old.sum()}</td><td>{new.sum()}</td>
<td>{money(product_totals[previous])}</td><td>{money(product_totals[current])}</td>
<td>{money(-decline)}</td></tr></tfoot></table></div>
<p class="check">City revenue matches the product total in both months.</p>
<h2>Where to start</h2>
<ol><li>Compare the {after} order export with the sales register in <b>{priority_name}</b>.
Check whether the product code or name changed.</li>
<li>Review daily inventory and listing availability. If both were normal, compare
store traffic and promotions across the two months.</li></ol>
<aside><strong>Evidence limit</strong> · A zero in an order column means the file contains no matching order.
Sales records alone cannot establish whether stock ran out or demand changed.</aside>
<footer>Source · data/sales.csv &nbsp; / &nbsp; Monthly comparison · {before} to {after}</footer>
</main></html>"""

    # 5. Use a timestamp so a second run keeps the earlier report.
    folder = Path(__file__).resolve().parent / "outputs"
    folder.mkdir(exist_ok=True)
    path = folder / f"investigation_{current}_{datetime.now():%Y%m%d_%H%M%S_%f}.html"
    path.write_text(html, encoding="utf-8")
    return path


# Changing these colours or spacing affects only the appearance.
STYLE = """
*{box-sizing:border-box}
body{margin:0;padding:28px;background:#edf3f3;color:#112f3a;font:16px/1.5 'Segoe UI',Arial,sans-serif}
main{max-width:990px;margin:auto;background:white;border-top:6px solid #08796e;padding:34px 48px}
header{display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px;color:#096d63;font-size:14px}
header strong{letter-spacing:2px}
h1{font-size:42px;line-height:1.14;letter-spacing:-1.4px;margin:28px 0 9px;overflow-wrap:anywhere}
.lead{font-size:19px;max-width:730px;margin:0}
.metrics{display:grid;grid-template-columns:repeat(3,1fr);background:#103b46;color:white;
padding:20px 0;border-radius:9px;margin:25px 0}
.metrics div{padding:0 22px}
.metrics div+div{border-left:1px solid #53727a}
.metrics b{display:block;font-size:28px;font-variant-numeric:tabular-nums}
small{font-size:14px;color:#b6e9de}
h2{margin:26px 0 2px;font-size:22px}p{margin:0 0 12px}
.scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse;white-space:nowrap;font-size:15px;font-variant-numeric:tabular-nums}
th,td{padding:10px 9px;text-align:right;border-bottom:1px solid #d5e1e4}
th:first-child{text-align:left}thead th{font-size:13px;color:#345462;background:#eff5f6}
thead tr:first-child th{color:#0c7368;text-align:center;padding:8px}
thead tr:first-child th:first-child{text-align:left}
thead tr:first-child th+th{border-left:2px solid white}
tfoot{font-weight:bold;background:#eef6f5}.down{color:#aa382f}.up{color:#0d6957}
.check{font-size:14px;color:#076856;margin:8px 0}
ol{padding-left:22px;margin:6px 0 18px}li{padding-left:4px;margin:5px 0}
aside{background:#fef5e2;border-left:3px solid #d39a40;padding:12px 16px;font-size:15px}
footer{margin-top:24px;color:#4b6670;font-size:13px}
@media(max-width:710px){body{padding:0}main{padding:24px 16px}.metrics{grid-template-columns:1fr;gap:12px}
.metrics div+div{border-left:0}.metrics b{font-size:23px}h1{font-size:35px}}
@page{size:A4;margin:12mm}
@media print{body,main{padding:0;background:white;font-size:12px}main{padding-top:10px}
.metrics{grid-template-columns:repeat(3,1fr);margin:12px 0;padding:10px 0;
print-color-adjust:exact;-webkit-print-color-adjust:exact}.metrics div{padding:0 10px}
.metrics small{font-size:12px}.metrics b{font-size:20px}h1{font-size:28px;margin-top:16px}
.lead{font-size:15px}h2{margin-top:12px;font-size:17px}
table,thead th{font-size:11px}td,th{padding:6px 4px}aside,.check,footer{font-size:11px}
.scroll{overflow:visible}}
"""
