
import pytest

from app.services.retrieval_evaluation import evaluate_retrieval


def test_perfect_retrieval_metrics():
    results = evaluate_retrieval(
        retrieved_chunk_ids=["a", "b", "c"],
        relevant_chunk_ids=["a", "b", "c"],
        k=3,
    )

    assert results["precision_at_k"] == 1.0
    assert results["recall_at_k"] == 1.0
    assert results["mrr"] == 1.0


def test_precision_recall_and_mrr():
    results = evaluate_retrieval(
        retrieved_chunk_ids=["x", "b", "c", "a"],
        relevant_chunk_ids=["a", "b"],
        k=4,
    )

    assert results["precision_at_k"] == 0.5
    assert results["recall_at_k"] == 1.0
    assert results["mrr"] == 0.5


def test_no_relevant_results():
    results = evaluate_retrieval(
        retrieved_chunk_ids=["x", "y", "z"],
        relevant_chunk_ids=["a"],
        k=3,
    )

    assert results["precision_at_k"] == 0.0
    assert results["recall_at_k"] == 0.0
    assert results["mrr"] == 0.0


def test_duplicate_retrieved_ids_do_not_inflate_precision():
    results = evaluate_retrieval(
        retrieved_chunk_ids=["a", "a", "b"],
        relevant_chunk_ids=["a", "b"],
        k=3,
    )

    assert results["retrieved_count"] == 2
    assert results["relevant_retrieved_count"] == 2
    assert results["precision_at_k"] == pytest.approx(2 / 3)
    assert results["recall_at_k"] == 1.0
    assert results["mrr"] == 1.0


def test_duplicate_retrieved_ids_do_not_distort_rank():
    results = evaluate_retrieval(
        retrieved_chunk_ids=["x", "x", "a"],
        relevant_chunk_ids=["a"],
        k=3,
    )

    assert results["retrieved_count"] == 2
    assert results["precision_at_k"] == pytest.approx(1 / 3)
    assert results["recall_at_k"] == 1.0
    assert results["mrr"] == 0.5


def test_duplicate_relevant_ids_do_not_inflate_relevant_count():
    results = evaluate_retrieval(
        retrieved_chunk_ids=["a", "b"],
        relevant_chunk_ids=["a", "a", "b"],
        k=2,
    )

    assert results["relevant_count"] == 2
    assert results["relevant_retrieved_count"] == 2
    assert results["recall_at_k"] == 1.0


def test_empty_relevant_set_is_rejected():
    with pytest.raises(ValueError, match="relevant chunk"):
        evaluate_retrieval(
            retrieved_chunk_ids=["a"],
            relevant_chunk_ids=[],
            k=5,
        )


def test_invalid_k_is_rejected():
    with pytest.raises(ValueError, match="between 1 and 100"):
        evaluate_retrieval(
            retrieved_chunk_ids=["a"],
            relevant_chunk_ids=["a"],
            k=0,
        )


def test_empty_retrieval_returns_zero_metrics():
    results = evaluate_retrieval(
        retrieved_chunk_ids=[],
        relevant_chunk_ids=["a"],
        k=5,
    )

    assert results["retrieved_count"] == 0
    assert results["precision_at_k"] == 0.0
    assert results["recall_at_k"] == 0.0
    assert results["mrr"] == 0.0
