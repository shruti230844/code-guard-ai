"""Runs the indexer + hybrid search against a REAL ChromaDB (in-memory) to verify filter syntax."""

import subprocess
import uuid

import chromadb

from backend.config import get_settings
from database.db import get_db
from ingestion.indexer import GitRepo, KnowledgeIndexer
from rag.hybrid_v2 import HybridSearcher
from tests.fakes import fake_embed, fake_embed_query


def test_index_and_search_with_real_chroma(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)  # noqa: E731
    run("init", "-q", "-b", "main")
    run("config", "user.email", "t@e.com")
    run("config", "user.name", "T")
    (repo / "mailer.py").write_text("def send_email(to):\n    return smtp.send(to)\n")
    run("add", ".")
    run("commit", "-qm", "Add mailer")
    (repo / "mailer.py").write_text("def send_email(to):\n    retry(3)\n    return smtp.send(to)\n")
    run("commit", "-qam", "Retry email sending three times because SMTP timeouts dropped mails")

    collection = chromadb.EphemeralClient().create_collection(f"t{uuid.uuid4().hex[:8]}", metadata={"hnsw:space": "cosine"})
    indexer = KnowledgeIndexer(get_settings(), collection, lambda ts: [fake_embed(t) for t in ts], get_db(), repo=GitRepo(repo))
    stats = indexer.full_index(sync=False)
    assert stats["chunk_count"] == collection.count() > 0

    searcher = HybridSearcher(collection, fake_embed_query)
    hits = searcher.search("why retry email smtp timeouts", top_k=3, source_types=["commit"])
    assert hits and all(h["metadata"]["source_type"] == "commit" for h in hits)
    assert "Retry email" in hits[0]["metadata"]["message"]

    indexer._delete_file("mailer.py")  # exercises the $and/$in where-filter on real Chroma
    remaining = collection.get(where={"file_path": "mailer.py"})["metadatas"]
    assert remaining and all(m["source_type"] == "commit" for m in remaining)
