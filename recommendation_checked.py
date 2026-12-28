"""Autonomous Data Analyst | Steps 61.23 to 61.36.

Run normally:    python recommendation_checked.py
Test the guard:  python recommendation_checked.py --test-mismatch

Keep this file, recommendation_engine.py and city_report.py together.
The input is data/sales.csv. Reports are written to outputs/.
"""

from argparse import ArgumentParser
from pathlib import Path
import math
import pandas as pd
import webbrowser
from city_report import save_city_report
from recommendation_engine import generate_recommendations


PREVIOUS = "2026-10"
CURRENT = "2026-11"
SOURCE = Path(__file__).resolve().parent / "data" / "sales.csv"


def read_orders(source):
    """The sample has one row per order. Keep all statuses for investigation."""
    df = pd.read_csv(source, dtype={"order_id": str})
    required = {"order_id", "order_date", "city", "product",
                "quantity", "unit_price", "status"}
    missing = required.difference(df.columns)
    if missing:
        raise ValueError("Missing columns: " + ", ".join(sorted(missing)))

    for column in ["order_id", "city", "product", "status"]:
        df[column] = df[column].astype("string").str.strip()
        if df[column].isna().any() or df[column].eq("").any():
            raise ValueError(f"Check missing values in {column}.")

    if df["order_id"].duplicated().any():
        raise ValueError("Duplicate order IDs. Check the sales file before summing.")
    if not df["status"].isin(["Completed", "Cancelled", "Refunded"]).all():
        raise ValueError("Unknown order status. Check the status column.")

    df["month"] = pd.to_datetime(
        df["order_date"], format="%Y-%m-%d", errors="coerce"
    ).dt.strftime("%Y-%m")
    if df["month"].isna().any():
        raise ValueError("Check order_date. Use dates like 2026-10-01.")

    for column in ["quantity", "unit_price"]:
        values = pd.to_numeric(df[column], errors="coerce")
        if values.isna().any() or (values < 0).any() or (values % 1 != 0).any():
            raise ValueError(f"Expected non-negative whole numbers in {column}.")
        df[column] = values.astype("int64")
    return df


def show_ranking(title, changes, currency=""):
    """Print one ranked list, using a plus or minus sign for each change."""
    print(f"\n{title}")
    if changes.empty:
        print("No products in this group.")
    for rank, (name, amount) in enumerate(changes.items(), start=1):
        sign = "+" if amount > 0 else "-"
        print(f"{rank}. {name}: {sign}{currency}{abs(amount):,}")


