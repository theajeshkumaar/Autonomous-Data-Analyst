"""Step 41. Turn sales questions into vectors with Ollama and compare them.

One-time setup in PowerShell: ollama pull all-minilm:22m
Run: python sales_embeddings.py
Try: python sales_embeddings.py "Which city performed best?"

Start with main(). This exercise uses four sample questions.
It does not open your CSV, read SQLite, or change any project files.
"""
import argparse
import http.client
import json

import numpy as np

MODEL = "all-minilm:22m"
EXAMPLES = [
    "Why did revenue decrease in November?",
    "Which product generated the highest revenue?",
    "How many orders were completed?",
    "Which city performed best?",
]


def get_embeddings(texts):
    """Send a list of sentences to the local Ollama service in one request."""
    payload = {"model": MODEL, "input": texts, "truncate": False, "keep_alive": "1m"}
    client = http.client.HTTPConnection("127.0.0.1", 11434, timeout=90)
    try:
        client.request("POST", "/api/embed", body=json.dumps(payload).encode("utf-8"),
                       headers={"Content-Type": "application/json"})
        response = client.getresponse()
        if response.status == 404:
            raise ValueError(f"Check the model in PowerShell with: ollama pull {MODEL}")
        if response.status != 200:
            raise ValueError(f"Ollama returned HTTP {response.status}. Check the model and try a short question.")
        data = json.loads(response.read())
    except TimeoutError:
        raise ValueError("Ollama timed out. Close unused apps and try again.") from None
    except (OSError, http.client.HTTPException):
        raise ValueError("Open Ollama from the Windows Start menu, then run this script again.") from None
    except json.JSONDecodeError:
        raise ValueError("Ollama sent an unreadable response. Try again.") from None
    finally:
        client.close()

    # Each row must be one nonzero vector with the same number of coordinates.
    try:
        vectors = np.asarray(data["embeddings"], dtype=float)
    except (KeyError, TypeError, ValueError, OverflowError):
        raise ValueError("The response did not contain a numeric embedding table.") from None
    if (vectors.ndim != 2 or len(vectors) != len(texts) or vectors.shape[1] == 0
            or not np.isfinite(vectors).all() or np.any(np.linalg.norm(vectors, axis=1) == 0)):
        raise ValueError("Expected one valid, nonzero embedding per question.")
    return vectors


def cosine_similarity(a, b):
    """The same calculation as Step 39, now with model-generated vectors."""
    dot_product = np.dot(a, b)
    magnitude_a = np.linalg.norm(a)
    magnitude_b = np.linalg.norm(b)
    if magnitude_a == 0 or magnitude_b == 0:
        raise ValueError("Cannot compare a zero vector.")
    return float(np.clip(dot_product / (magnitude_a * magnitude_b), -1, 1))


def main():
    parser = argparse.ArgumentParser(description="Find similar sales questions using local embeddings.")
    parser.add_argument("question", nargs="?", default="Why did we earn less money in November?",
                        help="Optional question in double quotes")
    question = parser.parse_args().question.strip()
    if not question:
        parser.error("Enter a question or run without an argument.")

    # 1. The first row represents your question. Each remaining row is an example.
    vectors = get_embeddings([question, *EXAMPLES])
    query = vectors[0]
    print(f"Model: {MODEL}")
    print(f"Question: {question}")
    print(f"Generated {len(vectors)} embeddings with {len(query)} numbers each.")
    print("First six numbers:", np.round(query[:6], 5))
    print(f"Query compared with itself: {cosine_similarity(query, query):.4f}")

    # 2. Use every coordinate in the vectors, even though we printed just six.
    results = []
    for example, vector in zip(EXAMPLES, vectors[1:]):
        score = cosine_similarity(query, vector)
        results.append((score, example))

    # 3. Rank using the full scores. Round only for display.
    results.sort(key=lambda result: result[0], reverse=True)
    print("\nSample questions ranked by cosine similarity")
    for rank, (score, example) in enumerate(results, start=1):
        print(f"{rank}. {score:7.4f}   {example}")
    print("\nThese scores compare wording and meaning. They do not verify sales figures.")


if __name__ == "__main__":
    try:
        main()
    except ValueError as error:
        raise SystemExit(f"Stopped. {error}") from None
