"""Step 15. Make five sales charts and a one-page overview using verified data.

Save beside main.py. In its run() function, just before the FINAL return folder,
after the revenue verification message, add these two indented lines:

    from sales_charts import create_charts
    create_charts(clean, summary, products, folder, category)

Run python main.py as usual. Nothing here modifies the input tables.
"""

from pathlib import Path
import pandas as pd
import seaborn as sns
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.patches import Rectangle, FancyBboxPatch
from matplotlib.transforms import Bbox

# Colour choices are shared across the five plots.
INK, TEXT, MUTED = "#132E3E", "#264154", "#50677B"
EARLY, LATE = "#9CAFC9", "#255BC4"
GAIN, LOSS, GOLD = "#007965", "#C5463C", "#D69D3D"
PAPER, HAIRLINE = "#F0F4F7", "#DCE5EB"


def rupees(value, signed=False):
    """Print Indian currency groups, for example ₹1,54,227."""
    amount = abs(int(value))
    digits = str(amount)
    groups = [digits[-3:]]
    rest = digits[:-3]
    while rest:
        groups.insert(0, rest[-2:])
        rest = rest[:-2]
    sign = "−" if value < 0 else ("+" if signed and value > 0 else "")
    return sign + "₹" + ",".join(groups)


def month_name(month):
    return pd.Timestamp(month + "-01").strftime("%b %Y")


def change_text(old, new):
    if old == 0:
        return "No prior base" if new else "Unchanged"
    return f"{100 * (new - old) / old:+.2f}%".replace("-", "−")


