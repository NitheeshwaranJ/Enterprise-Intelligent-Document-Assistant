import json

import pytest

from app.evaluation.run_dataset import load_cases


def write_dataset(tmp_path, content):
    path = tmp_path / "dataset.jsonl"
    path.write_text(content, encoding="utf-8")
    return path


def test_loads_valid_jsonl_dataset(tmp_path):
    records = [
        {
            "expected_answerable": True,
            "abstained": False,
            "citation_ids": ["chunk-1"],
            "retrieved_chunk_ids": ["chunk-1", "chunk-2"],
            "expected_citation_ids": ["chunk-1"],
            "answer": "The policy grants 20 days.",
            "expected_terms": ["20 days"],
            "latency_ms": 500,
            "input_tokens": 100,
            "output_tokens": 30,
        },
        {
            "expected_answerable": False,
            "abstained": True,
        },
    ]

    content = "\n".join(json.dumps(record) for record in records)
    path = write_dataset(tmp_path, content)

    cases = load_cases(path)

    assert len(cases) == 2
    assert cases[0].expected_answerable is True
    assert cases[0].citation_ids == ("chunk-1",)
    assert cases[0].expected_citation_ids == ("chunk-1",)
    assert cases[1].expected_answerable is False
    assert cases[1].abstained is True


def test_ignores_blank_lines_and_comments(tmp_path):
    record = {
        "expected_answerable": True,
        "abstained": False,
    }

    content = (
        "# Evaluation dataset\n"
        "\n"
        + json.dumps(record)
        + "\n"
    )

    path = write_dataset(tmp_path, content)

    assert len(load_cases(path)) == 1


def test_rejects_string_instead_of_boolean(tmp_path):
    path = write_dataset(
        tmp_path,
        '{"expected_answerable": "false", "abstained": true}',
    )

    with pytest.raises(ValueError, match="JSON Boolean"):
        load_cases(path)


def test_rejects_unknown_fields(tmp_path):
    path = write_dataset(
        tmp_path,
        '{"expected_answerable": true, "abstained": false, "unknown": 1}',
    )

    with pytest.raises(ValueError, match="unknown fields"):
        load_cases(path)


def test_rejects_missing_required_fields(tmp_path):
    path = write_dataset(
        tmp_path,
        '{"expected_answerable": true}',
    )

    with pytest.raises(ValueError, match="missing required fields"):
        load_cases(path)


def test_rejects_invalid_json(tmp_path):
    path = write_dataset(
        tmp_path,
        '{"expected_answerable": true, "abstained": false',
    )

    with pytest.raises(ValueError, match="Invalid JSON at line 1"):
        load_cases(path)


def test_rejects_non_object_json_record(tmp_path):
    path = write_dataset(tmp_path, '["not", "an", "object"]')

    with pytest.raises(ValueError, match="JSON object"):
        load_cases(path)


def test_rejects_invalid_string_array(tmp_path):
    path = write_dataset(
        tmp_path,
        json.dumps({
            "expected_answerable": True,
            "abstained": False,
            "citation_ids": ["chunk-1", ""],
        }),
    )

    with pytest.raises(ValueError, match="non-empty strings"):
        load_cases(path)


def test_rejects_non_array_citation_ids(tmp_path):
    path = write_dataset(
        tmp_path,
        json.dumps({
            "expected_answerable": True,
            "abstained": False,
            "citation_ids": "chunk-1",
        }),
    )

    with pytest.raises(ValueError, match="JSON array"):
        load_cases(path)


def test_rejects_boolean_for_integer_field(tmp_path):
    path = write_dataset(
        tmp_path,
        json.dumps({
            "expected_answerable": True,
            "abstained": False,
            "input_tokens": True,
        }),
    )

    with pytest.raises(ValueError, match="must be an integer"):
        load_cases(path)


def test_rejects_boolean_for_latency(tmp_path):
    path = write_dataset(
        tmp_path,
        json.dumps({
            "expected_answerable": True,
            "abstained": False,
            "latency_ms": True,
        }),
    )

    with pytest.raises(ValueError, match="must be numeric"):
        load_cases(path)


def test_rejects_empty_dataset(tmp_path):
    path = write_dataset(
        tmp_path,
        "# No evaluation cases\n\n",
    )

    with pytest.raises(ValueError, match="contains no cases"):
        load_cases(path)


def test_reports_correct_line_number(tmp_path):
    content = (
        '{"expected_answerable": true, "abstained": false}\n'
        '{"expected_answerable": "false", "abstained": true}\n'
    )

    path = write_dataset(tmp_path, content)

    with pytest.raises(ValueError, match="Line 2"):
        load_cases(path)
