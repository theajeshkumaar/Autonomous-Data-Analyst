# Two-minute interview demo

Open [the practice report](../demo/Pricing_Review.html) in a browser. You can give the whole demonstration from that file. If the dashboard is already running, use it for the opening question and the optional local AI check.

| Time | Action | What to say |
| --- | --- | --- |
| 0:00–0:25 | Select **Revenue drivers** | “The shop completed 16 more orders, yet revenue fell by ₹68,525. The average order dropped from ₹1,752.58 to ₹824.06.” |
| 0:25–0:50 | Find Headphones in the product table | “Headphone volume fell from 38 pairs to three. A fixed price of ₹2,199 explains the ₹76,965 decrease. Other products gained ₹8,440, so the figures reconcile.” |
| 0:50–1:10 | Open **Pricing review** and select ₹1,200, then ₹500 | “Five percent off earns the highest average simulated profit. Its worst loss exceeds ₹500, so the tighter rule selects 10% for pilot review.” |
| 1:10–1:35 | Select ₹300 and open the 10% row | “No offer qualifies here. Period 88 sold 41 pairs. Revenue passed, but the ₹356.90 loss missed the limit by ₹56.90.” |
| 1:35–2:00 | Return to **Pricing review** and choose ₹356.90 | “At the exact boundary, the offer qualifies across the four periods. The loss-making period still fails the profit test. I would check availability and real costs before proposing a controlled pilot.” |

## Questions to practise

**What part is autonomous?** The agent checks a supported request, compares data, identifies the largest product movement, evaluates prices and can abstain. A human approves any pilot. It has no connection to a live shop’s pricing controls.

**What does the language model do?** The local model can suggest a supported report or select identifiers from a verified fact list. Python validates selections, calculates figures and enforces the loss policy. The pricing page works when the model is offline.

**Why use both SQLite and pandas?** They compute the same grouped values through separate paths. If the results disagree, the analysis pauses. Agreement alone cannot reveal an error already present in both copies of the same source data.

**How did you evaluate demand?** I used the first 80 simulated periods for a linear regression with discount as the feature. On the next 20 periods, the mean absolute error was 3.08 units versus 8.55 for a training-mean baseline. The simulation encodes a relationship between discounts and volume. A real shop may behave differently.

**Why does one more sale matter?** At 10% off, contribution is ₹1,979.10 less ₹1,500, or ₹479.10. One more sale moves the simulated result from a ₹356.90 loss to a ₹122.20 profit.

**How would you check the apparent decline?** Start with Coimbatore, where headphone volume fell from 16 to zero. Verify order exports, product codes, listings and stock movement. Zero recorded sales alone cannot establish a stockout.

**What would you improve first?** Collect genuine cost and availability data, then evaluate a preselected policy on fresh periods or in a controlled pilot against the list price. The existing simulation uses only four periods per offer.

## Portfolio summary

Built a Python sales analyst that reconciles SQLite and pandas results across 300 practice orders, identifies the products behind revenue changes and compares five simulated headphone offers under a configurable loss limit. Added a Streamlit dashboard, offline HTML reports and a 273-check verification command.
