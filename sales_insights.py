"""Step 16. Turn verified sales totals into a short English report.

Place this file next to main.py. In run(), after create_charts(...) and before
the last return folder, add these lines with the same indentation:

    from sales_insights import create_insights
    create_insights(clean, summary, products, folder, category)

Run python main.py. No API key or new packages are needed.
"""

from datetime import datetime
from fractions import Fraction
from pathlib import Path


def money(amount):
    """Format a whole number of rupees using Indian digit grouping."""
    digits = str(abs(int(amount)))
    parts = [digits[-3:]]
    rest = digits[:-3]
    while rest:
        parts.insert(0, rest[-2:])
        rest = rest[:-2]
    return ("-" if amount < 0 else "") + "₹" + ",".join(parts)


def movement(before, after):
    """A percentage needs a positive starting value."""
    if before == after:
        return "stayed flat"
    verb = "rose" if after > before else "fell"
    if before == 0:
        return verb
    rate = abs(after - before) / before
    return f"{verb} {rate:.2%}"


def growth_insights(products, earlier):
    """Rank positive gains in rupees and by rate. Keep ties and zero bases honest."""
    gains = products.loc[products["change_inr"] > 0]
    if gains.empty:
        return ["No product recorded a revenue increase."]

    # Absolute growth is the number of extra rupees earned.
    largest = int(gains["change_inr"].max())
    top = gains.loc[gains["change_inr"] == largest]
    names = ", ".join(top["product"])
    lines = [f"Largest rupee gain — {names} ({money(largest)}"
             + (" each)." if len(top) > 1 else ").")]

    # Relative growth uses the earlier month as its denominator.
    # Work with the original amounts so rounded percentages cannot create a tie.
    rates = {}
    for i, row in gains.iterrows():
        base = int(row[earlier])
        if base > 0:
            rates[i] = Fraction(int(row["change_inr"]), base)
    if not rates:
        lines.append("All gains started from zero revenue. Percentage growth is undefined.")
        return lines

    highest = max(rates.values())
    fastest = gains.loc[[i for i, rate in rates.items() if rate == highest]]
    lines.append(f'Fastest percentage growth — {", ".join(fastest["product"])} '
                 f'({float(highest):.2%}).')

    if len(top) == 1 and len(fastest) == 1:
        a, b = top.iloc[0], fastest.iloc[0]
        if a["product"] == b["product"] and a["category"] == b["category"]:
            lines.append("The same product led both measures.")
        elif a[earlier] > 0:
            gap = int(a["change_inr"]) - int(b["change_inr"])
            lines.append(
                f'{b["product"]} gained {money(b["change_inr"])} on a starting revenue of '
                f'{money(b[earlier])}. {a["product"]} gained {money(gap)} more, '
                f'but started at {money(a[earlier])}, so its growth rate was lower '
                f'({a["change_inr"] / a[earlier]:.2%}).'
            )
    if (gains[earlier] == 0).any():
        lines.append("Products starting from zero are excluded only from the percentage ranking.")
    return lines


def create_insights(clean, summary, products, folder, category=None):
    """Use the same clean orders, category and months as the dashboard."""
    earlier, later = summary.columns[:2]
    months = [earlier, later]
    labels = [datetime.strptime(m, "%Y-%m").strftime("%B %Y") for m in months]
    scope = "All categories" if category is None else str(summary.index[0])
    if any(products[later] - products[earlier] != products["change_inr"]):
        raise ValueError("Product changes do not match the monthly revenue figures.")
    orders = clean.loc[clean["status"] == "Completed"].copy()
    if category is not None:
        orders = orders.loc[orders["category"].str.lower() == category.strip().lower()].copy()
    orders["month"] = orders["order_date"].str[:7]
    orders = orders.loc[orders["month"].isin(months)].copy()
    orders["revenue"] = orders["quantity"] * orders["unit_price"]

    # Cross-check the input before writing a statement about it.
    totals = [int(summary[m].sum()) for m in months]
    for m, expected in zip(months, totals):
        actual = orders.loc[orders["month"] == m, "revenue"].sum()
        if int(actual) != expected or int(products[m].sum()) != expected:
            raise ValueError(f"Cannot generate insights. Revenue differs for {m}.")

    before, after = totals
    counts = [int(orders["month"].eq(m).sum()) for m in months]
    lines = ["Sales insights", f"{scope}  |  {labels[0]} to {labels[1]}",
             "Practice dataset  |  Completed orders only", "", "What changed",
             f"Revenue {movement(before, after)} from {money(before)} to {money(after)}.",
             f"Completed orders {movement(*counts)} from {counts[0]} to {counts[1]}."]
    if all(counts):
        old_aov, new_aov = before / counts[0], after / counts[1]
        lines.append(f"Average order value {movement(old_aov, new_aov)} "
                     f"from ₹{old_aov:,.2f} to ₹{new_aov:,.2f}.")
    else:
        lines.append("Average order value cannot be compared because one month had no completed orders.")

    lines.extend(["", "Product growth", *growth_insights(products, earlier)])

    # Explain a decline using observed quantities. A cause needs separate evidence.
    losses = products.loc[products["change_inr"] < 0]
    if not losses.empty:
        lines.extend(["", "Largest product decline"])
        biggest = losses.loc[losses["change_inr"] == losses["change_inr"].min()]
        for _, row in biggest.iterrows():
            match = (orders["product"] == row["product"]) & (
                orders["category"].str.lower() == row["category"].lower())
            items = orders.loc[match]
            units = [int(items.loc[items["month"] == m, "quantity"].sum()) for m in months]
            lines.append(f'{row["product"]} revenue fell by {money(-row["change_inr"])}. '
                         f'Units sold went from {units[0]} to {units[1]}.')
            if all(units) and items["unit_price"].nunique() == 1:
                lines.append(f'Each unit sold for {money(items["unit_price"].iloc[0])} in both months.')
        lines.append("Check stock availability and promotion history before explaining the decline.")

    report = "\n".join(lines) + "\n"
    path = Path(folder) / "business_insights.txt"
    path.write_text(report, encoding="utf-8")
    print("\n" + report.replace("₹", "INR ").replace("—", "-"))
    print("Saved insights in", path)
    return path


if __name__ == "__main__":
    print(__doc__)
