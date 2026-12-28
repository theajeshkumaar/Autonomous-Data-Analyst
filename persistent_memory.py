"""Step 35. Keep a sales conversation across Python restarts.

Save beside agent_memory.py. Run python persistent_memory.py.
Try /example, then /exit. Run again and ask "What about October?"
Start reading at ask(), then see save_turn() and last_turn().
"""
import sqlite3
from contextlib import closing
from pathlib import Path

from agent_memory import EXAMPLES, FOLLOW_UP, answer, describe
from agent_tools import check_data_quality
from sales_intent import REPORTS, ModelError

# Local history for this computer user, outside the project and its Git folder.
DATABASE = Path.home() / ".autonomous_data_analyst" / "sales_memory.sqlite3"
FILTERS = ("city", "category", "product")
COMMANDS = "/example   /last   /history   /clear   /exit"
RECALL = ("what was the last analysis i performed", "what was my last analysis",
          "what did i analyze last", "what did i analyse last")


def create_table(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS analyses (
            id INTEGER PRIMARY KEY,
            saved_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            question TEXT NOT NULL,
            intent TEXT NOT NULL,
            earlier TEXT NOT NULL,
            later TEXT NOT NULL,
            city TEXT, category TEXT, product TEXT
        )
    """)


def save_turn(db, turn):
    """Store the request and its meaning. Recalculate sales for future questions."""
    filters = turn["filters"]
    earlier, later = turn["months"]
    with db:  # Commit on success. Roll back if the insert fails.
        db.execute("""
            INSERT INTO analyses (question, intent, earlier, later, city, category, product)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (turn["question"], turn["intent"], earlier, later,
              filters.get("city"), filters.get("category"), filters.get("product")))


def unpack(row):
    """Restore the same dictionary that Step 34 adds to its history list."""
    return {
        "question": row["question"],
        "intent": row["intent"],
        "months": (row["earlier"], row["later"]),
        "filters": {key: row[key] for key in FILTERS if row[key] is not None},
    }


def last_turn(db):
    # The newest successful analysis has the highest id.
    row = db.execute("SELECT * FROM analyses ORDER BY id DESC LIMIT 1").fetchone()
    return unpack(row) if row else None


def ask(db, question, *, example=False):
    """Restore context, run the existing sales tools, then remember a success."""
    clean = check_data_quality()
    history = []
    if example:
        question = EXAMPLES[0]  # Known performance question for a run without Ollama.
        print("Example question:", question)

    question = " ".join(question.split())
    if FOLLOW_UP.fullmatch(question):
        previous = last_turn(db)
        if previous:
            for field, value in previous["filters"].items():
                if value not in clean[field].values:
                    raise ValueError("A saved filter is missing from the data. Ask a full question.")
            history.append(previous)

    # Step 34 appends a new turn only after the calculations succeed.
    answer(question, clean, history, demo=example)
    try:
        save_turn(db, history[-1])
    except sqlite3.Error as error:
        print(f"Analysis completed but could not be saved. {error}")
    else:
        print("Saved to SQLite.")


def show_last(db):
    turn = last_turn(db)
    if turn is None:
        print("No saved analysis yet. Type /example or ask a full question.")
        return
    print("Last analysis:", REPORTS.get(turn["intent"], turn["intent"]))
    print("Question:", turn["question"])
    print(describe(turn))


def show_history(db):
    rows = db.execute("SELECT * FROM analyses ORDER BY id DESC")
    found = False
    for row in rows:
        found = True
        print(f"#{row['id']}  {row['saved_utc']} UTC  {row['question']}")
        print("   " + describe(unpack(row)))
    if not found:
        print("History is empty.")


def main():
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DATABASE)) as db:
        db.row_factory = sqlite3.Row
        create_table(db)
        print("Sales memory |", DATABASE)
        print("Successful questions, report types, months and filters are saved locally.")
        print(COMMANDS)
        while True:
            question = input("\nYou> ").strip()
            command = " ".join(question.casefold().split())
            if not command:
                continue
            if command in ("/exit", "/quit", "exit"):
                break
            try:
                if command == "/last" or command.rstrip("?.!") in RECALL:
                    show_last(db)
                elif command == "/history":
                    show_history(db)
                elif command == "/clear":
                    if input("Delete all saved analyses? Type DELETE to confirm: ").strip() == "DELETE":
                        with db:
                            db.execute("DELETE FROM analyses")
                        print("Saved history cleared.")
                    else:
                        print("History kept.")
                elif command == "/example":
                    ask(db, question, example=True)
                elif command.startswith("/"):
                    print(COMMANDS)
                else:
                    ask(db, question)
            except (ValueError, ModelError, KeyError, OSError, OverflowError, sqlite3.Error) as error:
                print(str(error).replace("click Ask AI again", "ask again here"))


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("\nSession ended.")
    except (OSError, sqlite3.Error) as error:
        raise SystemExit(f"Cannot open sales memory. {error}") from None
