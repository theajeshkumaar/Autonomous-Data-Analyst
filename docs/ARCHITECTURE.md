# From sales records to a pricing decision

The project keeps a retailer’s observed order history and a separate simulation on different paths. In the practice example both inputs are fictional. A shared revenue target connects them.

```mermaid
flowchart TD
    A["300 practice orders"] --> B["Check fields, IDs and dates"]
    B -->|Invalid| C["Stop and identify rows"]
    B -->|Valid| D["Reconcile SQLite and pandas totals"]
    D -->|Disagreement| E["Pause the review"]
    D -->|Agreement| F["Explain the revenue change"]
    F --> G["Compute the headphone revenue target"]
    F --> Q["Optional local Qwen selects evidence"]
    Q --> R["Validate IDs against known facts"]
    S["100 simulated periods"] --> T["Fit regression on 1 to 80"]
    S --> V["Evaluate five offers on 81 to 100"]
    G --> V
    V --> W["Apply loss limit and rank eligible offers"]
    W -->|None qualify| X["Hold and inspect recovery scenarios"]
    W -->|Offer qualifies| Y["Keep list price or review a pilot"]
    T --> Z["Display forecast and error"]
    X --> H["Review in the dashboard or HTML"]
    Y --> H
    Z --> H
    R --> I["Show supporting facts in the sidebar"]
```

## Follow a request through the code

| Task | Key files | What to inspect |
| --- | --- | --- |
| Explore a CSV | [dashboard.py](../dashboard.py), [main.py](../main.py) | Filters, period comparison, tables and plots. Uploaded rows stay on this page. |
| Check rows | [data_cleaner.py](../data_cleaner.py), [agent_tools.py](../agent_tools.py) | Missing values, duplicate IDs, malformed dates, invalid quantities, prices and status labels. |
| Answer a supported question | [Ask_Sales.py](../pages/Ask_Sales.py), [sales_intent.py](../sales_intent.py) | Direct parsing or optional model classification followed by user review. |
| Reconcile a change | [revenue_diagnostics.py](../revenue_diagnostics.py), [agent_recommend.py](../agent_recommend.py) | Compare SQL aggregates with pandas and explain product movement. |
| Estimate demand | [train_demand.py](../train_demand.py), [agent_pricing.py](../agent_pricing.py) | Fit a straight line and calculate mean absolute error on later periods. |
| Test and rank offers | [backtest_discount.py](../backtest_discount.py), [compare_discounts.py](../compare_discounts.py), [discount_policy.py](../discount_policy.py) | Compute profit in paise, reject excessive losses and rank surviving offers. |
| Explain a hold | [investigate_hold.py](../investigate_hold.py) | Change one assumption at a time. Keep the original decision visible. |
| Save a decision | [agent_pricing.py](../agent_pricing.py), [recommendation_report.py](../recommendation_report.py) | Compare input bytes before saving. Recalculate if the data has changed. |
| Export a review | [Pricing_Review.py](../pages/Pricing_Review.py) | Compute scenarios in Python. Embed the results in HTML. The browser switches between supplied scenarios. |

The CLI and Streamlit pages provide separate entry points. The dashboard presents the main sales workflow. The pricing page checks its decisions against the integrated agent. The optional local model can classify a request or select existing evidence. Its output cannot override the pricing rules.

## Inputs and units

| File | Granularity | Fields |
| --- | --- | --- |
| [sales.csv](../data/sales.csv) | One order for one product, September through November 2026 | `order_id` is unique. `order_date` uses YYYY-MM-DD. `city`, `category`, `product` define scope. `quantity` counts whole units. `unit_price` is in whole rupees. `status` is Completed, Cancelled or Refunded. |
| [simulated_demand.csv](../data/simulated_demand.csv) | One simulated 30-day period per row | `period` runs from 1 to 100. `product` is Headphones. `discount_pct` is 0, 5, 10, 15 or 20. `selling_price` is in rupees. `units_sold` is a count. `source` is simulated. |

The order file contains 262 completed, 23 cancelled and 15 refunded orders. Only completed orders contribute revenue. Across the three months that totals ₹3,33,426. The simulated dataset is already included. Running `create_demand_data.py` regenerates that file, so use a disposable copy for experiments.

## How the numbers reconcile

1. November revenue from products other than headphones is ₹85,702 minus ₹6,597, or ₹79,105.
2. To restore October's total if other products stay flat, the headphone target is ₹1,54,227 minus ₹79,105, or **₹75,122**.
3. A period passes if revenue reaches ₹75,122 and profit is strictly positive. Profit equals (selling price minus unit cost) times units sold, minus ₹20,000 in fixed costs. The assumed unit cost is ₹1,500.
4. To qualify, an offer needs one or more passes, positive mean profit and a worst loss within the chosen limit. An exact match is allowed. Period amounts and limits use integer paise. Mean profit retains fractional paise for ranking.
5. Rank by more passes, higher mean profit, higher minimum profit and then smaller discount. A qualifying 0% choice keeps the list price. If no offer qualifies, the decision is HOLD.

**Period 88 at 10% off.** A pair sells for ₹1,979.10. The contribution per sale is ₹479.10. Selling 41 pairs earns ₹81,143.10 in revenue and loses ₹356.90 after costs. At 42 pairs the profit becomes ₹122.20. Reducing fixed costs by ₹56.90 instead would leave a ₹300 loss. That is within a ₹300 cap but the period would still miss the positive-profit requirement.

## Model and evidence limits

Training uses periods 1 to 80. Periods 81 to 100 give an average absolute error of **3.08 units** for the regression, compared with **8.55** for predicting the training mean. These 20 periods also supply offer comparisons. Each price appears in four different periods. The selected offer therefore needs a fresh evaluation. Three passes out of four do not estimate a reliable real-world success probability.

For a pilot, confirm unit and fixed costs, verify that items were available, and assign comparable locations or customers to list-price and discount groups. Define profit, revenue and loss limits before collecting new observations. Track returns and stock availability. A human decides whether to proceed.

## Optional extensions

The earlier exercises remain available. `step1_totals.sql` verifies all completed orders and `analysis.sql` compares Electronics products. The earlier fixed-offer workflow in `recommendation_checked.py` and `ask_decision.py` uses its own reports. Use `agent_pricing.py` for the loss policy.

The experimental memory path uses `persistent_memory.py`, `semantic_memory.py` and `sales_rag.py`. It stores history under the current user’s home directory in `.autonomous_data_analyst/sales_memory.sqlite3` and uses the optional `all-minilm:22m` embedding model. This history can be shared by different copies running under the same user. The offline runner isolates its working folder and user home. The standard demo does not require the memory path.
