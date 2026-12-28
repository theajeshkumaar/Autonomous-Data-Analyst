# Preparing a GitHub repository

Suggested repository name: `autonomous-data-analyst`

Suggested description: Python sales analysis with SQLite reconciliation, simulated discount testing, an optional local AI model and an interactive Streamlit dashboard.

## Review the files locally

Work inside the extracted portfolio folder. Keep the earlier project folders and saved reports separate. If Git is installed, these commands initialise a local repository and show the files Git would add.

```powershell
git init -b main
git add --dry-run .
```

Confirm that both practice CSVs, the HTML demo, the workflow and the documentation appear. The supplied ignore rules exclude outputs, common virtual environments, local settings, private database files and additional CSVs. Check for unexpected files and names manually, especially if you added anything after extracting the project.

## Prepare a local commit

When the list looks right, stage and review the changes.

```powershell
git add .
git status --short
git diff --cached --stat
git commit -m "Add sales diagnostics, pricing simulation and offline verification"
```

These commands create a local commit. Publishing is a separate decision. If you later create a repository, choose the visibility you intend and review permissions before pushing. This package includes no remote address or credentials. It does not assign a licence.

## What to show a reviewer

- Lead with the revenue question and chart in the [README](../README.md).
- Share the [demo guide](Analyst_Demo_Guide.pdf) and the [interactive file](../demo/Pricing_Review.html). Download the HTML and open it in a browser to use its controls.
- Explain how the loss limit changes the choice and why a simulation needs fresh validation.
- The included workflow runs offline checks after dependency installation when triggered on GitHub. Look for actual CI results before reporting a hosted pass.
