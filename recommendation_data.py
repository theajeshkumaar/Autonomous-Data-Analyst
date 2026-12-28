import pandas as pd
from recommendation_engine import generate_recommendations

df = pd.read_csv("data/sales.csv")

print("FIRST 5 RECORDS")
print(df.head())

print("\nAVAILABLE COLUMNS")
print(df.columns.tolist())

print("\nTOTAL RECORDS")
print(len(df))
print("\nORDER STATUS SUMMARY")
print(df["status"].value_counts())

completed = df[df["status"] == "Completed"].copy()

print("\nCOMPLETED ORDERS")
print(len(completed))

print("\nTOTAL UNITS SOLD")
print(completed["quantity"].sum())
completed["order_date"] = pd.to_datetime(
    completed["order_date"]
)

completed["month"] = completed["order_date"].dt.strftime("%Y-%m")

monthly_units = completed.groupby(
    ["product", "month"]
)["quantity"].sum()

products = completed["product"].unique()

for product in products:

    previous_sales = monthly_units.get(
        (product, "2026-10")
    )

    current_sales = monthly_units.get(
        (product, "2026-11")
    )

    if previous_sales is None or current_sales is None:
        print(f"\n{product} | Check missing sales data")
        continue

    change = current_sales - previous_sales

    recommendations = generate_recommendations(
        previous_sales,
        current_sales
    )

    print(f"\nPRODUCT: {product}")
    print("October:", previous_sales)
    print("November:", current_sales)

    if previous_sales > 0:
        print(f"Change: {change / previous_sales:.2%}")

    for number, item in enumerate(recommendations, start=1):
        print(f"{number}. {item}")
monthly = monthly_units.unstack("month")

change_units = monthly["2026-11"] - monthly["2026-10"]

declines = change_units[change_units < 0].sort_values()

growth = change_units[change_units > 0].sort_values(
    ascending=False
)

print("\nPRODUCTS REQUIRING ATTENTION")

for rank, (name, change) in enumerate(declines.items(), start=1):
    print(f"{rank}. {name}: {change}")

print("\nTOP GROWING PRODUCTS")

for rank, (name, change) in enumerate(growth.items(), start=1):
    print(f"{rank}. {name}: +{change}")
completed["revenue"] = (
    completed["quantity"] * completed["unit_price"]
)

monthly_revenue = completed.groupby(
    ["product", "month"]
)["revenue"].sum().unstack("month")

change = (
    monthly_revenue["2026-11"]
    - monthly_revenue["2026-10"]
)

drops = change[change < 0].sort_values()

gains = change[change > 0].sort_values(
    ascending=False
)

print("\nREVENUE DECREASES")

for rank, (name, amount) in enumerate(drops.items(), start=1):
    print(f"{rank}. {name}: -₹{abs(amount):,}")

print("\nREVENUE INCREASES")

for rank, (name, amount) in enumerate(gains.items(), start=1):
    print(f"{rank}. {name}: +₹{amount:,}")
total_drop = abs(drops.sum())
total_gain = gains.sum()

net_change = total_gain - total_drop

totals = completed.groupby("month")["revenue"].sum()

actual_change = totals["2026-11"] - totals["2026-10"]

print("\nREVENUE CHECK")
print(f"Total decreases: ₹{total_drop:,}")
print(f"Total increases: ₹{total_gain:,}")
print(f"Net change: {net_change:,} INR")

print("Totals match:", net_change == actual_change)