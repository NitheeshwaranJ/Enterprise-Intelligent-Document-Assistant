
from app.ingestion.schemas import DocumentChunk, ExtractedPage


def split_into_chunks(
    pages: list[ExtractedPage],
    chunk_size: int = 500,
    overlap: int = 75,
) -> list[DocumentChunk]:

    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero.")

    if overlap < 0 or overlap >= chunk_size:
        raise ValueError(
            "Overlap must be non-negative and smaller than chunk size."
        )

    chunks: list[DocumentChunk] = []
    step = chunk_size - overlap

    for page in pages:
        words = page.text.split()

        if not words:
            continue

        for start in range(0, len(words), step):
            selected_words = words[start:start + chunk_size]

            if not selected_words:
                break

            content = " ".join(selected_words)

            chunks.append(
                DocumentChunk(
                    chunk_index=len(chunks),
                    content=content,
                    page_number=page.page_number,
                    word_count=len(selected_words),
                )
            )

            if start + chunk_size >= len(words):
                break

    return chunks
