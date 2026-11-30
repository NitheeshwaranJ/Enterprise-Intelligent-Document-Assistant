
import json

import pytest

from app.core.observability import observe_operation


def test_observe_operation_logs_success(caplog):
    @observe_operation("test.success")
    def sample_operation():
        return "completed"

    with caplog.at_level("INFO"):
        result = sample_operation()

    assert result == "completed"

    records = [
        record
        for record in caplog.records
        if record.message
    ]

    event = json.loads(records[-1].message)

    assert event["event"] == "service_operation"
    assert event["operation"] == "test.success"
    assert event["outcome"] == "success"
    assert event["duration_ms"] >= 0


def test_observe_operation_logs_failure(caplog):
    @observe_operation("test.failure")
    def sample_operation():
        raise ValueError("sensitive test message")

    with caplog.at_level("ERROR"):
        with pytest.raises(ValueError):
            sample_operation()

    records = [
        record
        for record in caplog.records
        if record.message
    ]

    event = json.loads(records[-1].message)

    assert event["event"] == "service_operation"
    assert event["operation"] == "test.failure"
    assert event["outcome"] == "failure"
    assert event["duration_ms"] >= 0
    assert "sensitive test message" not in records[-1].message
