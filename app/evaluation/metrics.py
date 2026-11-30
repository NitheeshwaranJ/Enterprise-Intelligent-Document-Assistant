"""Deterministic evaluation metrics for labelled EIDA test cases."""

from dataclasses import dataclass
from math import isfinite
from typing import Iterable


@dataclass(frozen=True)
class AnswerEvaluationCase:
    expected_answerable: bool
    abstained: bool
    citation_ids: tuple[str, ...] = ()
    retrieved_chunk_ids: tuple[str, ...] = ()
    answer: str = ""
    expected_terms: tuple[str, ...] = ()
    latency_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    supported_claim_count: int | None = None
    factual_claim_count: int | None = None
    expected_citation_ids: tuple[str, ...] = ()


def _safe_div(numerator: float, denominator: float) -> float:
    return round(numerator / denominator, 6) if denominator else 0.0


def _validate_case(case: AnswerEvaluationCase) -> None:
    if type(case.expected_answerable) is not bool:
        raise ValueError("expected_answerable must be a Boolean.")

    if type(case.abstained) is not bool:
        raise ValueError("abstained must be a Boolean.")

    for field_name in (
        "citation_ids",
        "retrieved_chunk_ids",
        "expected_terms",
        "expected_citation_ids",
    ):
        values = getattr(case, field_name)

        if not isinstance(values, (tuple, list)):
            raise ValueError(f"{field_name} must be a list or tuple.")

        if any(not isinstance(value, str) or not value.strip() for value in values):
            raise ValueError(f"{field_name} must contain non-empty strings.")

    if not isinstance(case.answer, str):
        raise ValueError("answer must be a string.")

    if case.expected_citation_ids:
        expected = set(case.expected_citation_ids)
        retrieved = set(case.retrieved_chunk_ids)

        if not expected.issubset(retrieved):
            raise ValueError(
                "expected_citation_ids must be present in retrieved_chunk_ids."
            )

    if case.latency_ms is not None:
        if (
            isinstance(case.latency_ms, bool)
            or not isinstance(case.latency_ms, (int, float))
            or not isfinite(case.latency_ms)
            or case.latency_ms < 0
        ):
            raise ValueError("latency_ms must be a finite non-negative number.")

    for field_name in ("input_tokens", "output_tokens"):
        value = getattr(case, field_name)

        if value is not None and (
            isinstance(value, bool)
            or not isinstance(value, int)
            or value < 0
        ):
            raise ValueError(f"{field_name} must be a non-negative integer.")

    for field_name in ("supported_claim_count", "factual_claim_count"):
        value = getattr(case, field_name)

        if value is not None and (
            isinstance(value, bool)
            or not isinstance(value, int)
            or value < 0
        ):
            raise ValueError(f"{field_name} must be a non-negative integer.")

    if (
        case.supported_claim_count is not None
        and case.factual_claim_count is not None
        and case.supported_claim_count > case.factual_claim_count
    ):
        raise ValueError(
            "supported_claim_count cannot exceed factual_claim_count."
        )


def evaluate_answer_case(case: AnswerEvaluationCase) -> dict:
    """Evaluate answerability, citations, term coverage and faithfulness."""

    _validate_case(case)

    correct_answerability = (
        case.expected_answerable == (not case.abstained)
    )

    expected_retrieved = set(case.retrieved_chunk_ids)
    actual_citations = list(case.citation_ids)

    valid_citations = sum(
        citation_id in expected_retrieved
        for citation_id in actual_citations
    )

    terms = [
        term.casefold()
        for term in case.expected_terms
        if term.strip()
    ]

    answer = case.answer.casefold()
    covered_terms = sum(term in answer for term in terms)

    faithfulness = None

    if case.factual_claim_count is not None:
        if case.factual_claim_count == 0:
            faithfulness = None
        else:
            faithfulness = _safe_div(
                case.supported_claim_count or 0,
                case.factual_claim_count,
            )

    # Expected citation metrics are available only when gold
    # citation labels have been supplied for this case.
    citation_precision = None
    citation_recall = None
    citation_f1 = None
    matching_expected_citations = 0
    unique_actual_count = len(set(actual_citations))

    if case.expected_citation_ids:
        expected = set(case.expected_citation_ids)
        actual = set(actual_citations)

        matching_expected_citations = len(expected & actual)

        citation_precision = _safe_div(
            matching_expected_citations,
            len(actual),
        )

        citation_recall = _safe_div(
            matching_expected_citations,
            len(expected),
        )

        if citation_precision + citation_recall:
            citation_f1 = _safe_div(
                2 * citation_precision * citation_recall,
                citation_precision + citation_recall,
            )
        else:
            citation_f1 = 0.0

    return {
        "answerability_correct": int(correct_answerability),
        "abstained": int(case.abstained),
        "correct_abstention": int(
            (not case.expected_answerable) and case.abstained
        ),
        "unanswerable_case": int(not case.expected_answerable),
        "citation_count": len(actual_citations),
        "valid_citation_count": valid_citations,
        "citation_coverage": int(
            (not case.abstained) and bool(actual_citations)
        ) if case.expected_answerable else int(
            case.abstained and not actual_citations
        ),
        "citation_validity": (
            _safe_div(valid_citations, len(actual_citations))
            if actual_citations else None
        ),
        "expected_citation_count": len(case.expected_citation_ids),
        "unique_actual_citation_count": unique_actual_count,
        "matching_expected_citation_count": matching_expected_citations,
        "citation_precision": citation_precision,
        "citation_recall": citation_recall,
        "citation_f1": citation_f1,
        "expected_term_coverage": (
            _safe_div(covered_terms, len(terms)) if terms else None
        ),
        "human_annotated_faithfulness": faithfulness,
        "latency_ms": case.latency_ms,
        "input_tokens": case.input_tokens,
        "output_tokens": case.output_tokens,
    }


