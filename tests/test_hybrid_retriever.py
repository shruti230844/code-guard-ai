from rag.hybrid_retriever import reciprocal_rank_fusion


def test_semantic_results_get_higher_weight():
    ranked, scores, semantic_ranks, keyword_ranks = (
        reciprocal_rank_fusion(
            semantic_ids=["README.md", "backend/main.py"],
            keyword_ids=["backend/main.py", "README.md"],
        )
    )

    assert ranked[0] == "README.md"
    assert scores["README.md"] > scores["backend/main.py"]


def test_results_from_both_searches_are_preserved():
    ranked, scores, semantic_ranks, keyword_ranks = (
        reciprocal_rank_fusion(
            semantic_ids=["semantic-result"],
            keyword_ids=["keyword-result"],
        )
    )

    assert set(ranked) == {"semantic-result", "keyword-result"}
    assert "semantic-result" in semantic_ranks
    assert keyword_ranks["keyword-result"] == 1


def test_empty_rankings_return_no_results():
    ranked, scores, semantic_ranks, keyword_ranks = (
        reciprocal_rank_fusion([], [])
    )

    assert ranked == []
    assert scores == {}
    assert semantic_ranks == {}
    assert keyword_ranks == {}
