from app.services.generation.generation_service import (
    ABSTENTION_MESSAGE,
    AnswerGenerationService,
)
from app.services.llm.base import LLMOutputError
from tests.fakes import FakeLLMProvider


def sample_chunk(chunk_id="chunk-123"):
    return {
        "chunk_id": chunk_id,
        "document_title": "Employee Handbook",
        "version_number": 1,
        "page_number": 4,
        "chunk_index": 2,
        "content": "Employees receive 20 days of annual leave.",
    }


def test_generation_returns_grounded_answer_with_valid_citation():
    provider = FakeLLMProvider(
        """
        {
            "answerable": true,
            "answer": "Employees receive 20 days of annual leave.",
            "citation_chunk_ids": ["chunk-123"]
        }
        """
    )

    service = AnswerGenerationService(provider=provider)

    result = service.generate(
        question="How many annual leave days do employees receive?",
        retrieved_chunks=[sample_chunk()],
    )

    assert result.abstained is False
    assert "20 days" in result.answer
    assert len(result.citations) == 1
    assert result.citations[0].chunk_id == "chunk-123"
    assert provider.calls == 1


def test_generation_abstains_when_no_chunks_are_retrieved():
    provider = FakeLLMProvider(
        '{"answerable": true, "answer": "Unexpected", '
        '"citation_chunk_ids": ["chunk-123"]}'
    )

    service = AnswerGenerationService(provider=provider)

    result = service.generate(
        question="What is the leave policy?",
        retrieved_chunks=[],
    )

    assert result.abstained is True
    assert result.answer == ABSTENTION_MESSAGE
    assert result.citations == []
    assert provider.calls == 0


def test_generation_abstains_when_model_says_not_answerable():
    provider = FakeLLMProvider(
        """
        {
            "answerable": false,
            "answer": "",
            "citation_chunk_ids": []
        }
        """
    )

    service = AnswerGenerationService(provider=provider)

    result = service.generate(
        question="What is the company's revenue?",
        retrieved_chunks=[sample_chunk()],
    )

    assert result.abstained is True
    assert result.answer == ABSTENTION_MESSAGE
    assert result.citations == []


def test_generation_rejects_fabricated_citation_ids():
    provider = FakeLLMProvider(
        """
        {
            "answerable": true,
            "answer": "The answer is 20 days.",
            "citation_chunk_ids": ["fabricated-chunk-id"]
        }
        """
    )

    service = AnswerGenerationService(provider=provider)

    result = service.generate(
        question="How many leave days?",
        retrieved_chunks=[sample_chunk()],
    )

    assert result.abstained is True
    assert result.citations == []


def test_generation_rejects_invalid_model_json():
    provider = FakeLLMProvider(
        "This is not valid JSON."
    )

    service = AnswerGenerationService(provider=provider)

    try:
        service.generate(
            question="What is the policy?",
            retrieved_chunks=[sample_chunk()],
        )
        assert False, "Expected LLMOutputError"
    except LLMOutputError:
        pass