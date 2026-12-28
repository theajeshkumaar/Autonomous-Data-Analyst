"""Step 19. Explain the arithmetic behind a change in completed-order revenue.

The existing data cleaner runs before this module. One row is one order.
Run check_ask_sales.py to test the calculations without opening Streamlit.
"""
import sqlite3
from contextlib import closing
from datetime import datetime
from fractions import Fraction

import pandas as pd

from data_cleaner import FIELDS
from sales_insights import money, movement


def month_label(key):
    return datetime.strptime(key, "%Y-%m").strftime("%B %Y")


def amount(value, signed=False):
    """Preserve whole rupees, showing paise for fractional price effects."""
    if value is None or pd.isna(value):
        return "N/A"
    paise = round(Fraction(value) * 100)
    rupees, remainder = divmod(abs(paise), 100)
    sign = "−" if paise < 0 else "+" if signed and paise else ""
    return sign + money(rupees) + (f".{remainder:02d}" if remainder else "")


def monthly_evidence(sales, months, filters):
    """Cross-check the SQL groups against the original rows using Pandas."""
    sql = """SELECT substr(order_date, 1, 7) AS month,
       category, product, COUNT(*) AS orders,
       SUM(quantity) AS units,
       SUM(quantity * unit_price) AS revenue,
       MIN(unit_price) AS lowest, MAX(unit_price) AS highest
FROM sales
WHERE status = :status
  AND substr(order_date, 1, 7) IN (:earlier, :later)"""
    params = dict(status="Completed", earlier=months[0], later=months[1])
    # Only allow known column names. Always bind the values separately.
    if set(filters) - {"city", "category", "product"}:
        raise ValueError("Use a city, category or product to filter the investigation.")
    for key in ("city", "category", "product"):
        if key in filters:
            sql += f"\n  AND {key} = :{key}"
            params[key] = filters[key]
    sql += "\nGROUP BY month, category, product\nORDER BY month, category, product;"
    with closing(sqlite3.connect(":memory:")) as db:
        sales[FIELDS].to_sql("sales", db, index=False)
        db.execute("PRAGMA query_only = ON")
        sql_rows = db.execute(sql, params).fetchall()

    done = sales[sales.status == "Completed"].copy()
    done["month"] = done.order_date.str[:7]
    done = done[done.month.isin(months)]
    for key, value in filters.items():
        done = done[done[key] == value]
    if done.empty:
        raise ValueError("No completed orders match these filters in either month.")
    done = done.assign(revenue=done.quantity * done.unit_price)
    totals = done.groupby(["month", "category", "product"]).agg(
        orders=("order_id", "size"), units=("quantity", "sum"),
        revenue=("revenue", "sum"), lowest=("unit_price", "min"), highest=("unit_price", "max")
    ).reset_index()
    if sql_rows != list(totals.itertuples(index=False, name=None)):
        raise ValueError("SQL and Pandas disagree. Check the monthly product totals.")
    return totals, sql, params


def product_changes(totals, months):
    """Split each product's change into units and weighted unit price effects."""
    records = []
    for (category, product), pair in totals.groupby(["category", "product"]):
        by_month = pair.set_index("month")
        old, new = [int(by_month.revenue.get(m, 0)) for m in months]
        old_q, new_q = [int(by_month.units.get(m, 0)) for m in months]
        # No sales for a product means no observed price in that month.
        p0 = Fraction(old, old_q) if old_q else None
        p1 = Fraction(new, new_q) if new_q else None
        volume = price = None
        if old_q and new_q:
            # Change the number of units first. Then change the price.
            volume = (new_q - old_q) * p0
            price = new_q * (p1 - p0)
            if volume + price != new - old:
                raise ValueError("The price and quantity calculations did not reconcile.")
        records.append(dict(category=category, product=product, before=old, after=new,
                            delta=new-old, units0=old_q, units1=new_q, price0=p0, price1=p1,
                            volume=volume, price=price,
                            fixed=bool(old_q and new_q and pair.lowest.min() == pair.highest.max())))
    return pd.DataFrame(records)


