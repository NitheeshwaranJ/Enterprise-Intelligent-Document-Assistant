
from io import BytesIO

import pymupdf
from docx import Document as DocxDocument

from app.ingestion.exceptions import (
    EmptyDocumentError,
    InvalidDocumentError,
    UnsupportedFileTypeError,
)
from app.ingestion.schemas import ExtractedPage


def extract_pdf(content: bytes) -> list[ExtractedPage]:
    try:
        with pymupdf.open(stream=content, filetype="pdf") as pdf:
            pages = [
                ExtractedPage(
                    text=page.get_text("text").strip(),
                    page_number=index + 1,
                )
                for index, page in enumerate(pdf)
            ]

    except Exception as exc:
        raise InvalidDocumentError(
            "Unable to read this PDF document."
        ) from exc

    return pages


def extract_docx(content: bytes) -> list[ExtractedPage]:
    try:
        document = DocxDocument(BytesIO(content))

        text_parts = [
            paragraph.text.strip()
            for paragraph in document.paragraphs
            if paragraph.text.strip()
        ]

        for table in document.tables:
            for row in table.rows:
                cells = [
                    cell.text.strip()
                    for cell in row.cells
                    if cell.text.strip()
                ]

                if cells:
                    text_parts.append(" | ".join(cells))

    except Exception as exc:
        raise InvalidDocumentError(
            "Unable to read this DOCX document."
        ) from exc

    return [
        ExtractedPage(
            text="\n".join(text_parts),
            page_number=None,
        )
    ]


def extract_txt(content: bytes) -> list[ExtractedPage]:
    try:
        text = content.decode("utf-8-sig").strip()

    except UnicodeDecodeError as exc:
        raise InvalidDocumentError(
            "Unable to decode this TXT document."
        ) from exc

    return [
        ExtractedPage(
            text=text,
            page_number=None,
        )
    ]


def extract_document(
    extension: str,
    content: bytes,
) -> list[ExtractedPage]:

    if extension == ".pdf":
        pages = extract_pdf(content)

    elif extension == ".docx":
        pages = extract_docx(content)

    elif extension == ".txt":
        pages = extract_txt(content)

    else:
        raise UnsupportedFileTypeError(
            f"Unsupported document extension: {extension}"
        )

    if not any(page.text.strip() for page in pages):
        raise EmptyDocumentError(
            "No extractable text was found. Scanned PDFs require OCR, "
            "which is not implemented yet."
        )

    return pages
