
class FakeEmbeddingProvider:

    def __init__(self, dimension: int = 384):
        self._dimension = dimension

    @property
    def dimension(self) -> int:
        return self._dimension

    def embed_texts(
        self,
        texts: list[str],
    ) -> list[list[float]]:

        return [
            [0.1] * self.dimension
            for _ in texts
        ]

    def embed_query(self, query: str) -> list[float]:

        if not query.strip():
            raise ValueError("Query cannot be empty.")

        return [0.1] * self.dimension
class FakeLLMProvider:

    def __init__(self, response: str):
        self.response = response
        self.calls = 0
        self.last_prompt = None

    def generate_json(self, prompt: str) -> str:
        self.calls += 1
        self.last_prompt = prompt
        return self.response