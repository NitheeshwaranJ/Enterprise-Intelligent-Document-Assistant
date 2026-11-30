
from app.services.retrieval_service import RetrievalService


def make_result(chunk_id, **extra):
    return {
        "chunk_id": chunk_id,
        "content": f"Content for {chunk_id}",
        **extra,
    }


def test_rrf_combines_dense_and_text_rankings():
    dense = [
        make_result("a", similarity=0.9),
        make_result("b", similarity=0.8),
    ]

    text = [
        make_result("b", text_rank=0.5),
        make_result("c", text_rank=0.3),
    ]

    results = RetrievalService.fuse_ranked_results(
        dense_results=dense,
        text_results=text,
        rrf_k=60,
    )

    assert results[0]["chunk_id"] == "b"
    assert results[0]["retrieval_sources"] == [
        "dense",
        "full_text",
    ]

    assert len(results) == 3


def test_rrf_deduplicates_chunks():
    dense = [
        make_result("same", similarity=0.9),
    ]

    text = [
        make_result("same", text_rank=0.5),
    ]

    results = RetrievalService.fuse_ranked_results(
        dense_results=dense,
        text_results=text,
    )

    assert len(results) == 1
    assert results[0]["retrieval_sources"] == [
        "dense",
        "full_text",
    ]


def test_rrf_preserves_source_specific_scores():
    dense = [
        make_result("a", similarity=0.85),
    ]

    text = [
        make_result("a", text_rank=0.4),
    ]

    results = RetrievalService.fuse_ranked_results(
        dense_results=dense,
        text_results=text,
    )

    assert results[0]["similarity"] == 0.85
    assert results[0]["text_rank"] == 0.4
    assert results[0]["rrf_score"] > 0


def test_rrf_handles_empty_results():
    results = RetrievalService.fuse_ranked_results(
        dense_results=[],
        text_results=[],
    )

    assert results == []


def test_rrf_rejects_invalid_constant():
    try:
        RetrievalService.fuse_ranked_results(
            dense_results=[],
            text_results=[],
            rrf_k=0,
        )
    except ValueError as exc:
        assert "positive" in str(exc)
    else:
        raise AssertionError("Expected ValueError")


def test_rrf_does_not_count_duplicate_chunks_twice_in_one_source():
    dense = [
        make_result("a", similarity=0.9),
        make_result("a", similarity=0.9),
        make_result("b", similarity=0.8),
    ]

    text = [
        make_result("a", text_rank=0.5),
    ]

    results = RetrievalService.fuse_ranked_results(
        dense_results=dense,
        text_results=text,
        rrf_k=60,
    )

    assert len(results) == 2

    result_a = next(
        result for result in results
        if result["chunk_id"] == "a"
    )

    # One dense contribution at rank 1 and one full-text
    # contribution at rank 1.
    expected_score = (1 / 61) + (1 / 61)

    assert result_a["rrf_score"] == round(expected_score, 8)
    assert result_a["retrieval_sources"] == [
        "dense",
        "full_text",
    ]
