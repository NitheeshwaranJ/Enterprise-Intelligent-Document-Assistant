from pathlib import Path
from tests.fakes import FakeEmbeddingProvider
import fitz
import pytest
from docx import Document as DocxDocument

from app.ingestion.chunker import split_into_chunks
from app.ingestion.exceptions import (
    EmptyDocumentError,
    FileTooLargeError,
    InvalidDocumentError,
    UnsupportedFileTypeError,
)
from app.ingestion.extractors import extract_document
from app.ingestion.schemas import ExtractedPage
from app.ingestion.storage import LocalFileStorage
from app.ingestion.validators import validate_document
from app.services.ingestion_service import DocumentIngestionService


def create_pdf(text: str) -> bytes:
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_text((72, 72), text)
    content = pdf.tobytes()
    pdf.close()
    return content


def create_docx(text: str) -> bytes:
    import io

    document = DocxDocument()
    document.add_paragraph(text)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def test_txt_validation():
    assert validate_document("notes.txt", b"Hello EIDA") == ".txt"


def test_reject_unsupported_file():
    with pytest.raises(UnsupportedFileTypeError):
        validate_document("notes.exe", b"content")


def test_reject_empty_file():
    with pytest.raises(InvalidDocumentError):
        validate_document("notes.txt", b"")


def test_reject_oversized_file():
    content = b"a" * (20 * 1024 * 1024 + 1)

    with pytest.raises(FileTooLargeError):
        validate_document("large.txt", content)


def test_reject_invalid_pdf():
    with pytest.raises(InvalidDocumentError):
        validate_document("fake.pdf", b"not a pdf")


def test_extract_txt():
    pages = extract_document(".txt", b"Enterprise RAG assistant")

    assert len(pages) == 1
    assert pages[0].text == "Enterprise RAG assistant"
    assert pages[0].page_number is None


def test_extract_pdf_preserves_page_number():
    content = create_pdf("EIDA PDF extraction test")
    pages = extract_document(".pdf", content)

    assert len(pages) == 1
    assert pages[0].page_number == 1
    assert "EIDA PDF extraction test" in pages[0].text


def test_extract_docx():
    content = create_docx("EIDA DOCX extraction test")
    pages = extract_document(".docx", content)

    assert len(pages) == 1
    assert "EIDA DOCX extraction test" in pages[0].text
    assert pages[0].page_number is None


def test_empty_extracted_document_is_rejected():
    with pytest.raises(EmptyDocumentError):
        extract_document(".txt", b"   ")


def test_chunking_preserves_page_numbers_and_overlap():
    words = [f"word{i}" for i in range(12)]
    pages = [ExtractedPage(text=" ".join(words), page_number=3)]

    chunks = split_into_chunks(pages, chunk_size=5, overlap=2)

    assert len(chunks) == 4
    assert chunks[0].content.split()[-2:] == chunks[1].content.split()[:2]
    assert all(chunk.page_number == 3 for chunk in chunks)
    assert [chunk.chunk_index for chunk in chunks] == [0, 1, 2, 3]


def test_chunking_rejects_invalid_overlap():
    pages = [ExtractedPage(text="some words", page_number=1)]

    with pytest.raises(ValueError):
        split_into_chunks(pages, chunk_size=5, overlap=5)



from uuid import uuid4


def test_storage_uses_version_filename(tmp_path: Path):
    storage = LocalFileStorage(tmp_path)
    version_id = uuid4()

    stored_filename = storage.save(
        b"hello",
        ".txt",
        version_id,
    )

    assert stored_filename == f"{version_id}.txt"
    assert (
        tmp_path / stored_filename
    ).read_bytes() == b"hello"


def test_complete_ingestion_pipeline(tmp_path: Path):
    service = DocumentIngestionService(
        storage=LocalFileStorage(tmp_path),
        embedding_provider=FakeEmbeddingProvider(),
    )

    prepared = service.prepare(
        filename="company-policy.txt",
        content=b"Enterprise document ingestion works.",
    )

    assert prepared.file_size_bytes == len(
        b"Enterprise document ingestion works."
    )

    assert prepared.original_filename == "company-policy.txt"
    assert len(prepared.chunks) == 1
    assert prepared.chunks[0].page_number is None

    assert (
        prepared.chunks[0].content
        == "Enterprise document ingestion works."
    )

    assert prepared.chunks[0].embedding is not None
    assert len(prepared.chunks[0].embedding) == 384

    # prepare() must not store files.
    assert list(tmp_path.iterdir()) == []
