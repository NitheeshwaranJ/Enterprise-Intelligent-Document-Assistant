import pytest

from app.evaluation.metrics import (
    AnswerEvaluationCase,
    aggregate_answer_evaluations,
    evaluate_answer_case,
)


def test_answerability_accuracy_is_correct_classification():
    good = AnswerEvaluationCase(
        expected_answerable=True,
        abstained=False,
        citation_ids=("a",),
        retrieved_chunk_ids=("a",),
    )
    bad = AnswerEvaluationCase(
        expected_answerable=False,
        abstained=False,
        citation_ids=("a",),
        retrieved_chunk_ids=("a",),
    )
    assert evaluate_answer_case(good)["answerability_correct"] == 1
    assert evaluate_answer_case(bad)["answerability_correct"] == 0


def test_abstention_recall_only_uses_unanswerable_cases():
    cases = [
        AnswerEvaluationCase(
            expected_answerable=True,
            abstained=False,
            citation_ids=("a",),
            retrieved_chunk_ids=("a",),
        ),
        AnswerEvaluationCase(expected_answerable=False, abstained=True),
        AnswerEvaluationCase(expected_answerable=False, abstained=False),
    ]
    report = aggregate_answer_evaluations(cases)
    assert report["answerability_accuracy"] == pytest.approx(2 / 3)
    assert report["abstention_recall"] == pytest.approx(0.5)


def test_fabricated_citations_reduce_validity():
    case = AnswerEvaluationCase(
        expected_answerable=True,
        abstained=False,
        citation_ids=("a", "fake"),
        retrieved_chunk_ids=("a",),
    )
    assert evaluate_answer_case(case)["citation_validity"] == 0.5


def test_missing_citations_are_not_reported_as_perfect_validity():
    case = AnswerEvaluationCase(
        expected_answerable=True,
        abstained=False,
    )
    assert evaluate_answer_case(case)["citation_validity"] is None


def test_empty_dataset_is_rejected():
    with pytest.raises(ValueError, match="At least one"):
        aggregate_answer_evaluations([])


def test_token_and_latency_aggregation():
    report = aggregate_answer_evaluations([
        AnswerEvaluationCase(
            True, False, ("a",), ("a",),
            latency_ms=100, input_tokens=10, output_tokens=3,
        ),
        AnswerEvaluationCase(
            False, True,
            latency_ms=300, input_tokens=20, output_tokens=4,
        ),
    ])
    assert report["mean_latency_ms"] == 200
    assert report["total_input_tokens"] == 30
    assert report["total_output_tokens"] == 7


def test_human_annotated_faithfulness_uses_claim_labels():
    case = AnswerEvaluationCase(
        expected_answerable=True,
        abstained=False,
        citation_ids=("a",),
        retrieved_chunk_ids=("a",),
        supported_claim_count=3,
        factual_claim_count=4,
    )
    assert evaluate_answer_case(case)["human_annotated_faithfulness"] == 0.75


def test_faithfulness_annotation_rejects_more_supported_than_total_claims():
    case = AnswerEvaluationCase(
        expected_answerable=True,
        abstained=False,
        supported_claim_count=3,
        factual_claim_count=2,
    )
    with pytest.raises(ValueError, match="cannot exceed"):
        evaluate_answer_case(case)


def test_perfect_expected_citation_metrics():
    case = AnswerEvaluationCase(
        expected_answerable=True,
        abstained=False,
        citation_ids=("a", "b"),
        retrieved_chunk_ids=("a", "b", "c"),
        expected_citation_ids=("a", "b"),
    )

    result = evaluate_answer_case(case)

    assert result["citation_precision"] == 1.0
    assert result["citation_recall"] == 1.0
    assert result["citation_f1"] == 1.0


def test_missing_expected_citation_reduces_recall():
    case = AnswerEvaluationCase(
        expected_answerable=True,
        abstained=False,
        citation_ids=("a",),
        retrieved_chunk_ids=("a", "b"),
        expected_citation_ids=("a", "b"),
    )

    result = evaluate_answer_case(case)

    assert result["citation_precision"] == 1.0
    assert result["citation_recall"] == 0.5
    assert result["citation_f1"] == pytest.approx(2 / 3)


def test_extra_citation_reduces_precision():
    case = AnswerEvaluationCase(
        expected_answerable=True,
        abstained=False,
        citation_ids=("a", "b", "c"),
        retrieved_chunk_ids=("a", "b", "c"),
        expected_citation_ids=("a", "b"),
    )

    result = evaluate_answer_case(case)

    assert result["citation_precision"] == pytest.approx(2 / 3)
    assert result["citation_recall"] == 1.0
    assert result["citation_f1"] == 0.8


def test_duplicate_citations_do_not_inflate_metrics():
    case = AnswerEvaluationCase(
        expected_answerable=True,
        abstained=False,
        citation_ids=("a", "a", "b"),
        retrieved_chunk_ids=("a", "b"),
        expected_citation_ids=("a", "b"),
    )

    result = evaluate_answer_case(case)

    assert result["citation_precision"] == 1.0
    assert result["citation_recall"] == 1.0
    assert result["citation_f1"] == 1.0


def test_unlabelled_cases_return_none_for_expected_citation_metrics():
    case = AnswerEvaluationCase(
        expected_answerable=True,
        abstained=False,
        citation_ids=("a",),
        retrieved_chunk_ids=("a",),
    )

    result = evaluate_answer_case(case)

    assert result["citation_precision"] is None
    assert result["citation_recall"] is None
    assert result["citation_f1"] is None


def test_aggregate_citation_metrics_ignore_unlabelled_cases():
    labelled = AnswerEvaluationCase(
        expected_answerable=True,
        abstained=False,
        citation_ids=("a",),
        retrieved_chunk_ids=("a", "b"),
        expected_citation_ids=("a", "b"),
    )
    unlabelled = AnswerEvaluationCase(
        expected_answerable=True,
        abstained=False,
        citation_ids=("x",),
        retrieved_chunk_ids=("x",),
    )

    report = aggregate_answer_evaluations([labelled, unlabelled])

    assert report["citation_labelled_case_count"] == 1
    assert report["citation_precision"] == 1.0
    assert report["citation_recall"] == 0.5
    assert report["citation_f1"] == pytest.approx(2 / 3)


def test_expected_citations_must_be_retrieved():
    case = AnswerEvaluationCase(
        expected_answerable=True,
        abstained=False,
        citation_ids=("a",),
        retrieved_chunk_ids=("a",),
        expected_citation_ids=("missing",),
    )

    with pytest.raises(ValueError, match="expected_citation_ids"):
        evaluate_answer_case(case)

