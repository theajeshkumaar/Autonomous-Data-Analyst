"""Step 17. Run locally with python -m streamlit run dashboard.py

Keep this file next to main.py, product_trends.py, data_cleaner.py and
sales_insights.py. Uploads use the same eight columns as data/sales.csv.
The interactive view runs in memory. It does not replace the original CSV.
"""
from datetime import datetime
from html import escape
from tempfile import TemporaryDirectory

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from data_cleaner import SOURCE, FIELDS, clean_sales, make_test_data
from main import analyse
from sales_insights import create_insights, money

st.set_page_config(page_title="Sales explorer", page_icon="📊", layout="wide")
BLUE, TEAL, RED, LIGHT = "#335FC6", "#0A8B75", "#D35448", "#B7C8EE"
st.markdown("""
<style>
.block-container {max-width: 1580px; padding-top: 3.8rem; padding-bottom: 3rem}
[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {padding-top: 2.8rem}
[data-testid="stSidebar"] {background: color-mix(in srgb,var(--background-color) 94%,#557bbc);}
[data-testid="stVerticalBlockBorderWrapper"] {border-radius: 14px}
[data-testid="stTabs"] [role="tab"] p {font-size: 0.96rem; font-weight: 600}
[data-testid="stTabs"] [data-baseweb="tab-list"] {gap: 1.7rem}
[data-testid="stTabs"] [aria-selected=true] {color:#288773}
[data-testid="stTabs"] [data-baseweb="tab-highlight"] {background:#128372}
.desk {font-size:1.28rem; font-weight:750; letter-spacing:-.5px; margin-bottom:.3rem}
.desk b {display:inline-flex; vertical-align:middle; align-items:end; justify-content:center;
         background:#123A45; gap:3px; padding:9px; border-radius:9px; margin-right:9px}
.desk i {width:4px; height:9px; background:#B0E9DB; border-radius:1px}
.desk i:nth-child(2) {height:16px}.desk i:nth-child(3) {height:22px; background:white}
.head {font-size:clamp(1.65rem,3vw,2.08rem); line-height:1.3; letter-spacing:-1px;font-weight:750}
.note {opacity:.74;font-size:.91rem;line-height:1.45;margin-top:3px}
.kpis {display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin:15px 0 5px}
.kpi {padding:17px 20px 18px;border-radius:13px;border:1px solid #879BAB48}
.kpi:first-child {background:#123A45;color:white;border-color:#123A45}
.kpi small {opacity:.85;font-size:.88rem;font-weight:550}
.kpi strong {display:block; font-size:clamp(1.36rem,2.2vw,2rem);letter-spacing:-.8px;margin:6px 0}
.kpi em {font-size:.83rem; font-weight:650; font-style:normal;border-radius:6px;padding:3px 7px}
.up{background:#dff5ec;color:#00604E}.down{background:#FFE6E0;color:#A53227}
.flat{background:#E8EDF3;color:#45576A}
.plotname{font-size:1.1rem;font-weight:700;letter-spacing:-.25px}
.brief{margin-bottom:14px;padding:15px 19px;border-radius:0 10px 10px 0;background:#1588710E;
       border-left:4px solid #128372;line-height:1.6;font-size:.96rem}
@media (max-width:1100px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:540px){.kpi{padding:13px 10px}.kpi strong{font-size:1.19rem}.kpis{gap:8px}}
</style>
""", unsafe_allow_html=True)


def month_name(month):
    return datetime.strptime(month, "%Y-%m").strftime("%b %Y")


def csv_bytes(table):
    return table.to_csv(index=False).encode("utf-8-sig")