def investigate_product(orders, data, monthly_revenue, drops, total_drop):
    """Steps 61.29 to 61.35. Investigate the largest revenue decrease."""
    product = drops.idxmin()
    decline = abs(drops[product])
    share = decline / total_drop

    # Completed orders determine revenue. Include cities with zero recorded revenue.
    product_sales = data[data["product"] == product]
    cities = product_sales.groupby(
        ["city", "month"]
    )["revenue"].sum().unstack("month", fill_value=0)
    cities = cities.reindex(sorted(orders["city"].unique()), fill_value=0)
    cities["change"] = cities[CURRENT] - cities[PREVIOUS]
    cities = cities.sort_values("change", kind="stable")

    for month in [PREVIOUS, CURRENT]:
        if cities[month].sum() != monthly_revenue.loc[product, month]:
            raise ValueError(f"City revenue does not match {product} revenue in {month}.")

    print("\nFIRST PRODUCT TO INVESTIGATE")
    print(f"{product}: ₹{decline:,} decrease")
    print(f"Share of total decreases: {share:.2%}")
    print(f"\n{product} | Revenue by city (INR)")
    print(cities.to_string())
    print("City totals match:", cities["change"].sum() == drops[product])

    city = cities["change"].idxmin()
    city_drop = abs(cities.loc[city, "change"])
    print("\nPRIORITY CITY ANALYSIS")
    print("Product:", product)
    print("City:", city)
    print(f"Revenue decrease: ₹{city_drop:,}")
    print(f"Contribution to net product decline: {city_drop / decline:.2%}")

    # Check the original order records, including cancelled and refunded orders.
    print("\nROOT CAUSE INVESTIGATION")
    for month in [PREVIOUS, CURRENT]:
        city_orders = orders[(orders["city"] == city) & (orders["month"] == month)]
        matching = city_orders[city_orders["product"] == product]
        print(f"\n{month} | {city}")
        print("All orders:", len(city_orders))
        print(f"{product} orders:", len(matching))
        if matching.empty:
            print("No matching orders in the CSV.")
        else:
            print(matching["status"].value_counts().to_dict())

    # Count orders across all statuses. Multiple units can belong to one order.
    records = orders[orders["product"] == product]
    orders_by_city = pd.crosstab(records["city"], records["month"])
    comparison = orders_by_city.reindex(
        index=sorted(orders["city"].unique()),
        columns=[PREVIOUS, CURRENT],
        fill_value=0,
    )
    missing = comparison[(comparison[PREVIOUS] > 0) & (comparison[CURRENT] == 0)]
    declining = comparison[comparison[CURRENT] < comparison[PREVIOUS]]
    affected = len(declining)
    total = len(comparison)

    print("\nCROSS-CITY INVESTIGATION")
    print(comparison.to_string())
    print("Cities dropping to zero recorded orders:", missing.index.tolist())

    print("\nPROBLEM CLASSIFICATION")
    print("Total cities:", total)
    print("Affected cities:", affected)
    print("Cities dropping to zero:", len(missing))
    if affected == 0:
        print("No order decline detected. Check units per order and selling prices.")
    elif affected == 1:
        print("LOCAL ISSUE")
        print("Investigate the affected city:", declining.index[0])
    elif affected == total:
        print("WIDESPREAD ISSUE")
        print("Investigate export accuracy, product listings and inventory across cities.")
    else:
        print("MULTI-CITY ISSUE")
        print("Compare affected and unaffected cities.")
    print("Sales data alone cannot establish why the change occurred.")

    # Save once, after classification. The helper checks both monthly totals again.
    report = save_city_report(product, comparison, cities, monthly_revenue.loc[product])
    print("\nReport saved:", report)


