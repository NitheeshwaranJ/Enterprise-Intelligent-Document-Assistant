from typing import Protocol


class LLMProviderError(RuntimeError):
    """Raised when an LLM provider cannot generate a response."""


class LLMOutputError(RuntimeError):
    """Raised when an LLM response is invalid or cannot be parsed."""


class LLMProvider(Protocol):
    def generate_json(self, prompt: str) -> str:
        """Generate a JSON response from a prompt."""
        ...