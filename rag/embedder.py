import json
import os
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INPUT_FILE = PROJECT_ROOT / "data" / "chunks.json"
OUTPUT_FILE = PROJECT_ROOT / "data" / "embedded_chunks.json"

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
OLLAMA_URL = f"{OLLAMA_BASE_URL}/api/embed"
MODEL = "nomic-embed-text"


def create_embedding(text):
    """Generate an embedding using Ollama."""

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


def build_embeddings():

    print("\n=== GENERATING EMBEDDINGS ===\n")

    with open(
        INPUT_FILE,
        encoding="utf-8"
    ) as file:

        chunks = json.load(file)

    embedded_chunks = []

    for index, chunk in enumerate(chunks):

        print(
            f"Embedding chunk "
            f"{index + 1}/{len(chunks)}..."
        )

        embedding = create_embedding(
            chunk["text"]
        )

        embedded_chunk = dict(chunk)

        embedded_chunk["embedding"] = embedding

        embedded_chunks.append(
            embedded_chunk
        )

    with open(
        OUTPUT_FILE,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            embedded_chunks,
            file,
            indent=2
        )

    print("\n=== COMPLETE ===")

    print(
        f"Chunks embedded: "
        f"{len(embedded_chunks)}"
    )

    if embedded_chunks:
        print(
            f"Embedding dimensions: "
            f"{len(embedded_chunks[0]['embedding'])}"
        )

    print(
        f"Saved to: {OUTPUT_FILE}"
    )


if __name__ == "__main__":
    build_embeddings()
