import json
from pathlib import Path

import chromadb

PROJECT_ROOT = Path(__file__).resolve().parent.parent
EMBEDDED_FILE = str(PROJECT_ROOT / "data" / "embedded_chunks.json")
CHUNKS_FILE = str(PROJECT_ROOT / "data" / "chunks.json")

CHROMA_PATH = str(PROJECT_ROOT / "data" / "chroma")
COLLECTION_NAME = "repository_history"


def build_vector_store():

    print("\n=== UPDATING VECTOR STORE METADATA ===\n")

    with open(
        EMBEDDED_FILE,
        encoding="utf-8"
    ) as file:
        embedded_chunks = json.load(file)

    with open(
        CHUNKS_FILE,
        encoding="utf-8"
    ) as file:
        chunks = json.load(file)

    chunk_metadata = {
        chunk["chunk_id"]: chunk
        for chunk in chunks
    }

    client = chromadb.PersistentClient(
        path=CHROMA_PATH
    )

    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        metadata={
            "description": (
                "Repository code and development "
                "history knowledge base"
            )
        }
    )

    ids = []
    documents = []
    embeddings = []
    metadatas = []

    for chunk in embedded_chunks:

        chunk_id = chunk["chunk_id"]

        metadata_source = chunk_metadata.get(
            chunk_id,
            chunk
        )

        ids.append(chunk_id)

        documents.append(
            chunk["text"]
        )

        embeddings.append(
            chunk["embedding"]
        )

        metadata = {
            "source_type": (
                metadata_source.get("source_type")
                or "unknown"
            ),
            "repository": (
                metadata_source.get("repository")
                or ""
            ),
            "file_path": (
                metadata_source.get("file_path")
                or ""
            ),
            "commit_sha": (
                metadata_source.get("commit_sha")
                or ""
            ),
            "author": (
                metadata_source.get("author")
                or ""
            ),
            "date": (
                metadata_source.get("date")
                or ""
            ),
            "message": (
                metadata_source.get("message")
                or ""
            ),
            "github_url": (
                metadata_source.get("github_url")
                or ""
            )
        }

        metadatas.append(metadata)

    collection.upsert(
        ids=ids,
        documents=documents,
        embeddings=embeddings,
        metadatas=metadatas
    )

    print(
        f"Vectors updated: {len(ids)}"
    )

    print(
        f"Collection: {COLLECTION_NAME}"
    )

    print(
        f"Stored vectors: {collection.count()}"
    )

    print(
        "Metadata fields: "
        "source_type, repository, file_path, "
        "commit_sha, author, date, message, github_url"
    )


if __name__ == "__main__":
    build_vector_store()