def create_charts(clean, summary, products, folder, category=None):
    """Use the DataFrames from main.run after the review and reconciliation checks."""
    earlier, later = summary.columns[:2]
    labels = [month_name(earlier), month_name(later)]
    totals = [int(summary[m].sum()) for m in (earlier, later)]
    rows = clean.copy()
    if category is not None:
        rows = rows[rows["category"].str.lower() == category.strip().lower()].copy()
    rows["month"] = rows["order_date"].str[:7]
    completed = rows[rows["status"] == "Completed"].copy()
    completed["revenue"] = completed["quantity"] * completed["unit_price"]

    # The trend includes every available month. The other charts use the selected dates.
    all_months = sorted(clean["order_date"].str[:7].unique())
    revenue = completed.groupby("month")["revenue"].sum().reindex(all_months, fill_value=0)
    counts = [int(completed["month"].eq(m).sum()) for m in (earlier, later)]
    if [int(revenue[m]) for m in (earlier, later)] != totals:
        raise ValueError("Chart totals disagree with the selected category or months.")
    status = rows.loc[rows["month"] == later, "status"].value_counts()
    ranked = products.sort_values("change_inr", kind="stable").reset_index(drop=True)
    groups = summary.sort_values(earlier, ascending=False)
    scope = str(summary.index[0]) if category is not None else "All categories"

    # Extra vertical space keeps longer product lists readable.
    width, height = 1480, 1050 + max(0, len(ranked) - 8) * 38
    height = max(height, 740 + 85 * len(groups))
    fig = Figure(figsize=(width / 100, height / 100), dpi=100, facecolor=PAPER)
    FigureCanvasAgg(fig)  # Save PNGs directly, including on machines without a display.
    panels = {}

    # Helpers below place headings and axes using distances from the top left.
    def text(x, y, label, size=11, color=TEXT, bold=False, align="left"):
        fig.text(x / width, 1 - y / height, label, va="center", ha=align,
                 color=color, fontsize=size, fontfamily="DejaVu Sans",
                 weight="bold" if bold else "normal", parse_math=False)

    def axes(x, y, w, h):
        ax = fig.add_axes([x/width, 1-(y+h)/height, w/width, h/height])
        ax.axis("off")
        return ax

    def panel(key, x, y, w, h, title, subtitle):
        panels[key] = (x, y, w, h)
        shape = FancyBboxPatch((x/width, 1-(y+h)/height), w/width, h/height,
                                boxstyle="round,pad=0,rounding_size=0.009",
                                transform=fig.transFigure, facecolor="white",
                                edgecolor=HAIRLINE, linewidth=0.8, zorder=-1)
        fig.add_artist(shape)
        text(x + 26, y + 35, title, 14, INK, True)
        if category is not None and key != "04_category_comparison":
            subtitle = scope + "   /   " + subtitle
        text(x + 26, y + 64, subtitle, 10.5, MUTED)

    # Header. Show the effect of order volume and spend per completed order.
    fig.add_artist(Rectangle((0, 1 - 170/height), 1, 170/height, color=INK,
                             transform=fig.transFigure, zorder=-1))
    text(40, 37, "SALES REPORT     /     " + scope.upper(), 10.5, "#8CDFCF", True)
    text(40, 84, "Sales performance", 24, "white", True)
    text(40, 128, labels[1] + " compared with " + labels[0], 12, "#D7E4F1")
    average = [v / n if n else None for v, n in zip(totals, counts)]
    aov_text = "N/A" if average[1] is None else f"₹{average[1]:,.2f}"
    aov_delta = "No comparison" if None in average else change_text(*average)
    for x, label, value, delta in [
        (638, "REVENUE", rupees(totals[1]), change_text(*totals)),
        (921, "COMPLETED ORDERS", f"{counts[1]:,}", change_text(*counts)),
        (1195, "AVG. ORDER VALUE", aov_text, aov_delta)
    ]:
        text(x, 41, label, 10, "#C0D2E3", True)
        text(x, 86, value, 21, "white", True)
        color = "#FFAEA4" if delta.startswith("−") else "#8CDFCF"
        text(x, 130, delta, 13, color, True)

    # 1. A bar chart compares the two months on the same zero-based scale.
    panel("01_monthly_revenue", 32, 192, 407, 322, "Monthly revenue", "Completed orders only")
    ax = axes(55, 292, 360, 168)
    ax.set(xlim=(-.5, 1.5), ylim=(0, max(1, max(totals))*1.25))
    ax.bar([0, 1], totals, width=.57, color=[EARLY, LATE])
    ax.axhline(0, color=HAIRLINE, lw=1.6)
    for i, value in enumerate(totals):
        ax.annotate(rupees(value), (i, value), xytext=(0, 8), textcoords="offset points",
                    ha="center", fontsize=12, fontweight="bold", color=INK)
        text(145 + i*180, 485, labels[i], 11, MUTED, align="center")

    # 2. Trend across the available sales history, in chronological order.
    panel("02_revenue_trend", 459, 192, 513, 322, "Revenue trend",
          "Completed orders across all available months")
    ax = axes(486, 287, 459, 173)
    values = revenue.to_numpy(dtype=float)
    x_values = list(range(len(values)))
    ax.set(xlim=(-.36, len(values)-.64), ylim=(0, max(1, max(values))*1.28))
    for fraction in [0, .33, .66, 1]:
        ax.axhline(max(values)*fraction, color=HAIRLINE, lw=.7, zorder=0)
    ax.fill_between(x_values, values, color=LATE, alpha=.07)
    ax.plot(x_values, values, color=LATE, lw=2.6, marker="o", markersize=8,
            markeredgecolor="white", markeredgewidth=1.5)
    # Keep first and last labels visible on longer practice datasets.
    positions = list(range(len(values))) if len(values) <= 4 else [0, len(values)//2, len(values)-1]
    for i in positions:
        place = "left" if len(values)>4 and i==0 else ("right" if len(values)>4 and i==len(values)-1 else "center")
        ax.annotate(rupees(values[i]), (i, values[i]), xytext=(0, 13), textcoords="offset points",
                    ha=place, fontsize=11, fontweight="bold", color=INK)
        ax.annotate(month_name(all_months[i]), (i, 0), xytext=(0, -21),
                    textcoords="offset points", ha=place, fontsize=10, color=MUTED)

    # 3. Every valid order is counted here, including cancellations and refunds.
    panel("03_order_status", 992, 192, 456, 322, "Order status", labels[1] + "   /   All orders")
    ax = axes(1008, 301, 178, 178)
    names = ["Completed", "Cancelled", "Refunded"]
    sizes = [int(status.get(name, 0)) for name in names]
    colors = sns.color_palette([GAIN, GOLD, "#9083C9"])
    if sum(sizes):
        ax.pie(sizes, colors=colors, startangle=90, counterclock=False,
               wedgeprops={"width": .24, "edgecolor": "white", "linewidth": 1.3})
    text(1097, 382, f"{sum(sizes):,}", 19, INK, True, "center")
    text(1097, 410, "orders", 10, MUTED, align="center")
    for i, (name, size, color) in enumerate(zip(names, sizes, colors)):
        y = 337 + i*52
        text(1190, y, "●", 11, color)
        text(1211, y, name, 10.5)
        text(1421, y, f"{size:,}", 12, INK, True, "right")

    # 4. Compare individual categories with paired horizontal bars.
    h = height - 588
    panel("04_category_comparison", 32, 534, 618, h, "Revenue by category",
          "Completed orders in each comparison month")
    text(58, 637, "●", 12, EARLY)
    text(79, 637, labels[0], 10.5)
    text(195, 637, "●", 12, LATE)
    text(216, 637, labels[1], 10.5)
    top, space = 667, h - 153
    gap = space / len(groups)
    peak = max(1, int(groups[[earlier, later]].max().max()))
    for i, (name, row) in enumerate(groups.iterrows()):
        y = top + (i + .5)*gap
        text(58, y, str(name), 11, INK, True)
        for month, offset, shade in [(earlier, -13, EARLY), (later, 13, LATE)]:
            value = int(row[month])
            bar = axes(188, y+offset-9, 300, 18)
            bar.barh(0, value, color=shade, height=1)
            bar.set(xlim=(0, peak), ylim=(-.5,.5))
            text(621, y+offset, rupees(value), 11, TEXT, month == later, "right")

    # 5. Align all changes to the same zero line. Colour and signs show direction.
    panel("05_product_change", 670, 534, 778, h, "Revenue change by product",
          labels[1] + " minus " + labels[0] + "   /   Completed orders")
    text(698, 637, "PRODUCT", 9.5, MUTED, True)
    text(1290, 637, "CHANGE", 9.5, MUTED, True, "right")
    text(1421, 637, "CHANGE %", 9.5, MUTED, True, "right")
    delta = ranked["change_inr"].to_numpy(dtype=float)
    max_delta = max(1, max(abs(delta)))
    low, high = min(-.12*max_delta, min(delta)), max(.12*max_delta, max(delta))
    ax = axes(891, top, 271, space)
    ax.set(xlim=(low, high), ylim=(len(ranked)-.5, -.5))
    ax.axvline(0, color="#9EAFC0", lw=1, zorder=0)
    bar_colors = [LOSS if d < 0 else GAIN if d > 0 else MUTED for d in delta]
    ax.barh(range(len(delta)), delta, color=bar_colors, height=min(.46,18*len(delta)/space))
    for i, row in ranked.iterrows():
        y = top + (i+.5)*space/len(delta)
        text(698, y, str(row["product"]), 10.5)
        text(1290, y, rupees(row["change_inr"], True), 10.5, INK, True, "right")
        pct = change_text(row[earlier], row[later]) if row[earlier] else "N/A"
        if row[earlier] and row["change_inr"] == 0:
            pct = "0.00%"
        text(1421, y, pct, 10.5, bar_colors[i], True, "right")

    text(37, height-28, "Practice sales data    /    Amounts in INR", 10, MUTED)
    text(1443, height-28, "Source: data/sales.csv", 10, MUTED, align="right")

    # Export a complete overview and the five panels as separate PNG files.
    out = Path(folder) / "charts"
    out.mkdir(exist_ok=True)
    fig.savefig(out / "sales_overview.png", dpi=150)
    for key, (x, y, w, h) in panels.items():
        area = Bbox.from_bounds((x-12)/100, (height-y-h-12)/100, (w+24)/100, (h+24)/100)
        fig.savefig(out / f"{key}.png", dpi=180, bbox_inches=area)
    fig.clear()
    print("Saved five charts and an overview in", out)
    return out


if __name__ == "__main__":
    print(__doc__)
