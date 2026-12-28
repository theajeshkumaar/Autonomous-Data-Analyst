from pathlib import Path
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error

path = Path(__file__).parent / "data" / "simulated_demand.csv"
df = pd.read_csv(path).sort_values("period")

train = df.iloc[:80]
test = df.iloc[80:]

model = LinearRegression()
model.fit(train[["discount_pct"]], train["units_sold"])

predictions = model.predict(test[["discount_pct"]])
mae = mean_absolute_error(test["units_sold"], predictions)

average = train["units_sold"].mean()
baseline_mae = (test["units_sold"] - average).abs().mean()

print("Training periods:", len(train))
print("Test periods:", len(test))
print(f"Average-only MAE: {baseline_mae:.2f} units")
print(f"Model MAE: {mae:.2f} units")

offers = pd.DataFrame({"discount_pct": [0, 5, 10, 15, 20]})
offers["predicted_units"] = model.predict(offers).round(2)
print("\nSIMULATED 30-DAY DEMAND")
print(offers.to_string(index=False))
