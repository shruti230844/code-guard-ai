import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INPUT_FILE = PROJECT_ROOT / "data" / "all_documents.json"
OUTPUT_FILE = PROJECT_ROOT / "data" / "chunks.json"


def document_to_text(document):
    """Convert a structured document into searchable text."""

    parts = []

    source_type = document.get("source_type")
    parts.append(f"Source type: {source_type}")

    for key, value in document.items():

        if key in {"source_type", "content"}:
            continue

        if value is not None:
            parts.append(f"{key}: {value}")

    content = document.get("content")

    if isinstance(content, dict):

        for key, value in content.items():

            if value is None:
                continue

            if isinstance(value, list):
                value = ", ".join(
                    str(item)
                    for item in value
                )

            parts.append(f"{key}: {value}")

    elif content is not None:
        parts.append(str(content))

    return "\n".join(parts)


def create_chunks(text, chunk_size=800, overlap=100):
    """Split text into overlapping word-based chunks."""

    words = text.split()

    chunks = []
    start = 0

    while start < len(words):

        end = min(
            start + chunk_size,
            len(words)
        )

        chunk = " ".join(words[start:end])

        chunks.append(chunk)

        if end == len(words):
            break

        start = end - overlap

    return chunks


def build_chunks():

    print("\n=== BUILDING SEARCHABLE CHUNKS ===\n")

    with open(
        INPUT_FILE,
        encoding="utf-8"
    ) as file:

        documents = json.load(file)

    all_chunks = []

    for document_id, document in enumerate(documents):

        text = document_to_text(document)

        chunks = create_chunks(text)

        for chunk_id, chunk in enumerate(chunks):

            all_chunks.append({
                "chunk_id": f"{document_id}_{chunk_id}",
                "document_id": document_id,
                "source_type": document.get(
                    "source_type"
                ),
                "repository": document.get(
                    "repository"
                ),
                "file_path": document.get(
                    "file_path"
                ),
                "commit_sha": document.get(
                    "commit_sha"
                ),
                "author": document.get(
                    "author"
                ),
                "date": document.get(
                    "date"
                ),
                "message": document.get(
                    "message"
                ),
                "github_url": document.get(
                    "github_url"
                ),
                "text": chunk
            })
    with open(
        OUTPUT_FILE,
        "w",
        encoding="utf-8"
    ) as file:

        json.dump(
            all_chunks,
            file,
            indent=2,
            ensure_ascii=False
        )

    print(
        f"Documents processed: "
        f"{len(documents)}"
    )

    print(
        f"Chunks created: "
        f"{len(all_chunks)}"
    )

    print(
        f"Saved to: "
        f"{OUTPUT_FILE}"
    )


if __name__ == "__main__":
    build_chunks()