def metric(title, before, after, kind):
    """The change rate is undefined for a zero or missing starting value."""
    if after is None:
        value = "N/A"
    elif kind == "money":
        value = money(after)
    elif kind == "average":
        value = f"₹{after:,.2f}"
    else:
        value = f"{after:,}"
    style, delta = "flat", "No baseline"
    if after is None:
        delta = "No orders"
    elif before:
        rate = (after - before) / before
        style = "up" if rate > 0 else "down" if rate < 0 else "flat"
        delta = f"{rate:+.2%}" if rate else "Unchanged"
    return (f'<div class="kpi"><small>{title}</small><strong>{value}</strong>'
            f'<em class="{style}">{delta}</em></div>')


def caption(title, detail):
    st.markdown(f'<div class="plotname">{escape(title)}</div>'
                f'<div class="note">{escape(detail)}</div>', unsafe_allow_html=True)


def chart(fig, height=265, legend=False):
    """Apply one consistent chart design. Hover over any bar or point for figures."""
    fig.update_layout(height=height, template="none", showlegend=legend,
                      margin=dict(l=8, r=15, b=10, t=8),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      font=dict(family="Arial, sans-serif", color="#74859D", size=13),
                      legend=dict(orientation="h", y=-0.16, x=0.5, xanchor="center"),
                      hoverlabel=dict(bgcolor="#123A45", font_color="white"))
    fig.update_xaxes(automargin=True, showgrid=False)
    fig.update_yaxes(automargin=True, gridcolor="rgba(128,149,169,.20)", zeroline=False)
    st.plotly_chart(fig, theme=None, config={"displayModeBar": False, "scrollZoom": False})


# 1. Streamlit reruns this script after each selection. Always start with raw data.
with st.sidebar:
    st.markdown('<div class="desk"><b><i></i><i></i><i></i></b>Sales explorer</div>',
                unsafe_allow_html=True)
    source = st.selectbox("Data source", ["Practice sales", "Test with errors", "Upload CSV"])
    file = SOURCE
    if source == "Upload CSV":
        st.caption("Use the same order columns and whole INR prices as the practice data.")
        st.download_button("Download example CSV", SOURCE.read_bytes(), "example_sales.csv", "text/csv", on_click="ignore")
        file = st.file_uploader("Sales file", type=["csv"])

if file is None:
    st.info("Choose a CSV in the sidebar to check its data quality.")
    st.write("Required columns", FIELDS)
    st.stop()

try:
    raw = pd.read_csv(file, dtype="string", keep_default_na=False,
                      skip_blank_lines=False, encoding="utf-8-sig")
    if source == "Test with errors":
        raw = make_test_data(raw)
    clean, review, corrected = clean_sales(raw)
except (ValueError, KeyError, OSError, OverflowError) as error:
    st.error(f"Could not read these orders. {error}")
    st.stop()

# 2. Pause if any orders require human review. Never fill an unknown price with zero.
if not review.empty:
    st.title("Review orders")
    st.warning(f"{len(review)} of {len(raw)} rows need review. Revenue calculations are paused.")
    if source == "Test with errors":
        st.write("These are deliberate errors in a copy. Select Practice sales to return.")
    st.dataframe(review, hide_index=True)
    st.download_button("Download error report", csv_bytes(review), "error_report.csv", "text/csv", on_click="ignore")
    st.stop()
if clean.empty:
    st.warning("This file has no orders. Choose another data source.")
    st.stop()

# 3. Select the scope and two months, starting with the most recent pair.
with st.sidebar:
    city = st.selectbox("City", [None] + sorted(clean.city.unique()),
                        format_func=lambda x: x if x is not None else "All cities")
    local = clean if city is None else clean.loc[clean.city == city]
    category = st.selectbox("Category", [None] + sorted(local.category.unique()),
                            format_func=lambda x: x if x is not None else "All categories")
    scope = local if category is None else local.loc[local.category.str.lower() == category.lower()]
    months = sorted(scope.order_date.str[:7].unique())
if len(months) < 2:
    st.info("This selection needs orders in at least two months. Change the city or category.")
    st.stop()

