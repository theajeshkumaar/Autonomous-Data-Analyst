# Verification guide

Start in the folder that contains `check_portfolio.py` and use an environment with the dependencies from the [setup guide](../README.md). The checks use the supplied practice files. A changed dataset can legitimately produce different results.

```powershell
python -X utf8 check_portfolio.py
```

The expected final result is `PASS  273/273 offline checks. Project inputs unchanged.`

The runner copies project code, SQL, the two CSVs and the bundled demo into a temporary folder. It redirects the user home for test processes and checks each process exit code and test count. It compares the original input files before and after the run, then discards the temporary folder. A failed suite stops the run and prints the command and log.

| Suite | Count | Example |
| --- | ---: | --- |
| Sales and conversation | 147 | Validate answers, scope and follow-ups across 11 test modules |
| Model guardrails | 12 | Reject incompatible evidence |
| Decision paths | 13 | Request clarification or stop on missing facts |
| Discount backtest | 8 | Reject zero profit |
| Discount comparison | 12 | Resolve ties and consider the 0% baseline |
| Loss policy | 12 | Allow equality and reject excess loss |
| Hold scenarios | 12 | Evaluate sales and cost changes separately |
| SQL and reliability | 16 | Check completed-order totals, product SQL and growth cases |
| Pricing agent | 17 | Stop unsupported requests and prevent stale reports |
| Dashboard calculations | 12 | Reconcile five offers and 20 periods |
| Portfolio and export | 12 | Compare the saved report with current calculations and reject duplicate periods |
| **Total** | **273** | **261 existing checks plus 12 packaging and integration checks** |

## What the release tests cover

The reference run used Python 3.12.16, pandas 2.2.3, NumPy 2.3.5 and scikit-learn 1.8.0. The two practice inputs matched the supplied CSVs byte for byte. Offline AI tests use simulated responses. The full Windows install, live model and browser interactions are separate checks. The GitHub workflow is configured for Windows with Python 3.10 and Linux with 3.12. Its hosted jobs have not been run as part of this local release.

Extra local runs exercised six chart exports, a forced ₹1 revenue discrepancy, saving two independent agent reviews and rebuilding the interactive HTML. JavaScript tests used a simulated document to switch all four loss limits, inspect each discount, navigate the tabs and compare each report download with its underlying scenario. These runs are outside the 273 count.

## Live walkthrough

1. Run `python -m streamlit run dashboard.py --server.port 8505`. Leave this terminal running.
2. Select **Practice sales**, all cities, all categories and October to November. Expect ₹85,702 in November revenue and 104 completed orders. Select **Test with errors** to see five rows flagged. Return to **Practice sales**.
3. In **Ask Sales**, type “Why did revenue decrease in November?” and press **Ask**. Check the product, category and SQL tabs. The decline is ₹68,525 and the largest contribution is Headphones.
4. In **Pricing Review**, open the sidebar. Enter `356.90` in **Extra loss limit in INR** and click **Apply limit**. Confirm a 10% pilot review. Enter `356.89` to see HOLD. Apply `356.90` again.
5. Click **Download interactive review** in the sidebar. Open the newest HTML from Downloads. The custom limit should appear alongside ₹300, ₹500 and ₹1,200. Select any cap and press **Export report** inside the HTML to download that individual decision.
6. For an optional live model check, start Ollama. Under **Local AI check**, click **Ask Qwen about November**. Check the selected facts against the sales data. A valid selection leaves eligibility unchanged. To test report classification separately, run `python check_sales_intent.py --live` in another terminal with the same environment.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Missing package | Use the same Python executable for pip, the checks and the app. Install the full requirements for the dashboard. |
| The sidebar is missing | Expand it at the upper left and confirm the app is running from this copy. |
| Only dashboard and Ask Sales appear | Check for `pages/Pricing_Review.py` directly beside `pages/Ask_Sales.py`. |
| Only three limits appear in the saved report | Apply the custom amount in the Streamlit sidebar first, download again and open the newest file. The demo already includes ₹356.90. |
| Offline snapshot differs from the input files | Keep experiments in another folder. Compare the packaged demo with a freshly generated copy using `python pages/Pricing_Review.py --max-loss 356.90 --no-open`. |
| Port already occupied | Use `--server.port 8506` and open the new local address. |
| Model unavailable | Check `ollama list` and whether the service is running. Use **Ask** for supported questions or use the offline pricing workflow. |
