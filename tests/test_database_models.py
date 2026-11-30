from app.db.base import Base
from app.db import models


def test_all_ten_database_tables_are_registered():
    expected_tables = {
        "users",
        "documents",
        "document_versions",
        "document_chunks",
        "collections",
        "collection_documents",
        "conversations",
        "messages",
        "message_citations",
        "audit_logs",
    }

    assert set(Base.metadata.tables.keys()) == expected_tables


def test_chunk_embedding_dimension_is_384():
    embedding_type = models.DocumentChunk.__table__.c.embedding.type

    assert embedding_type.dim == 384


def test_document_version_number_is_unique_per_document():
    constraints = models.DocumentVersion.__table__.constraints

    assert any(
        constraint.name == "uq_document_version_number"
        for constraint in constraints
    )


def test_message_role_constraint_exists():
    constraints = models.Message.__table__.constraints

    assert any(
        constraint.name == "ck_message_role"
        for constraint in constraints
    )


def test_document_current_version_uses_composite_foreign_key():
    constraints = models.Document.__table__.foreign_key_constraints

    assert any(
        constraint.name == "fk_documents_current_version_same_document"
        for constraint in constraints
    )
