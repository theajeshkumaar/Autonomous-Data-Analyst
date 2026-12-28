"""Run the sales and pricing checks in a disposable directory. No live model needed.

Run from any folder with python check_portfolio.py. A nonzero exit code means
a check failed or the run was incomplete. The source inputs stay read-only.
"""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
SALES_TEST_MODULES = [
    "check_ask_sales",
    "check_sales_intent",
    "check_chat_clarification",
    "check_context_followups",
    "check_filter_switching",
    "check_filter_removal",
    "check_metric_switching",
    "check_metric_comparison",
    "check_sales_breakdown",
    "check_revenue_investigation",
    "check_recommendations",
]
# Each command must finish successfully AND report its expected check count.
SUITES = [
    ("Sales and conversation", 147, ["-m", "unittest", "-q", *SALES_TEST_MODULES], "Ran 147 tests"),
    ("Model guardrails", 12, ["check_guardrails.py"], "12/12 checks passed"),
    ("Decision paths", 13, ["check_agent_decisions.py"], "13/13 decision checks passed"),
    ("Discount backtest", 8, ["backtest_discount.py", "--check"], "8/8 checks passed"),
    ("Discount comparison", 12, ["compare_discounts.py", "--check"], "12/12 checks passed"),
    ("Loss policy", 12, ["discount_policy.py", "--check"], "12/12 checks passed"),
    ("Hold scenarios", 12, ["investigate_hold.py", "--check"], "12/12 checks passed"),
    ("SQL and reliability", 16, ["check_reliability.py"], "16/16 reliability checks passed"),
    ("Pricing agent", 17, ["agent_pricing.py", "--check"], "17/17 integration checks passed"),
    ("Dashboard calculations", 12, ["pages/Pricing_Review.py", "--check"], "12/12 dashboard checks passed"),
    ("Portfolio and export", 12, ["-m", "unittest", "-q", "test_portfolio"], "Ran 12 tests"),
]


def snapshot(paths):
    return {p: hashlib.sha256(p.read_bytes()).digest() for p in paths}


def verify(folder):
    work = folder / "Sales analyst"
    paths = [p for pat in ("*.py", "*.sql", "pages/*.py") for p in ROOT.glob(pat)]
    paths += [ROOT / f for f in ("data/sales.csv", "data/simulated_demand.csv", "demo/Pricing_Review.html")]
    before = snapshot(paths)
    for path in paths:
        dest = work / path.relative_to(ROOT)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
               HOME=str(folder), USERPROFILE=str(folder), MPLCONFIGDIR=str(folder / "mpl"),
               MPLBACKEND="Agg", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
    for key in ("PYTHONPATH", "PYTHONOPTIMIZE", "PYTHONSAFEPATH"):
        env.pop(key, None)
    passed = 0
    total = sum(n for _, n, _, _ in SUITES)
    print(f"Python {sys.version.split()[0]} | Practice data | Offline checks", flush=True)
    for title, count, args, required in SUITES:
        run = subprocess.run([sys.executable, "-B", *args], cwd=work, env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             encoding="utf-8", errors="replace", timeout=240)
        log = run.stdout
        suite_ok = args[0] != "-m" or "OK" in log.splitlines()
        if run.returncode or required not in log or not suite_ok:
            print(f"FAILED  {title}   (python {' '.join(args)})")
            print(log.rstrip())
            if "ModuleNotFoundError" in log:
                print("Install dependencies with python -m pip install -r requirements-core.txt")
            return 1
        passed += count
        print(f"PASS  {title:<28} {count:3}", flush=True)
    if snapshot(paths) != before:
        raise RuntimeError("The source files changed during verification. Run again on a stable copy.")
    for path, digest in before.items():
        if hashlib.sha256((work / path.relative_to(ROOT)).read_bytes()).digest() != digest:
            raise RuntimeError(f"A test changed its input: {path.name}")
    print(f"PASS  {passed}/{total} offline checks. Project inputs unchanged.")
    print("Live Streamlit and Ollama checks are separate. See docs/TESTING.md.")
    return 0


if __name__ == "__main__":
    if sys.version_info < (3, 10):
        raise SystemExit("Use Python 3.10 or newer. The project targets 3.10 to 3.12.")
    try:
        with tempfile.TemporaryDirectory(prefix="analyst-") as temp:
            raise SystemExit(verify(Path(temp)))
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        raise SystemExit(f"Verification incomplete. {error}") from None
