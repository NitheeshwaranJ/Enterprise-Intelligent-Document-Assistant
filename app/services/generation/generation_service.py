from dataclasses import dataclass

from app.core.observability import observe_operation

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.services.generation.context_builder import (
    ContextBuilder,
    ContextSource,
)
from app.services.generation.prompts import build_grounded_prompt
from app.services.llm.base import (
    LLMOutputError,
    LLMProvider,
)


ABSTENTION_MESSAGE = (
    "I couldn't find sufficient information in the "
    "available documents to answer that question."
)


class ModelAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answerable: bool
    answer: str = ""
    citation_chunk_ids: list[str] = Field(default_factory=list)


@dataclass(frozen=True)
class GeneratedAnswer:
    answer: str
    abstained: bool
    citations: list[ContextSource]


class AnswerGenerationService:
    def __init__(
        self,
        provider: LLMProvider,
        context_builder: ContextBuilder | None = None,
    ) -> None:
        self.provider = provider
        self.context_builder = context_builder or ContextBuilder()

    @observe_operation("generation.answer")
    def generate(
        self,
        question: str,
        retrieved_chunks: list[dict],
        history: list[dict] | None = None,
    ) -> GeneratedAnswer:
        if not retrieved_chunks:
            return GeneratedAnswer(
                answer=ABSTENTION_MESSAGE,
                abstained=True,
                citations=[],
            )

        built_context = self.context_builder.build(retrieved_chunks)

        if not built_context.sources:
            return GeneratedAnswer(
                answer=ABSTENTION_MESSAGE,
                abstained=True,
                citations=[],
            )

        prompt = build_grounded_prompt(
            question=question,
            context=built_context.text,
            history=history,
        )

        raw_response = self.provider.generate_json(prompt)

        try:
            parsed = ModelAnswer.model_validate_json(raw_response)
        except (ValidationError, ValueError, TypeError):
            raise LLMOutputError(
                "The language model returned an invalid response."
            ) from None

        if not parsed.answerable:
            return GeneratedAnswer(
                answer=ABSTENTION_MESSAGE,
                abstained=True,
                citations=[],
            )

        answer = parsed.answer.strip()

        if not answer:
            return GeneratedAnswer(
                answer=ABSTENTION_MESSAGE,
                abstained=True,
                citations=[],
            )

        available_sources = {
            source.chunk_id: source
            for source in built_context.sources
        }

        requested_ids = parsed.citation_chunk_ids

        if not requested_ids:
            return GeneratedAnswer(
                answer=ABSTENTION_MESSAGE,
                abstained=True,
                citations=[],
            )

        if any(
            chunk_id not in available_sources
            for chunk_id in requested_ids
        ):
            return GeneratedAnswer(
                answer=ABSTENTION_MESSAGE,
                abstained=True,
                citations=[],
            )

        unique_ids = list(dict.fromkeys(requested_ids))

        citations = [
            available_sources[chunk_id]
            for chunk_id in unique_ids
        ]

        return GeneratedAnswer(
            answer=answer,
            abstained=False,
            citations=citations,
        )
