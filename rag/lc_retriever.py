"""LangChain retriever wrapping the v2 hybrid search (Chroma + BM25S + RRF)."""

from __future__ import annotations

from typing import Any

from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pydantic import ConfigDict

from rag.hybrid_v2 import HybridSearcher, get_searcher


class RepositoryRetriever(BaseRetriever):
    """Returns LangChain Documents; metadata keeps every evidence field."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    top_k: int = 6
    source_types: list[str] | None = None
    collection_name: str | None = None  # None = primary repository
    searcher: Any = None

    def _searcher(self) -> HybridSearcher:
        return self.searcher or get_searcher(self.collection_name)

    def _get_relevant_documents(
        self, query: str, *, run_manager: CallbackManagerForRetrieverRun
    ) -> list[Document]:
        results = self._searcher().search(query, top_k=self.top_k, source_types=self.source_types)
        documents = []
        for item in results:
            metadata = dict(item.get("metadata") or {})
            metadata.update(
                chunk_id=item["chunk_id"],
                hybrid_score=item.get("hybrid_score"),
                distance=item.get("distance"),
                semantic_rank=item.get("semantic_rank"),
                keyword_rank=item.get("keyword_rank"),
            )
            documents.append(Document(page_content=item.get("text", ""), metadata=metadata))
        return documents


def document_to_item(document: Document) -> dict[str, Any]:
    """Back to the retrieval-dict shape used by rag.evidence.from_retrieved."""
    meta = dict(document.metadata)
    return {
        "chunk_id": meta.pop("chunk_id", ""),
        "hybrid_score": meta.pop("hybrid_score", None),
        "distance": meta.pop("distance", None),
        "semantic_rank": meta.pop("semantic_rank", None),
        "keyword_rank": meta.pop("keyword_rank", None),
        "metadata": meta,
        "text": document.page_content,
    }
