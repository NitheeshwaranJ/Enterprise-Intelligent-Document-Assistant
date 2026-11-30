import pytest

from app.performance.benchmark import percentile, summarize


def test_percentile_returns_expected_nearest_rank():
    assert percentile([10, 20, 30, 40, 50], 95) == 50


def test_percentile_handles_unsorted_values():
    assert percentile([50, 10, 40, 20, 30], 50) == 30


def test_summarize_returns_expected_statistics():
    result = summarize([10, 20, 30, 40, 50])

    assert result["sample_count"] == 5
    assert result["min_ms"] == 10
    assert result["mean_ms"] == 30
    assert result["median_ms"] == 30
    assert result["p95_ms"] == 50
    assert result["max_ms"] == 50


def test_percentile_rejects_empty_samples():
    with pytest.raises(ValueError):
        percentile([], 95)


def test_summarize_rejects_empty_samples():
    with pytest.raises(ValueError):
        summarize([])
