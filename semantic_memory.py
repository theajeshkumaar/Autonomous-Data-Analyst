"""Step 42. Search the questions saved by persistent_memory.py.

Save beside sales_embeddings.py and persistent_memory.py. Keep Ollama open.
    python semantic_memory.py
    python semantic_memory.py "How was business in November?"

The search reads SQLite in read-only mode. It embeds questions locally each run.
It never saves the search, changes the sales data or runs a sales report.
"""
import argparse
import sqlite3
from contextlib import closing
from datetime import datetime

from agent_memory import EXAMPLES, FOLLOW_UP, describe
from persistent_memory import DATABASE, unpack
from sales_embeddings import MODEL, cosine_similarity, get_embeddings
from sales_intent import REPORTS


def read_history():
    """Read all successful questions, starting with the newest."""
    if not DATABASE.is_file():
        return []
    with closing(sqlite3.connect(DATABASE.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("""
            SELECT id, question, intent, earlier, later, city, category, product
            FROM analyses ORDER BY id DESC
        """)
        return [(row["id"], unpack(row)) for row in rows]


def search_text(turn):
    """Give a short follow-up like 'What about October?' its saved context."""
    question = turn["question"]
    if not FOLLOW_UP.fullmatch(question):
        return question
    report = REPORTS.get(turn["intent"], turn["intent"])
    month = datetime.strptime(turn["months"][1], "%Y-%m").strftime("%B %Y")
    scope = ", ".join(turn["filters"].values()) or "all sales"
    return f"{question} {report} in {month} for {scope}."


def rank_history(question, history):
    # 1. Embed the search question once. This comparison should show 1.0000.
    query = get_embeddings([question])[0]
    print(f"Model: {MODEL} | Dimensions: {len(query)}")
    print(f"Self-check (query vs itself): {cosine_similarity(query, query):.4f}")

    # 2. Compare with each saved question in small batches for a laptop.
    results = []
    for start in range(0, len(history), 16):
        batch = history[start:start + 16]
        texts = [search_text(turn) for _, turn in batch]
        vectors = get_embeddings(texts)
        for (row_id, turn), vector in zip(batch, vectors):
            score = cosine_similarity(query, vector)
            results.append((score, row_id, turn))

    # 3. Rank by the actual score. If tied, keep the newer question first.
    results.sort(key=lambda item: item[0], reverse=True)
    return results


def main():
    parser = argparse.ArgumentParser(description="Search saved questions by meaning.")
    parser.add_argument("question", nargs="?", default=EXAMPLES[0],
                        help="A question in double quotes. Default is the Step 35 example.")
    question = " ".join(parser.parse_args().question.split())
    if not question:
        parser.error("Please enter a question.")

    history = read_history()
    if not history:
        print("No saved questions yet. Run python persistent_memory.py first.")
        print("Enter /example, then /exit. Now run this search again.")
        return

    newest_id, newest = history[0]
    print(f"Searching {len(history)} saved questions for: {question}")
    print(f"Newest entry: #{newest_id}  {newest['question']}")
    results = rank_history(question, history)

    print("\nClosest saved questions by cosine similarity")
    for rank, (score, row_id, turn) in enumerate(results[:3], start=1):
        print(f"{rank}. Score {score:.4f} | #{row_id}  {turn['question']}")
        print("   " + describe(turn))
    print("\nCheck the month and filters before using a match.")
    print("Search only. No sales report was run or saved.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, sqlite3.Error, ValueError, KeyError) as error:
        raise SystemExit(f"Search stopped. {error}") from None
