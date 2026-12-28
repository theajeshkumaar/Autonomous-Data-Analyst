"""Step 44. Add a minimum similarity score to Step 42.

Save beside semantic_memory.py and run with Ollama open.
    python memory_filter.py
    python memory_filter.py "How was business in November?" --threshold 0.95

The default run searches both example questions against your own SQLite history.
Nothing is written, and no saved analysis is executed.
"""
import argparse
import sqlite3

from agent_memory import describe
from semantic_memory import read_history, rank_history

# A starting point for this exercise. Tune with examples of good and bad matches.
DEFAULT_THRESHOLD = 0.70
QUESTIONS = ("How was business in November?", "How to prepare a cup of coffee?")


def filter_matches(results, threshold):
    """Each Step 42 result contains (score, saved row ID, analysis details)."""
    matches = []
    for score, row_id, turn in results:
        if score >= threshold:
            matches.append((score, row_id, turn))
    return matches


def search(question, history, threshold):
    print(f"\nQuestion: {question}")
    # Step 42 prints a self-check. Only comparisons with saved rows enter results.
    results = rank_history(question, history)
    if not results:
        print("No saved questions to compare.")
        return

    # Step 42 already sorted results from highest to lowest.
    best_score = results[0][0]
    matches = filter_matches(results, threshold)
    print(f"Best saved score: {best_score:.4f} | Minimum score: {threshold:g}")
    if not matches:
        print("No saved question met the minimum score.")
        return

    print(f"Saved questions meeting the minimum: {len(matches)} of {len(results)}")
    for score, row_id, turn in matches[:3]:
        print(f"  #{row_id}  {score:.4f}  {turn['question']}")
        print("      " + describe(turn))


def main():
    parser = argparse.ArgumentParser(description="Filter similar questions in your saved sales history.")
    parser.add_argument("question", nargs="?", help="One question in double quotes, or omit to run both examples.")
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD, help="Minimum cosine score, default 0.70.")
    args = parser.parse_args()
    if not -1 <= args.threshold <= 1:
        parser.error("Use a minimum score between -1 and 1.")
    if args.question is not None and not args.question.strip():
        parser.error("Enter a question or omit it to run both examples.")

    history = read_history()
    if not history:
        print("History is empty. Run python persistent_memory.py and enter /example, then /exit.")
        return
    print(f"Searching {len(history)} saved questions. The self-check is excluded.")
    questions = QUESTIONS if args.question is None else [args.question.strip()]
    for question in questions:
        search(question, history, args.threshold)
    print("\nSearch only. Check the month and filters before reusing any match.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, sqlite3.Error, ValueError, KeyError) as error:
        raise SystemExit(f"Search stopped. {error}") from None
