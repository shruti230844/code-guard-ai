import json
import os
import urllib.request
from pathlib import Path

import chromadb

CHROMA_PATH = str(Path(__file__).resolve().parent.parent / "data" / "chroma")
COLLECTION_NAME = "repository_history"

OLLAMA_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/") + "/api/embed"
MODEL = "nomic-embed-text"


def create_embedding(text):
    """Create an embedding for the user's question."""

    payload = json.dumps({
        "model": MODEL,
        "input": text
    }).encode("utf-8")

    request = urllib.request.Request(
        OLLAMA_URL,
        data=payload,
        headers={
            "Content-Type": "application/json"
        },
        method="POST"
    )

    with urllib.request.urlopen(request) as response:
        result = json.loads(
            response.read().decode("utf-8")
        )

    return result["embeddings"][0]


def retrieve(question, top_k=5):
    """Retrieve the most relevant repository evidence."""

    client = chromadb.PersistentClient(
        path=CHROMA_PATH
    )

    collection = client.get_collection(
        name=COLLECTION_NAME
    )

    question_embedding = create_embedding(
        question
    )

    results = collection.query(
        query_embeddings=[question_embedding],
        n_results=top_k
    )

    retrieved = []

    documents = results.get("documents", [[]])[0]
    metadatas = results.get("metadatas", [[]])[0]
    distances = results.get("distances", [[]])[0]
    ids = results.get("ids", [[]])[0]

    for index in range(len(documents)):

        retrieved.append({
            "rank": index + 1,
            "chunk_id": ids[index],
            "distance": distances[index],
            "metadata": metadatas[index],
            "text": documents[index]
        })

    return retrieved


def main():

    question = input(
        "\nEnter your repository question: "
    ).strip()

    if not question:
        print("No question provided.")
        return

    results = retrieve(
        question,
        top_k=5
    )

    print("\n=== RETRIEVED EVIDENCE ===\n")

    for result in results:

        print(
            f"[{result['rank']}] "
            f"distance={result['distance']:.4f}"
        )

        print(
            f"Source: "
            f"{result['metadata'].get('source_type')}"
        )

        file_path = result["metadata"].get(
            "file_path"
        )

        if file_path:
            print(
                f"File: {file_path}"
            )

        commit_sha = result["metadata"].get(
            "commit_sha"
        )

        if commit_sha:
            print(
                f"Commit: {commit_sha}"
            )

        author = result["metadata"].get("author")

        if author:
            print(
                f"Author: {author}"
            )

        date = result["metadata"].get("date")

        if date:
            print(
                f"Date: {date}"
            )

        message = result["metadata"].get("message")

        if message:
            print(
                f"Message: {message}"
            )

        github_url = result["metadata"].get(
            "github_url"
        )

        if github_url:
            print(
                f"GitHub: {github_url}"
            )

        print(
            f"Text: {result['text'][:500]}"
        )
        print("-" * 60)


if __name__ == "__main__":
    main()
