import pytest

pytest.importorskip("google.genai")

from app.services.llm.gemini_provider import GeminiProvider


class _Models:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def generate_content(self, **kwargs):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class _Client:
    def __init__(self, outcomes):
        self.models = _Models(outcomes)


def _response(text='{"answerable":false}'):
    return type("Response", (), {"text": text, "usage_metadata": None})()


def test_known_transient_status_is_retryable():
    error = type("ApiError", (Exception,), {"status_code": 503})("temporary")
    assert GeminiProvider._is_retryable(error) is True


def test_bad_request_is_not_retryable():
    error = type("ApiError", (Exception,), {"status_code": 400})("bad request")
    assert GeminiProvider._is_retryable(error) is False


def test_unknown_sdk_error_is_not_retryable():
    assert GeminiProvider._is_retryable(RuntimeError("unknown")) is False


def test_generate_retries_transient_failure_then_succeeds():
    error = type("ApiError", (Exception,), {"status_code": 503})("temporary")
    client = _Client([error, _response()])
    sleeps = []
    provider = GeminiProvider(client=client, sleep_fn=sleeps.append)
    assert provider.generate_json("safe prompt") == '{"answerable":false}'
    assert client.models.calls == 2
    assert sleeps == [0.5]


def test_generate_does_not_retry_permanent_failure():
    error = type("ApiError", (Exception,), {"status_code": 400})("bad request")
    client = _Client([error, _response()])
    provider = GeminiProvider(client=client, sleep_fn=lambda _: pytest.fail("must not sleep"))
    with pytest.raises(Exception) as captured:
        provider.generate_json("safe prompt")
    assert captured.value.__class__.__name__ == "LLMProviderError"
    assert client.models.calls == 1

