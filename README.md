# Autonomous Data Analyst

**Why did revenue fall 44.43% while the retailer completed 16 more orders?**

This local Python project traces a sales change to individual products, checks the arithmetic in SQLite and pandas, and compares five headphone prices against a loss limit. A manager can inspect the evidence for a pilot or see why every offer was put on hold.

**[Interactive pricing demo](demo/Pricing_Review.html)** · [Two-minute walkthrough](docs/Analyst_Demo_Guide.pdf) · [Architecture](docs/ARCHITECTURE.md) · [Tests](docs/TESTING.md)

Download the project, extract it and open `demo/Pricing_Review.html` in a browser. The saved demo works offline. Choose ₹300, ₹500 and ₹1,200 to see the decision change. On a code hosting site, download the HTML file first.

![Sales performance for October and November 2026. Headphones account for the largest decline.](docs/sales_overview.png)

## What happened in November?

The practice store completed **104 orders** in November 2026, up from **88** in October. The average order value fell from ₹1,752.58 to ₹824.06. Revenue dropped from ₹1,54,227 to ₹85,702.

Headphones explain most of the change. Sales fell from 38 to 3 pairs at an unchanged ₹2,199 per pair. The ₹76,965 decline in headphone revenue and the ₹8,440 gain across other products reconcile to a **₹68,525 net decline**. To investigate, check the order export and product codes, starting in Coimbatore. Inventory and listing records would help establish why purchases fell.

## Which offer deserves a pilot?

The model uses a separate simulated dataset. The table describes 30-day periods, assuming ₹1,500 per unit and ₹20,000 in fixed costs per period.

| Maximum allowed loss | Recommendation | Mean profit | Worst loss | Periods passing |
| ---: | --- | ---: | ---: | ---: |
| ₹300 | Hold all offers | — | — | — |
| ₹356.90 | Review 10% off | ₹1,080.40 | ₹356.90 | 3 of 4 |
| ₹500 | Review 10% off | ₹1,080.40 | ₹356.90 | 3 of 4 |
| ₹1,200 | Review 5% off | ₹1,794.85 | ₹1,150.40 | 3 of 4 |

Of the otherwise eligible offers, the 10% discount has the smallest worst loss at ₹356.90. At a ₹300 limit, the 10% offer misses by ₹56.90. At ₹1,200 both discounts qualify and 5% earns ₹714.45 more on average. Each offer uses four different simulated periods. A fresh controlled pilot would be needed to evaluate demand, costs and profit in practice.

## Run locally

Use Python 3.10 to 3.12. The offline tests in this release ran on Python 3.12. Open a terminal in the folder containing `dashboard.py`. Keep the sample files in `data/`.

**Windows PowerShell, fresh environment**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -X utf8 check_portfolio.py
.\.venv\Scripts\python.exe -m streamlit run dashboard.py --server.port 8505
```

These commands use the new environment directly. If your existing environment already runs the project, use `python` in place of `.\.venv\Scripts\python.exe` and skip setup.

**macOS or Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -X utf8 check_portfolio.py
python -m streamlit run dashboard.py --server.port 8505
```

Open [the local app](http://localhost:8505). Choose **dashboard** for trends, **Ask Sales** to ask “Why did revenue decrease in November?” and **Pricing Review** to compare the loss limits. Only the main dashboard uses temporary uploads. Ask Sales and Pricing Review read the packaged files independently of dashboard filters.

### Command-line demo

For just the CLI, checks and HTML export, install `requirements-core.txt` in place of `requirements.txt`. Use the Python executable from the environment you chose.

```bash
python agent_pricing.py --demo
python agent_pricing.py "Which headphone discount meets a loss limit of INR 300?"
python agent_pricing.py --demo --save
python pages/Pricing_Review.py --max-loss 356.90 --no-open
```

The last two commands save a single decision and a separate interactive snapshot under `outputs/agent/`. For a conversation, run `python agent_pricing.py`, ask the first question below, then enter each follow-up in order.

```text
Which headphone discount meets a loss limit of INR 500?
What if the limit is 300?
What about 356.90?
/exit
```

### Optional local AI

With Ollama running on this computer, check `ollama list`. If needed, use `ollama pull qwen2.5:1.5b` once. In Pricing Review choose **Ask Qwen about November**. Python checks the returned fact IDs before displaying their sales figures. **Ask AI** on the Ask Sales page can suggest a monthly report for the user to confirm. The basic dashboard, CLI demo and pricing policy run without a model or API key.

### Project boundaries

- The data contains 300 fictional orders and 100 simulated demand periods. Historical revenue comes from completed orders. Actual profit cannot be inferred from these sales records.
- Linear regression uses discount percentage as its sole feature. It estimates units and reports forecast error. Python selects offers using simulated outcomes and explicit business rules.
- The pricing workflow covers headphones across all cities for the October to November 2026 comparison. The agent recognises supported English question patterns. A recommendation requires human review. No prices are changed.
- The 273 checks cover the offline workflow. See the [verification guide](docs/TESTING.md) for the live dashboard and model checks.

[Data and policy definitions](docs/ARCHITECTURE.md) · [Demo and interview questions](docs/DEMO.md) · [Repository preparation](docs/GITHUB.md)