def aggregate_answer_evaluations(
    cases: Iterable[AnswerEvaluationCase],
) -> dict:
    rows = [evaluate_answer_case(case) for case in cases]

    if not rows:
        raise ValueError("At least one evaluation case is required.")

    unanswerable = [
        row for row in rows if row["unanswerable_case"]
    ]

    answerable = [
        row for row in rows if not row["unanswerable_case"]
    ]

    actual_abstentions = sum(
        row["abstained"] for row in rows
    )

    citation_counts = sum(
        row["citation_count"] for row in rows
    )

    valid_counts = sum(
        row["valid_citation_count"] for row in rows
    )

    latencies = [
        row["latency_ms"]
        for row in rows
        if row["latency_ms"] is not None
    ]

    input_tokens = [
        row["input_tokens"]
        for row in rows
        if row["input_tokens"] is not None
    ]

    output_tokens = [
        row["output_tokens"]
        for row in rows
        if row["output_tokens"] is not None
    ]

    faithfulness_scores = [
        row["human_annotated_faithfulness"]
        for row in rows
        if row["human_annotated_faithfulness"] is not None
    ]

    labelled_citation_rows = [
        row for row in rows
        if row["expected_citation_count"] > 0
    ]

    expected_citation_total = sum(
        row["expected_citation_count"]
        for row in labelled_citation_rows
    )

    actual_labelled_citation_total = sum(
        row["unique_actual_citation_count"]
        for row in labelled_citation_rows
    )

    matching_citation_total = sum(
        row["matching_expected_citation_count"]
        for row in labelled_citation_rows
    )

    citation_precision = (
        _safe_div(
            matching_citation_total,
            actual_labelled_citation_total,
        )
        if labelled_citation_rows else None
    )

    citation_recall = (
        _safe_div(
            matching_citation_total,
            expected_citation_total,
        )
        if labelled_citation_rows else None
    )

    citation_f1 = None

    if citation_precision is not None and citation_recall is not None:
        if citation_precision + citation_recall:
            citation_f1 = _safe_div(
                2 * citation_precision * citation_recall,
                citation_precision + citation_recall,
            )
        else:
            citation_f1 = 0.0

    return {
        "case_count": len(rows),
        "answerability_accuracy": _safe_div(
            sum(row["answerability_correct"] for row in rows),
            len(rows),
        ),
        "abstention_recall": _safe_div(
            sum(row["correct_abstention"] for row in unanswerable),
            len(unanswerable),
        ),
        "answer_citation_coverage": _safe_div(
            sum(row["citation_coverage"] for row in answerable),
            len(answerable),
        ),
        "human_annotated_faithfulness": (
            round(sum(faithfulness_scores) / len(faithfulness_scores), 6)
            if faithfulness_scores else None
        ),
        "abstention_precision": _safe_div(
            sum(row["correct_abstention"] for row in rows),
            actual_abstentions,
        ),
        "citation_validity": (
            _safe_div(valid_counts, citation_counts)
            if citation_counts else None
        ),
        "citation_precision": citation_precision,
        "citation_recall": citation_recall,
        "citation_f1": citation_f1,
        "citation_labelled_case_count": len(labelled_citation_rows),
        "mean_latency_ms": (
            round(sum(latencies) / len(latencies), 2)
            if latencies else None
        ),
        "total_input_tokens": (
            sum(input_tokens) if input_tokens else None
        ),
        "total_output_tokens": (
            sum(output_tokens) if output_tokens else None
        ),
    }
