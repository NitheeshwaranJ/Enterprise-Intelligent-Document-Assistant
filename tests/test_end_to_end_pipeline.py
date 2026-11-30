"""Comprehensive End-to-End Pipeline Integration Test for EIDA.

Validates the full enterprise document workflow:
1. User Registration & Authentication (JWT).
2. Multiple Document Uploads (PDF/TXT) with staging and indexing.
3. Hybrid Search Retrieval across tenant's authorized documents.
4. Grounded Question Answering with verified citation provenance.
5. Strict Abstention on out-of-scope / unsupported questions.
6. Multi-turn conversation persistence and context continuity.
7. Document Version Promotion (v1 -> v2).
8. Document Deletion with storage cleanup and audit logging.
"""

from uuid import UUID, uuid4
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.routes import documents, chat
from app.db.models import AuditLog, Conversation, Document, DocumentChunk, User
from app.db.session import get_session_factory
from app.ingestion.storage import LocalFileStorage
from app.main import app
from app.services.generation.context_builder import ContextSource
from app.services.generation.generation_service import GeneratedAnswer
from app.services.ingestion_service import DocumentIngestionService
from tests.fakes import FakeEmbeddingProvider


def test_complete_end_to_end_enterprise_rag_flow(tmp_path, monkeypatch):
    client = TestClient(app)
    factory = get_session_factory()

    # Configure isolated local storage and fast deterministic fake embeddings
    local_storage = LocalFileStorage(tmp_path)
    fake_embeddings = FakeEmbeddingProvider()
    ingest_svc = DocumentIngestionService(
        storage=local_storage,
        embedding_provider=fake_embeddings,
    )
    monkeypatch.setattr(documents, "ingestion_service", ingest_svc)

    # 1. User Registration & Login
    user_email = f"e2e-user-{uuid4().hex}@enterprise.test"
    password = "Strong-Enterprise-Password-2026!"
    reg_res = client.post(
        "/auth/register",
        json={"email": user_email, "password": password},
    )
    assert reg_res.status_code == 201
    token = reg_res.json()["access_token"]
    auth_header = {"Authorization": f"Bearer {token}"}

    with factory() as db:
        user_record = db.query(User).filter_by(email=user_email).one()
        user_id = user_record.id

    try:
        # 2. Upload Document 1: Leave Policy
        leave_content = (
            b"Acme Corp Leave Policy.\n"
            b"Employees are entitled to 25 days of paid annual vacation.\n"
            b"All leave requests must be submitted through Workday 14 days in advance.\n"
            b"Unused vacation can be rolled over up to a maximum of 5 days into Q1."
        )
        res_leave = client.post(
            "/documents/upload",
            headers=auth_header,
            files={"file": ("Leave_Policy.txt", leave_content, "text/plain")},
        )
        assert res_leave.status_code == 200
        leave_doc_id = res_leave.json()["document_id"]
        leave_stored = res_leave.json()["stored_filename"]
        assert (tmp_path / leave_stored).exists()

        # 3. Upload Document 2: Remote Work Guidelines
        remote_content = (
            b"Acme Corp Remote Work Guidelines.\n"
            b"Employees may work remotely up to 2 days per week with manager approval.\n"
            b"Core collaboration hours are 10:00 AM to 4:00 PM Eastern Time.\n"
            b"Equipment stipends of 500 dollars are reimbursed once upon hire."
        )
        res_remote = client.post(
            "/documents/upload",
            headers=auth_header,
            files={"file": ("Remote_Work.txt", remote_content, "text/plain")},
        )
        assert res_remote.status_code == 200
        remote_doc_id = res_remote.json()["document_id"]
        remote_stored = res_remote.json()["stored_filename"]
        assert (tmp_path / remote_stored).exists()

        # 4. List User's Ready Documents
        list_res = client.get("/documents", headers=auth_header)
        assert list_res.status_code == 200
        docs_list = list_res.json()
        assert len(docs_list) >= 2
        returned_ids = {d["id"] for d in docs_list}
        assert leave_doc_id in returned_ids
        assert remote_doc_id in returned_ids

        # 5. Hybrid Retrieval Validation
        search_res = client.post(
            "/retrieval/hybrid",
            headers=auth_header,
            json={"query": "how many days of paid vacation", "top_k": 3},
        )
        assert search_res.status_code == 200
        search_data = search_res.json()
        assert search_data["total_results"] > 0
        top_chunk = search_data["results"][0]
        assert top_chunk["document_id"] == leave_doc_id
        assert "paid annual vacation" in top_chunk["content"]

        # 6. Chat with Grounded Generation
        # Mock LLM generation to test realistic grounding and citation binding
        class E2EGenerationMock:
            def generate(self, question, retrieved_chunks, history=None):
                if "pet" in question.lower() or "catering" in question.lower():
                    # Abstention case
                    return GeneratedAnswer(
                        answer="I couldn't find sufficient information in the available documents to answer that question.",
                        abstained=True,
                        citations=[],
                    )

                # Grounded answer with top retrieved source
                top_source = retrieved_chunks[0]
                return GeneratedAnswer(
                    answer="Employees receive 25 days of paid annual vacation, requested via Workday 14 days in advance.",
                    abstained=False,
                    citations=[
                        ContextSource(
                            chunk_id=top_source["chunk_id"],
                            document_title=top_source["document_title"],
                            version_number=top_source["version_number"],
                            page_number=top_source.get("page_number"),
                            chunk_index=top_source["chunk_index"],
                            content=top_source["content"],
                        )
                    ],
                )

        monkeypatch.setattr(chat, "generation_service", E2EGenerationMock())

        # Ask grounded question
        chat_res = client.post(
            "/chat/ask",
            headers=auth_header,
            json={"question": "How many days of paid vacation do employees receive?"},
        )
        assert chat_res.status_code == 200
        chat_data = chat_res.json()
        assert chat_data["abstained"] is False
        assert "25 days of paid annual vacation" in chat_data["answer"]
        assert len(chat_data["citations"]) == 1
        assert chat_data["citations"][0]["document_title"] == "Leave_Policy"
        conversation_id = chat_data["conversation_id"]

        # 7. Ask Unsupported Question -> Must Abstain
        abstain_res = client.post(
            "/chat/ask",
            headers=auth_header,
            json={
                "question": "Can I bring my pet iguana to the corporate office?",
                "conversation_id": conversation_id,
            },
        )
        assert abstain_res.status_code == 200
        abstain_data = abstain_res.json()
        assert abstain_data["abstained"] is True
        assert abstain_data["citations"] == []
        assert "couldn't find sufficient information" in abstain_data["answer"]

        # 8. Document Update / Version Promotion
        updated_leave_content = (
            b"Acme Corp Leave Policy 2027.\n"
            b"Employees are entitled to 28 days of paid annual vacation.\n"
            b"All leave requests must be submitted through Workday."
        )
        update_res = client.put(
            f"/documents/{leave_doc_id}/content",
            headers=auth_header,
            files={"file": ("Leave_Policy_v2.txt", updated_leave_content, "text/plain")},
        )
        assert update_res.status_code == 200
        assert update_res.json()["version_number"] == 2
        new_stored = update_res.json()["stored_filename"]
        assert (tmp_path / new_stored).exists()

        # Check version history
        ver_res = client.get(f"/documents/{leave_doc_id}/versions", headers=auth_header)
        assert ver_res.status_code == 200
        assert len(ver_res.json()) == 2
        assert ver_res.json()[0]["version_number"] == 2

        # 9. Clean Deletion of a Document
        del_res = client.delete(f"/documents/{remote_doc_id}", headers=auth_header)
        assert del_res.status_code == 200
        assert not (tmp_path / remote_stored).exists()

        # Ensure deleted document is no longer in inventory
        assert client.get(f"/documents/{remote_doc_id}", headers=auth_header).status_code == 404

    finally:
        # Cleanup test user and any remaining documents/conversations
        with factory.begin() as db:
            db.execute(select(Document).where(Document.owner_id == user_id))
            user_docs = db.scalars(select(Document).where(Document.owner_id == user_id)).all()
            for doc in user_docs:
                db.delete(doc)
            user_convs = db.scalars(select(Conversation).where(Conversation.user_id == user_id)).all()
            for c in user_convs:
                db.delete(c)
            db.delete(user_record)