with st.sidebar:
    prior = st.selectbox("Earlier month", months[:-1], index=len(months)-2, format_func=month_name)
    later_options = [m for m in months if m > prior]
    latest = st.selectbox("Later month", later_options, index=len(later_options)-1, format_func=month_name)
    st.divider()
    st.caption(f"{len(clean):,} valid rows · {corrected:,} status corrections")
    st.caption("Revenue includes completed orders only. Prices are in INR.")

# 4. Use the verified Step 14 calculations and Step 16 English report.
try:
    summary, products = analyse(local, category, [prior, latest])
    with TemporaryDirectory() as folder:
        report = create_insights(local, summary, products, folder, category).read_text(encoding="utf-8")
except (ValueError, KeyError, OSError, OverflowError) as error:
    st.warning(str(error))
    st.stop()

scope_text = f"{city or 'All cities'}  ·  {category or 'All categories'}"
report = report.replace("Practice dataset  |  Completed orders only",
                        f"{source}  |  {city or 'All cities'}  |  Completed orders only")
orders = scope.copy()
orders["month"] = orders.order_date.str[:7]
completed = orders.loc[orders.status == "Completed"].copy()
completed["revenue"] = completed.quantity * completed.unit_price
pair = [prior, latest]
before, after = [int(summary[m].sum()) for m in pair]
counts = [int(completed.month.eq(m).sum()) for m in pair]
units = [int(completed.loc[completed.month == m, "quantity"].sum()) for m in pair]
aovs = [v/n if n else None for v,n in zip([before,after],counts)]
period = f"{month_name(latest)} compared with {month_name(prior)}"

# 5. Display the metrics and an English summary that updates with the filters.
left, right = st.columns([3.6, 1], vertical_alignment="center")
with left:
    st.markdown(f'<div class="head">Sales performance</div>'
                f'<div class="note">{period} &nbsp; · &nbsp; {escape(scope_text)}</div>',
                unsafe_allow_html=True)
with right:
    st.download_button("Download insights", report, "business_insights.txt", "text/plain",
                       icon=":material/download:", width="stretch", on_click="ignore")
cards = [metric("Revenue", before, after, "money"),
         metric("Completed orders", *counts, "count"),
         metric("Avg. order value", *aovs, "average"),
         metric("Units sold", *units, "count")]
st.markdown('<div class="kpis">' + "".join(cards) + '</div>', unsafe_allow_html=True)

overview, product_tab, order_tab, insights = st.tabs(["Overview", "Products", "Orders", "Insights"])

with overview:
    a, b = st.columns(2)
    with a, st.container(border=True):
        caption("Revenue trend", "All available months for this selection")
        series = completed.groupby("month").revenue.sum().reindex(months, fill_value=0)
        values = [int(v) for v in series]
        positions = ["top center"] * len(values)
        if max(values)*.25 < values[-1] < values[-2]:
            positions[-1] = "bottom center"
        fig = go.Figure(go.Scatter(
            x=[month_name(m) for m in months], y=values, mode="lines+markers+text",
            text=[money(v) if len(months) <= 5 or m in pair else "" for m,v in zip(months,values)],
            textposition=positions,
            textfont=dict(color="#5379CA", size=13),
            customdata=[money(v) for v in values], hovertemplate="%{x}<br>%{customdata}<extra></extra>",
            fill="tozeroy", fillcolor="rgba(55,100,205,.09)", line=dict(color=BLUE,width=3),
            marker=dict(size=10, color=BLUE, line=dict(width=2, color="white"))))
        fig.update_xaxes(type="category", range=[-.33,len(months)-.67])
        fig.update_yaxes(range=[0,max(1,max(values))*1.28], tickprefix="₹", tickformat="~s")
        chart(fig)
    with b, st.container(border=True):
        caption("Category revenue", "Completed orders in the two selected months")
        bars = summary.sort_values(prior, ascending=False)
        fig = go.Figure()
        for m,color in zip(pair,[LIGHT,TEAL]):
            vals = [int(v) for v in bars[m]]
            fig.add_bar(x=[escape(str(c)) for c in bars.index],y=vals, name=month_name(m),
                        marker_color=color, customdata=[money(v) for v in vals],
                        hovertemplate="%{x} · "+month_name(m)+"<br>%{customdata}<extra></extra>")
        fig.update_layout(barmode="group",bargap=.34,bargroupgap=.10)
        fig.update_yaxes(tickprefix="₹",tickformat="~s",rangemode="tozero")
        chart(fig,legend=True)

    largest = products.loc[products.change_inr.abs().idxmax()]
    change = int(largest.change_inr)
    headline = "All products recorded the same revenue in both months."
    if change:
        verb = "fell" if change < 0 else "rose"
        headline = (f"{escape(str(largest['product']))} revenue {verb} by {money(abs(change))}, "
                    f"from {money(largest[prior])} to {money(largest[latest])}.")
    st.markdown('<div class="brief"><b>Largest product movement</b> &nbsp; '+headline+'</div>',
                unsafe_allow_html=True)
    st.download_button("Download category summary",csv_bytes(summary.reset_index()),
                       "category_summary.csv","text/csv", on_click="ignore")

