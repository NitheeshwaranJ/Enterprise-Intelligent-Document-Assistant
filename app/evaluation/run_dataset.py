"""Run deterministic answer evaluation against a JSONL dataset."""

import argparse
import json
from pathlib import Path

from app.evaluation.metrics import (
    AnswerEvaluationCase,
    aggregate_answer_evaluations,
)


ALLOWED_FIELDS = {
    "expected_answerable",
    "abstained",
    "citation_ids",
    "retrieved_chunk_ids",
    "expected_citation_ids",
    "answer",
    "expected_terms",
    "latency_ms",
    "input_tokens",
    "output_tokens",
    "supported_claim_count",
    "factual_claim_count",
}


def _validate_boolean(item: dict, field: str, line_number: int) -> bool:
    value = item.get(field)

    if type(value) is not bool:
        raise ValueError(
            f"Line {line_number}: '{field}' must be a JSON Boolean."
        )

    return value


def _validate_string_list(
    item: dict,
    field: str,
    line_number: int,
) -> tuple[str, ...]:
    value = item.get(field, [])

    if not isinstance(value, list):
        raise ValueError(
            f"Line {line_number}: '{field}' must be a JSON array."
        )

    if any(not isinstance(entry, str) or not entry.strip() for entry in value):
        raise ValueError(
            f"Line {line_number}: '{field}' must contain non-empty strings."
        )

    return tuple(value)


def _validate_optional_number(
    item: dict,
    field: str,
    line_number: int,
):
    value = item.get(field)

    if value is None:
        return None

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(
            f"Line {line_number}: '{field}' must be numeric."
        )

    return value


def _validate_optional_integer(
    item: dict,
    field: str,
    line_number: int,
):
    value = item.get(field)

    if value is None:
        return None

    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(
            f"Line {line_number}: '{field}' must be an integer."
        )

    return value


def _build_case(item: dict, line_number: int) -> AnswerEvaluationCase:
    if not isinstance(item, dict):
        raise ValueError(
            f"Line {line_number}: each JSONL record must be a JSON object."
        )

    unknown_fields = set(item) - ALLOWED_FIELDS

    if unknown_fields:
        raise ValueError(
            f"Line {line_number}: unknown fields: "
            f"{', '.join(sorted(unknown_fields))}."
        )

    required_fields = {"expected_answerable", "abstained"}
    missing_fields = required_fields - set(item)

    if missing_fields:
        raise ValueError(
            f"Line {line_number}: missing required fields: "
            f"{', '.join(sorted(missing_fields))}."
        )

    answer = item.get("answer", "")

    if not isinstance(answer, str):
        raise ValueError(
            f"Line {line_number}: 'answer' must be a string."
        )

    return AnswerEvaluationCase(
        expected_answerable=_validate_boolean(
            item, "expected_answerable", line_number
        ),
        abstained=_validate_boolean(
            item, "abstained", line_number
        ),
        citation_ids=_validate_string_list(
            item, "citation_ids", line_number
        ),
        retrieved_chunk_ids=_validate_string_list(
            item, "retrieved_chunk_ids", line_number
        ),
        expected_citation_ids=_validate_string_list(
            item, "expected_citation_ids", line_number
        ),
        answer=answer,
        expected_terms=_validate_string_list(
            item, "expected_terms", line_number
        ),
        latency_ms=_validate_optional_number(
            item, "latency_ms", line_number
        ),
        input_tokens=_validate_optional_integer(
            item, "input_tokens", line_number
        ),
        output_tokens=_validate_optional_integer(
            item, "output_tokens", line_number
        ),
        supported_claim_count=_validate_optional_integer(
            item, "supported_claim_count", line_number
        ),
        factual_claim_count=_validate_optional_integer(
            item, "factual_claim_count", line_number
        ),
    )


def load_cases(path: Path) -> list[AnswerEvaluationCase]:
    cases = []

    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError as exc:
        raise ValueError(f"Cannot read dataset '{path}': {exc}") from exc

    for line_number, line in enumerate(lines, start=1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue

        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Invalid JSON at line {line_number}: {exc.msg}."
            ) from exc

        cases.append(_build_case(item, line_number))

    if not cases:
        raise ValueError("Evaluation dataset contains no cases.")

    return cases


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate saved EIDA answer outputs."
    )
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    try:
        report = aggregate_answer_evaluations(
            load_cases(args.dataset)
        )
    except ValueError as exc:
        parser.error(str(exc))

    rendered = json.dumps(report, indent=2, allow_nan=False)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            rendered + "\n",
            encoding="utf-8",
        )

    print(rendered)


if __name__ == "__main__":
    main()
