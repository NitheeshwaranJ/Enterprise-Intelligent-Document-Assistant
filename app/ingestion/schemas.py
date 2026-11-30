
from dataclasses import dataclass


@dataclass(frozen=True)
class ExtractedPage:
    text: str
    page_number: int | None


@dataclass(frozen=True)
class DocumentChunk:
    chunk_index: int
    content: str
    page_number: int | None
    word_count: int
    embedding: list[float] | None = None


@dataclass(frozen=True)
class PreparedIngestion:
    original_filename: str
    extension: str
    file_size_bytes: int
    content_hash: str
    mime_type: str
    embedding_model: str
    page_count: int
    chunks: list[DocumentChunk]


@dataclass(frozen=True)
class IngestionResult:
    document_id: str
    version_id: str
    version_number: int
    original_filename: str
    stored_filename: str
    file_size_bytes: int
    chunks: list[DocumentChunk]