with product_tab:
    caption("Product growth", "Switch between the size of the gain and its growth rate.")
    mode = st.radio("Rank products by", ["Change in rupees", "Percentage growth"], horizontal=True)
    metric_name = "change_inr" if mode == "Change in rupees" else "change_pct"
    ranked = products.dropna(subset=[metric_name]).sort_values(metric_name)
    if not ranked.empty:
        vals = [float(v) for v in ranked[metric_name]]
        labels = [(("+" if v>0 else "") + money(int(v))) if metric_name=="change_inr"
                  else f"{v:+.2f}%" for v in vals]
        names = [escape(str(x)) for x in ranked["product"]]
        if len(set(names)) < len(names):
            names = [f"{p} ({escape(str(c))})" for p,c in zip(names,ranked.category)]
        fig = go.Figure(go.Bar(x=vals,y=names,orientation="h",customdata=labels,
                         marker_color=[TEAL if v>=0 else RED for v in vals],
                         hovertemplate="%{y}<br>%{customdata}<extra></extra>"))
        fig.update_xaxes(showgrid=True,gridcolor="rgba(128,149,169,.20)",zeroline=True,
                         zerolinecolor="#8C9FB7",ticksuffix="%" if metric_name=="change_pct" else "",
                         tickprefix="₹" if metric_name=="change_inr" else "")
        chart(fig,height=max(230,min(len(vals)*40+50,900)))
    if metric_name=="change_pct" and len(ranked)<len(products):
        st.caption("A product without earlier revenue has no percentage baseline.")
    st.dataframe(products, hide_index=True)
    st.download_button("Download products",csv_bytes(products),"product_trends.csv","text/csv", on_click="ignore")

with order_tab:
    caption("Order explorer", "Both selected months, including cancellations and refunds")
    chosen = st.selectbox("Show orders",["All statuses","Completed","Cancelled","Refunded"])
    selected = orders.loc[orders.month.isin(pair)]
    if chosen != "All statuses":
        selected = selected.loc[selected.status == chosen]
    selected = selected[FIELDS].sort_values("order_date", ascending=False)
    st.caption(f"{len(selected):,} matching orders")
    st.dataframe(selected,hide_index=True)
    st.download_button("Download filtered orders",csv_bytes(selected),"orders.csv","text/csv", on_click="ignore")

with insights:
    caption("Business insights", "Calculated directly from the selected orders using Step 16 rules")
    for section in report.split("\n\n")[1:]:
        lines = section.strip().splitlines()
        if lines:
            with st.container(border=True):
                st.markdown("**" + lines[0] + "**")
                for line in lines[1:]:
                    st.text(line)
