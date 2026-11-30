
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from app.ingestion.exceptions import (
    FileTooLargeError,
    InvalidDocumentError,
    UnsupportedFileTypeError,
)

MAX_FILE_SIZE_BYTES = 20 * 1024 * 1024
MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_DOCX_COMPRESSION_RATIO = 50.0
MAX_DOCX_ENTRY_COUNT = 1000

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt"}


def validate_document(filename: str, content: bytes) -> str:
    extension = Path(filename).suffix.lower()

    if extension not in SUPPORTED_EXTENSIONS:
        raise UnsupportedFileTypeError(
            "Supported formats are PDF, DOCX, and TXT."
        )

    if not content:
        raise InvalidDocumentError("The uploaded file is empty.")

    if len(content) > MAX_FILE_SIZE_BYTES:
        raise FileTooLargeError("Maximum upload size is 20 MB.")

    if extension == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise InvalidDocumentError(
                "The file does not contain a valid PDF signature."
            )

    elif extension == ".docx":
        try:
            with ZipFile(BytesIO(content)) as archive:
                entries = archive.infolist()

                if len(entries) > MAX_DOCX_ENTRY_COUNT:
                    raise InvalidDocumentError(
                        "The DOCX archive exceeds the maximum allowed entry count."
                    )

                total_uncompressed = 0
                total_compressed = len(content)

                for entry in entries:
                    if entry.filename.startswith("/") or ".." in entry.filename:
                        raise InvalidDocumentError(
                            "The DOCX archive contains invalid entry paths."
                        )

                    total_uncompressed += entry.file_size
                    if total_uncompressed > MAX_DOCX_UNCOMPRESSED_BYTES:
                        raise InvalidDocumentError(
                            "The uncompressed DOCX content exceeds safety limits."
                        )

                if total_compressed > 0 and (total_uncompressed / total_compressed) > MAX_DOCX_COMPRESSION_RATIO:
                    raise InvalidDocumentError(
                        "The DOCX compression ratio exceeds allowable safety limits."
                    )

                names = set(archive.namelist())

                if (
                    "[Content_Types].xml" not in names
                    or "word/document.xml" not in names
                ):
                    raise InvalidDocumentError(
                        "The DOCX file structure is invalid."
                    )

        except BadZipFile as exc:
            raise InvalidDocumentError(
                "The DOCX file is not a valid ZIP document."
            ) from exc

    elif extension == ".txt":
        try:
            content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise InvalidDocumentError(
                "TXT files must use UTF-8 encoding."
            ) from exc

    return extension
