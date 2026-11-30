from dataclasses import dataclass


@dataclass(frozen=True)
class ContextSource:
    chunk_id: str
    document_title: str
    version_number: int
    page_number: int | None
    chunk_index: int
    content: str


@dataclass(frozen=True)
class BuiltContext:
    text: str
    sources: list[ContextSource]


class ContextBuilder:
    def __init__(
        self,
        max_context_chars: int = 24000,
        max_chunk_chars: int = 6000,
    ) -> None:
        self.max_context_chars = max_context_chars
        self.max_chunk_chars = max_chunk_chars

    def build(
        self,
        retrieved_chunks: list[dict],
    ) -> BuiltContext:
        context_parts: list[str] = []
        sources: list[ContextSource] = []
        used_chars = 0

        for chunk in retrieved_chunks:
            content = str(chunk.get("content", "")).strip()

            if not content:
                continue

            content = content[:self.max_chunk_chars]

            source = ContextSource(
                chunk_id=str(chunk["chunk_id"]),
                document_title=str(
                    chunk.get("document_title")
                    or "Untitled document"
                ),
                version_number=int(
                    chunk.get("version_number", 1)
                ),
                page_number=chunk.get("page_number"),
                chunk_index=int(chunk["chunk_index"]),
                content=content,
            )

            source_header = (
                f"[SOURCE {source.chunk_id}]\n"
                f"Document: {source.document_title}\n"
                f"Version: {source.version_number}\n"
                f"Page: {source.page_number}\n"
                f"Chunk: {source.chunk_index}\n"
            )

            source_text = (
                source_header
                + "Content:\n"
                + content
                + "\n"
            )

            if used_chars + len(source_text) > self.max_context_chars:
                remaining = self.max_context_chars - used_chars

                if remaining <= len(source_header) + 100:
                    break

                source_text = source_text[:remaining]

                # Do not include a source whose content was cut
                # so severely that its provenance is unclear.
                if len(source_text) <= len(source_header) + 100:
                    break

                content = source_text[
                    len(source_header) + len("Content:\n"):
                ].strip()

                source = ContextSource(
                    chunk_id=source.chunk_id,
                    document_title=source.document_title,
                    version_number=source.version_number,
                    page_number=source.page_number,
                    chunk_index=source.chunk_index,
                    content=content,
                )

            context_parts.append(source_text)
            sources.append(source)
            used_chars += len(source_text)

            if used_chars >= self.max_context_chars:
                break

        return BuiltContext(
            text="\n---\n".join(context_parts),
            sources=sources,
        )