def investigate(sales, later, filters=None, earlier=None, expected=""):
    """Use the previous calendar month unless the question names a baseline."""
    filters = dict(filters or {})
    earlier = earlier or str(pd.Period(later, freq="M") - 1)
    if earlier >= later:
        raise ValueError("Use an earlier baseline month and a later target month.")
    available = set(sales.order_date.str[:7])
    months = (earlier, later)
    for m in months:
        if m not in available:
            raise ValueError(f"No records for {month_label(m)}. Choose two months with data.")
    totals, sql, params = monthly_evidence(sales, months, filters)
    products = product_changes(totals, months)
    categories = products.groupby("category", as_index=False)[["before", "after", "delta"]].sum()
    monthly = totals.groupby("month")[["orders", "revenue", "units"]].sum().reindex(months, fill_value=0)
    before, after = map(int, monthly.revenue)
    net = after - before
    direction = "increase" if net > 0 else "decrease" if net < 0 else "no change"
    for table in (categories, products):
        if tuple(table[["before", "after", "delta"]].sum()) != (before, after, net):
            raise ValueError("The breakdown does not match the two monthly totals.")
        table.sort_values("delta", ascending=net < 0, kind="stable", inplace=True, ignore_index=True)
    # If revenue fell, start with the largest decline. For growth, start with the largest gain.
    driver = products.iloc[0]
    others = products.iloc[1:].delta
    gains = int(others[others > 0].sum())
    losses = int(others[others < 0].sum())
    rest = gains + losses
    if int(driver.delta) + rest != net:
        raise ValueError("Product contributions do not match the overall change.")
    return dict(months=months, filters=filters, monthly=monthly, before=before, after=after,
                delta=net, direction=direction, expected=expected, driver=driver, rest=rest,
                gains=gains, losses=losses, products=products, categories=categories,
                sql=sql, params=params)


def explain_product(row):
    """State only what the sales records can show about the leading product."""
    name = row["product"]
    units = f"Sales of {name} went from {row.units0} to {row.units1} units."
    if not (row.units0 and row.units1):
        return units + " A price comparison needs sales in both months."
    if row.fixed:
        change = int(row.units1 - row.units0)
        if change:
            more = "more" if change > 0 else "fewer"
            return (units + f" At the same price of {amount(row.price0)} per unit, "
                    f"selling {abs(change)} {more} units accounts for {amount(row.delta, True)}.")
        return units + f" The price stayed at {amount(row.price0)}."
    return (units + f" The average selling price per unit went from {amount(row.price0)} "
            f"to {amount(row.price1)}. The quantity change accounts for {amount(row.volume, True)} "
            f"at the earlier price. The price change accounts for {amount(row.price, True)} "
            "at the later quantity.")


def narrative(report):
    """Create the same summary for the browser and for a downloadable text file."""
    r = report
    old, new = map(month_label, r["months"])
    before, after, net = r["before"], r["after"], r["delta"]
    lead = r["driver"]
    scope = " · ".join(r["filters"].values()) or "All sales"
    lines = [f"{scope}  |  {old} to {new}  |  Completed orders",
             f"Revenue {movement(before, after)} from {money(before)} to {money(after)} "
             f"({amount(net, True)})."]
    counts = list(map(int, r["monthly"].orders))
    units = list(map(int, r["monthly"].units))
    line = f"Completed orders went from {counts[0]} to {counts[1]} and units sold from {units[0]} to {units[1]}."
    if all(counts):
        old_aov, new_aov = Fraction(before, counts[0]), Fraction(after, counts[1])
        line += (f" Average order value {movement(float(old_aov), float(new_aov))} "
                 f"from {amount(old_aov)} to {amount(new_aov)}.")
    else:
        line += " One month had no completed orders in this selection."
    lines.append(line)
    cats = r["categories"]
    if int(cats.iloc[0].delta):
        cat = cats.iloc[0]
        lines.append(f"{cat.category} revenue {movement(int(cat.before), int(cat.after))} "
                     f"from {money(cat.before)} to {money(cat.after)} ({amount(cat.delta, True)}).")
    if int(lead.delta) or len(r["products"]) == 1:
        lines.append(explain_product(lead))
    else:
        lines.append("Each product recorded the same revenue in the two months.")
    if len(r["products"]) > 1:
        other = f"All other products combined contributed {amount(r['rest'], True)}"
        if lead.delta < 0 and r["rest"] > 0:
            other = f"The net gain on other products offset {amount(r['rest'])} of the decline in {lead['product']}"
        lines.append(other + f" ({amount(r['gains'])} in gains and {amount(abs(r['losses']))} in declines).")
    lines.append("The order records show what changed. To investigate why customers bought fewer or "
                 "more units, check stock levels, promotions and customer feedback.")
    return lines