def main(test_mismatch=False):
    df = read_orders(SOURCE)
    completed = df[df["status"] == "Completed"].copy()
    completed["revenue"] = completed["quantity"] * completed["unit_price"]
    print("Completed orders:", len(completed))
    print("Total units sold:", completed["quantity"].sum())

    # Method 1. Compare the two monthly totals directly.
    print(f"\nREVENUE CHECK | {PREVIOUS} to {CURRENT}")
    totals = completed.groupby("month")["revenue"].sum()
    for month in [PREVIOUS, CURRENT]:
        if month not in totals.index:
            raise ValueError(f"No completed orders for {month}. Check the date range.")
    actual_change = totals[CURRENT] - totals[PREVIOUS]

    # Method 2. Calculate each product's change, then add the changes.
    orders = df[df["month"].isin([PREVIOUS, CURRENT])]
    data = completed[completed["month"].isin([PREVIOUS, CURRENT])]
    grouped = data.groupby(["product", "month"])
    monthly_revenue = grouped["revenue"].sum().unstack("month")
    monthly_units = grouped["quantity"].sum().unstack("month")

    if monthly_revenue.isna().any().any():
        raise ValueError("Missing product or month. Check the data before assuming zero sales.")

    change = monthly_revenue[CURRENT] - monthly_revenue[PREVIOUS]
    drops = change[change < 0].sort_values(kind="stable")
    gains = change[change > 0].sort_values(ascending=False, kind="stable")
    total_drop = abs(drops.sum())
    total_gain = gains.sum()
    net_change = total_gain - total_drop

    if test_mismatch:
        print("TEST MODE: Simulating a ₹1 discrepancy. CSV unchanged.")
        net_change += 1

    print(f"Total decreases: ₹{total_drop:,}")
    print(f"Total increases: ₹{total_gain:,}")
    print(f"Product-based change: {net_change:,} INR")
    print(f"Monthly change: {actual_change:,} INR")
    print("Totals match:", net_change == actual_change)

    # Stop before printing any rankings, generating advice or writing a report.
    if net_change != actual_change:
        gap = abs(net_change - actual_change)
        raise ValueError(f"Revenue mismatch of ₹{gap:,}. Rankings, recommendations and report skipped.")

    print("\nRevenue check passed.")
    print("\nHEADPHONES PRICE HISTORY")

    headphones = completed[
        completed["product"] == "Headphones"
    ]

    history = (
        headphones.groupby(
            ["month", "unit_price"]
        )["quantity"]
        .sum()
        .reset_index(name="units")
    )

    print(history.to_string(index=False))

    if headphones["unit_price"].nunique() < 2:
        print(
            "Too few prices to estimate the effect of a discount."
        )


    # Step 61.36. Divide each month's completed revenue by its completed orders.
    counts = data.groupby("month")["order_id"].nunique()
    old_aov = totals[PREVIOUS] / counts[PREVIOUS]
    new_aov = totals[CURRENT] / counts[CURRENT]

    print("\nAVERAGE ORDER VALUE")
    print(f"Completed orders: {counts[PREVIOUS]} -> {counts[CURRENT]}")
    print(f"Average per order: ₹{old_aov:,.2f} -> ₹{new_aov:,.2f}")

    if old_aov > 0:
        print(f"AOV change: {new_aov / old_aov - 1:.2%}")

    if counts[CURRENT] > counts[PREVIOUS] and actual_change < 0:
        print("Orders rose while revenue fell. Compare the mix of products sold.")

    show_ranking("REVENUE DECREASES", drops, "₹")
    show_ranking("REVENUE INCREASES", gains, "₹")
    unit_change = monthly_units[CURRENT] - monthly_units[PREVIOUS]
    show_ranking("UNITS DECREASED", unit_change[unit_change < 0].sort_values())
    show_ranking("UNITS INCREASED", unit_change[unit_change > 0].sort_values(ascending=False))
    print("\nBUSINESS HEALTH ASSESSMENT")

    print("Total products:", len(change))
    print("Growing products:", len(gains))
    print("Declining products:", len(drops))

    if actual_change < 0:

        priority = drops.idxmin()

        other_change = actual_change - drops[priority]

        print("Priority product:", priority)
        print("Other products revenue change:", other_change)
        print("\nREVENUE RECOVERY PLAN")

        gap = abs(actual_change)

        units = monthly_units.loc[priority, CURRENT]

        revenue = monthly_revenue.loc[priority, CURRENT]

        if units > 0 and revenue > 0:

            average_price = revenue / units

            extra_units = math.ceil(gap / average_price)

            target_units = units + extra_units

            print("Priority product:", priority)
            print("Revenue gap:", gap)
            print("Average unit price:", average_price)
            print("Additional units required:", extra_units)
            print("Target units:", target_units)
            print("\nWHAT-IF SCENARIO ANALYSIS")

            scenarios = [30, 35, 40, 45, 50]

            other_revenue = totals[CURRENT] - revenue

            for scenario in scenarios:

                projected_revenue = (
                    other_revenue + scenario * average_price
                )

                difference = (
                    projected_revenue - totals[PREVIOUS]
                )

                print(f"\nTarget units: {scenario}")
                print(f"Projected revenue: ₹{projected_revenue:,.2f}")

                if difference >= 0:
                    print("Status: Target achieved")
                else:
                    print("Status: Target not achieved")
                    print("\nDISCOUNT IMPACT ANALYSIS")

            discounts = [0, 5, 10, 15, 20]
            variable_cost = 1500
            fixed_cost = 20000

            required_revenue = totals[PREVIOUS] - other_revenue

            strategies = []

            for discount in discounts:

                discounted_price = round(
                    average_price * (1 - discount / 100), 2
                )

                required_units = math.ceil(
                    required_revenue / discounted_price
                )

                contribution = round(
                    discounted_price - variable_cost, 2
                )

                profit = round(
                    contribution * required_units - fixed_cost, 2
                )

                strategies.append({
                    "discount": discount,
                    "price": discounted_price,
                    "units": required_units,
                    "profit": profit
                })

                print(f"\nDiscount: {discount}%")
                print(f"Selling price: ₹{discounted_price:,.2f}")
                print("Required units:", required_units)
                print(f"Contribution per unit: ₹{contribution:,.2f}")

                if contribution > 0:
                    break_even = math.ceil(
                        fixed_cost / contribution
                    )
                    print("Break-even units:", break_even)
                else:
                    print("Break-even is not achievable.")

                if profit > 0:
                    print(f"Estimated profit: ₹{profit:,.2f}")
                elif profit < 0:
                    print(f"Estimated loss: ₹{abs(profit):,.2f}")
                else:
                    print("Break-even achieved.")

            print("\nAUTOMATED STRATEGY RECOMMENDATION")
            print("Strategies compared:", len(strategies))

            best = max(
                strategies,
                key=lambda x: x["profit"]
            )

            if best["profit"] > 0:
                print("Recommended discount:", best["discount"], "%")
                print("Selling price:", best["price"])
                print("Target units:", best["units"])
                print("Estimated profit:", best["profit"])
            else:
                print("No profitable strategy identified.")
                print("Review pricing and operating costs.")
            print("\nDEMAND-BASED STRATEGY ANALYSIS")

            if priority == "Headphones":
                from train_demand import model

                plans = pd.DataFrame(strategies)

                inputs = pd.DataFrame({
                    "discount_pct": plans["discount"]
                })

                plans["forecast"] = model.predict(inputs)

                plans["revenue"] = (
                    plans["price"] * plans["forecast"]
                )

                plans["profit"] = (
                    (plans["price"] - variable_cost)
                    * plans["forecast"]
                    - fixed_cost
                )

                print("\nMODEL COMPARISON (INR)")

                cols = [
                    "discount",
                    "forecast",
                    "revenue",
                    "profit"
                ]

                print(
                    plans[cols].round(2).to_string(index=False)
                )

                best = plans.loc[plans["profit"].idxmax()]
                print(f"\nSALES RISK AT {best['discount']:.0f}% DISCOUNT")

                price = best["price"]

                margin = price - variable_cost

                start_units = round(best["forecast"])

                max_drop = 1

                for drop in range(max_drop + 1):

                    sold = start_units - drop

                    if sold < 0:
                        break

                    sales_value = round(
                        sold * price, 2
                    )

                    profit = round(
                        sold * margin - fixed_cost, 2
                    )

                    target = "Yes" if sales_value >= required_revenue else "No"

                    print(
                        f"{sold} units | Revenue {sales_value:,.2f} | "
                        f"Profit {profit:,.2f} | Target met: {target}"
                    )


                    print("\nAUTOMATED RISK CHECK")

                if best["profit"] <= 0:
                    print("No profitable scenario.")

                else:
                    low_units = max(
                        0, start_units - max_drop
                    )

                    low_profit = round(
                        low_units * margin - fixed_cost, 2
                    )

                    break_even = math.ceil(
                        fixed_cost / margin
                    )

                    target_units = int(best["units"])

                    print(
                        f"Best simulated discount: {best['discount']:.0f}%"
                    )

                    print(
                        f"Forecast profit: ₹{best['profit']:,.2f}"
                    )

                    print("Units to avoid a loss:", break_even)

                    print(
                        "Units to meet revenue target:",
                        target_units
                    )

                    if low_profit < 0:

                        print(
                            f"LOSS RISK: {low_units} units means "
                            f"a loss of ₹{abs(low_profit):,.2f}."
                        )

                        print(
                            "Check demand before offering the discount."
                        )

                    elif low_units < target_units:

                        print(
                            "TARGET RISK: Sales could fall short "
                            "without a loss."
                        )

                    else:
                        print(
                            "Both targets hold in all tested scenarios."
                        )
                print("\nDISCOUNT STRESS TEST (INR)")

                base_units = plans["forecast"].round().astype(int)

                for drop in range(max_drop + 1):

                    risk = plans[["discount", "price"]].copy()

                    risk["units"] = (
                        base_units - drop
                    ).clip(lower=0)

                    risk["revenue"] = (
                        risk["price"] * risk["units"]
                    ).round(2)

                    risk["profit"] = (
                        (risk["price"] - variable_cost)
                        * risk["units"] - fixed_cost
                    ).round(2)

                    risk["passes"] = (
                        (risk["profit"] > 0)
                        & (risk["revenue"] >= required_revenue)
                    )

                    eligible = risk[risk["passes"]]

                    if eligible.empty:

                        print(f"Drop {drop} | HOLD")

                    else:

                        winner = eligible.loc[
                            eligible["profit"].idxmax()
                        ]

                        print(
                            f"Drop {drop} | "
                            f"{winner['discount']:.0f}% discount | "
                            f"{winner['units']:.0f} units | "
                            f"Profit ₹{winner['profit']:,.2f}"
                        )

                print(
                    f"\nFull comparison for a drop of {max_drop} units"
                )

                print(risk.to_string(index=False))
                from train_demand import mae
                from decision_report import save_decision_report

                report = save_decision_report(
                    priority,
                    plans,
                    required_revenue,
                    variable_cost,
                    fixed_cost,
                    max_drop,
                    mae
                )

                print("Report saved at", report)
                webbrowser.open(report.resolve().as_uri())

                if eligible.empty:
                    row = plans["profit"].idxmax()
                else:
                    row = eligible["profit"].idxmax()

                choice = plans.loc[row]

                forecast = int(base_units.loc[row])

                margin_paise = round(
                    (choice["price"] - variable_cost) * 100
                )

                print("\nFINAL BUSINESS DECISION (SIMULATION)")

                print("Product:", priority)

                print(
                    f"Discount assessed: {choice['discount']:.0f}%"
                )

                print("Rounded forecast:", forecast, "units")

                print(f"Model MAE: {mae:.2f} units")

                if margin_paise > 0:

                    profit_min = (
                        round(fixed_cost * 100) // margin_paise
                    ) + 1

                    revenue_min = math.ceil(
                        required_revenue / choice["price"]
                    )

                    minimum = max(profit_min, revenue_min)

                    print("Minimum sales needed:", minimum, "units")

                    if forecast >= minimum:

                        print(
                            "Maximum tolerated drop (units):",
                            forecast - minimum
                        )

                    else:
                        print("The forecast already falls short.")
 
                print("Tested drop (units):", max_drop)

                if eligible.empty:

                    print("Decision: HOLD")

                    print(
                        "No offer passes both checks at this drop."
                    )

                    print(
                        "Validate demand before launching the discount."
                    )

                else:

                    print("Decision: REVIEW FOR PILOT")

                    print(
                        "This offer passes both checks at this drop."
                    )


            else:
                print("No demand estimates for", priority)

        else:
            print("Insufficient sales data to calculate target.")

            

        if other_change > 0:
            print("STATUS: Revenue decline concentrated in one product.")
            print("ACTION: Prioritise investigating", priority)

        elif other_change < 0:
            print("STATUS: Other products also declined overall.")
            print("ACTION: Investigate multiple products.")

        else:
            print("STATUS: Other products have no net revenue change.")

    elif actual_change > 0:
        print("STATUS: Overall revenue growth.")

    else:
        print("STATUS: Revenue remains unchanged.")
    if total_drop > 0:

        product = drops.idxmin()

        product_orders = data[
            data["product"] == product
        ]

        print("\nPRODUCT MIX ANALYSIS")
        print("Product:", product)

        for month in [PREVIOUS, CURRENT]:

            selected = product_orders[
                product_orders["month"] == month
            ]

            order_count = selected["order_id"].nunique()

            share = order_count / counts[month]

            print(f"{month}: {order_count} orders")
            print(f"Order share: {share:.2%}")
        other_orders = data[data["product"] != product]
        other_aov = other_orders.groupby(
            "month"
        )["revenue"].mean()

        print(f"\nAOV WITHOUT {product.upper()}")
        print(other_aov.round(2).to_string())
        summary = other_orders.groupby("month").agg(
            total_orders=("order_id", "nunique"),
            total_revenue=("revenue", "sum")
        )

        summary["average_order_value"] = (
            summary["total_revenue"]
            / summary["total_orders"]
        ).round(2)

        print("\nOTHER PRODUCTS ANALYSIS")
        print(summary.to_string())
        print("\nGROWTH RATE ANALYSIS")
        # Align both months and leave rates undefined for missing or zero baselines.
        monthly = summary.reindex([PREVIOUS, CURRENT])
        before = monthly.loc[PREVIOUS]
        after = monthly.loc[CURRENT]
        growth = (after - before) / before.where(before != 0)
        for metric, rate in growth.items():
            formatted = f"{rate:+.2%}" if pd.notna(rate) else "unavailable"
            print(f"{metric}: {formatted}")

        order_growth = growth["total_orders"]
        revenue_growth = growth["total_revenue"]

        print("\nBUSINESS INSIGHT")

        if pd.isna(order_growth) or pd.isna(revenue_growth):
            print("Insufficient data for a growth comparison.")

        elif order_growth > revenue_growth > 0:

            print("Orders increased faster than revenue.")
            print("Recommendation: Evaluate product bundling.")

        elif revenue_growth > order_growth > 0:

            print("Revenue increased faster than orders.")
            print("Recommendation: Analyse high-value purchases.")

        elif order_growth > 0 and revenue_growth < 0:

            print("Orders increased but revenue decreased.")
            print("Recommendation: Investigate product mix.")

        elif order_growth < 0 and revenue_growth > 0:

            print("Orders decreased but revenue increased.")
            print("Recommendation: Investigate order decline.")

        elif order_growth < 0 and revenue_growth < 0:

            print("Both orders and revenue decreased.")
            print("Recommendation: Investigate business decline.")

        elif order_growth == revenue_growth > 0:
            print("Orders and revenue increased at the same rate.")

        else:
            print("At least one growth metric was unchanged.")
        

    else:
        print("No product revenue decline.")
    
    # The sales CSV has no inventory or verification data. Both default to None.
    for product in change.sort_values(kind="stable").index:
        previous_sales = monthly_units.loc[product, PREVIOUS]
        current_sales = monthly_units.loc[product, CURRENT]
        print(f"\nPRODUCT: {product}")
        print(f"Units: {previous_sales} to {current_sales}")
        if previous_sales > 0:
            print(f"Unit change: {(current_sales - previous_sales) / previous_sales:.2%}")
        recommendations = generate_recommendations(previous_sales, current_sales)
        for number, item in enumerate(recommendations, start=1):
            print(f"{number}. {item}")


if __name__ == "__main__":
    parser = ArgumentParser(description="Compare sales and save a city investigation report.")
    parser.add_argument("--test-mismatch", action="store_true",
                        help="Simulate a ₹1 mismatch without changing the CSV.")
    args = parser.parse_args()
    try:
        main(args.test_mismatch)
    except (ValueError, OSError) as error:
        raise SystemExit(f"STOP: {error}") from None
