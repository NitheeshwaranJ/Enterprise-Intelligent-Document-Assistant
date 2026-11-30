
class IngestionError(Exception):
    """Base exception for document ingestion."""


class UnsupportedFileTypeError(IngestionError):
    pass


class FileTooLargeError(IngestionError):
    pass


class InvalidDocumentError(IngestionError):
    pass


class EmptyDocumentError(IngestionError):
    pass


class EmbeddingGenerationError(IngestionError):
    pass


class DuplicateDocumentError(IngestionError):
    def __init__(self, existing_document_id: str):
        self.existing_document_id = existing_document_id

        super().__init__(
            "Identical document content already exists."
        )


class DocumentNotFoundError(IngestionError):
    pass
