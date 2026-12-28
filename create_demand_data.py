from pathlib import Path
import random
import pandas as pd

# One row represents 30 simulated days of headphone sales.
rng = random.Random(42)
base_units = {0: 30, 5: 36, 10: 42, 15: 48, 20: 55}
rows = []

for block in range(20):
    discounts = list(base_units)
    rng.shuffle(discounts)

    for discount in discounts:
        price = round(2199 * (1 - discount / 100), 2)
        units = base_units[discount] + rng.randint(-6, 6)

        rows.append({
            "period": len(rows) + 1,
            "product": "Headphones",
            "discount_pct": discount,
            "selling_price": price,
            "units_sold": units,
            "source": "simulated"
        })

df = pd.DataFrame(rows)
folder = Path(__file__).resolve().parent / "data"
folder.mkdir(exist_ok=True)
df.to_csv(folder / "simulated_demand.csv", index=False, float_format="%.2f")

print("Simulated periods:", len(df))
print(df.groupby("discount_pct")["units_sold"].agg(["count", "mean"]))
