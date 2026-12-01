"""Hybrid repository retrieval using ChromaDB, BM25S, and RRF."""

import bm25s
import chromadb

from rag.retriever import CHROMA_PATH, COLLECTION_NAME, create_embedding


def reciprocal_rank_fusion(
    semantic_ids,
    keyword_ids,
    rrf_k=60,
    semantic_weight=3.0,
    keyword_weight=1.0,
):
    """Combine semantic and keyword ranks with weighted RRF."""
    scores = {}
    semantic_ranks = {}
    keyword_ranks = {}

    for rank, chunk_id in enumerate(semantic_ids, start=1):
        semantic_ranks[chunk_id] = rank
        scores[chunk_id] = (
            scores.get(chunk_id, 0.0)
            + semantic_weight / (rrf_k + rank)
        )

    for rank, chunk_id in enumerate(keyword_ids, start=1):
        keyword_ranks[chunk_id] = rank
        scores[chunk_id] = (
            scores.get(chunk_id, 0.0)
            + keyword_weight / (rrf_k + rank)
        )

    ranked_ids = sorted(scores, key=lambda cid: (-scores[cid], cid))
    return ranked_ids, scores, semantic_ranks, keyword_ranks


def retrieve_hybrid(question, top_k=5):
    """Retrieve repository evidence using semantic and BM25 keyword search."""
    if not question or not question.strip():
        return []

    client = chromadb.PersistentClient(path=CHROMA_PATH)
    collection = client.get_collection(name=COLLECTION_NAME)

    records = collection.get(include=["documents", "metadatas"])
    ids = records.get("ids", [])
    documents = records.get("documents", [])
    metadatas = records.get("metadatas", [])

    if not ids:
        return []

    # Build a lexical BM25 index from the current stored chunks.
    bm25 = bm25s.BM25()
    corpus_tokens = bm25s.tokenize(documents, stopwords="en")
    bm25.index(corpus_tokens)

    query_tokens = bm25s.tokenize(question, stopwords="en")
    keyword_indices, keyword_scores = bm25.retrieve(
        query_tokens,
        k=len(documents),
        sorted=True,
    )

    # Ignore documents with no lexical match.
    keyword_ids = [
        ids[int(index)]
        for index, score in zip(keyword_indices[0], keyword_scores[0])
        if float(score) > 0
    ]

    # Retrieve the full current collection so every returned candidate has
    # its real ChromaDB distance for compatibility with the existing UI.
    question_embedding = create_embedding(question)
    semantic_results = collection.query(
        query_embeddings=[question_embedding],
        n_results=len(ids),
        include=["distances"],
    )

    semantic_ids = semantic_results["ids"][0]
    semantic_distances = dict(
        zip(semantic_ids, semantic_results["distances"][0])
    )

    ranked_ids, fused_scores, semantic_ranks, keyword_ranks = (
        reciprocal_rank_fusion(semantic_ids, keyword_ids)
    )

    document_by_id = dict(zip(ids, documents))
    metadata_by_id = dict(zip(ids, metadatas))

    retrieved = []
    for rank, chunk_id in enumerate(ranked_ids[:max(1, top_k)], start=1):
        retrieved.append({
            "rank": rank,
            "chunk_id": chunk_id,
            "distance": semantic_distances[chunk_id],
            "metadata": metadata_by_id.get(chunk_id) or {},
            "text": document_by_id.get(chunk_id) or "",
            "hybrid_score": fused_scores[chunk_id],
            "semantic_rank": semantic_ranks.get(chunk_id),
            "keyword_rank": keyword_ranks.get(chunk_id),
        })

    return retrieved
