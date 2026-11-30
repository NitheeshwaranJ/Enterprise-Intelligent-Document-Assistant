import time

from app.core.observability import observe_operation
from typing import Callable

from google import genai
from google.genai import types

from app.core.config import settings
from app.services.llm.base import LLMProviderError


class GeminiProvider:
    MAX_ATTEMPTS = 2
    RETRY_DELAY_SECONDS = 0.5

    RETRYABLE_STATUS_CODES = {
        429,
        500,
        502,
        503,
        504,
    }

    def __init__(
        self,
        client=None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = client
        self._sleep_fn = sleep_fn

    @staticmethod
    def _is_retryable(error: Exception) -> bool:
        status_code = getattr(error, "status_code", None)

        if status_code is None:
            status_code = getattr(error, "code", None)

        try:
            status_code = int(status_code)
        except (TypeError, ValueError):
            return False

        return status_code in GeminiProvider.RETRYABLE_STATUS_CODES

    def _get_client(self):
        if self._client is not None:
            return self._client

        if not settings.gemini_api_key:
            raise LLMProviderError(
                "GEMINI_API_KEY is not configured."
            )

        try:
            self._client = genai.Client(
                api_key=settings.gemini_api_key,
            )
        except Exception:
            raise LLMProviderError(
                "Could not initialize the Gemini client."
            ) from None

        return self._client

    @observe_operation("llm.gemini.generate")
    def generate_json(self, prompt: str) -> str:
        client = self._get_client()

        for attempt in range(self.MAX_ATTEMPTS):
            try:
                response = client.models.generate_content(
                    model=settings.gemini_model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.1,
                        max_output_tokens=(
                            settings.gemini_max_output_tokens
                        ),
                    ),
                )

            except Exception as error:
                if (
                    attempt + 1 < self.MAX_ATTEMPTS
                    and self._is_retryable(error)
                ):
                    self._sleep_fn(self.RETRY_DELAY_SECONDS)
                    continue

                raise LLMProviderError(
                    "The Gemini generation request failed."
                ) from None

            response_text = response.text

            if not response_text:
                raise LLMProviderError(
                    "Gemini returned an empty response."
                )

            return response_text

        raise LLMProviderError(
            "The Gemini generation request failed."
        )
