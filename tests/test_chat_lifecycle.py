from uuid import UUID, uuid4
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.routes import chat
from app.db.models import Conversation, Document, DocumentChunk, Message
from app.db.session import get_session_factory
from app.ingestion.storage import LocalFileStorage
from app.main import app
from app.services.generation.context_builder import ContextSource
from app.services.generation.generation_service import GeneratedAnswer
from app.services.ingestion_service import DocumentIngestionService
from tests.fakes import FakeEmbeddingProvider


def test_chat_lifecycle_multiturn_and_cross_tenant(tmp_path, monkeypatch, authenticated_client):
    client1, user1_id = authenticated_client
    factory = get_session_factory()

    # Ingest a real test document so real chunks exist in DB
    ingestion_service = DocumentIngestionService(
        storage=LocalFileStorage(tmp_path),
        embedding_provider=FakeEmbeddingProvider(),
    )
    with factory() as db:
        ingest_result = ingestion_service.ingest(
            filename="handbook.txt",
            content=b"All full-time employees receive 25 days of annual leave.",
            db=db,
            owner_id=user1_id,
        )
        real_chunk = db.scalar(
            select(DocumentChunk).where(
                DocumentChunk.document_version_id == UUID(ingest_result.version_id)
            )
        )
        assert real_chunk is not None
        chunk_id = str(real_chunk.id)

    passed_histories = []

    class MockRetrieval:
        def search_hybrid(self, db, owner_id, query, top_k):
            return [{
                "chunk_id": chunk_id,
                "document_title": "Employee Handbook",
                "version_number": 1,
                "page_number": 12,
                "chunk_index": 0,
                "content": "All full-time employees receive 25 days of annual leave.",
            }]

    class MockGeneration:
        def generate(self, question, retrieved_chunks, history=None):
            passed_histories.append(history)
            return GeneratedAnswer(
                answer=f"Answer to: {question}",
                abstained=False,
                citations=[
                    ContextSource(
                        chunk_id=retrieved_chunks[0]["chunk_id"],
                        document_title=retrieved_chunks[0]["document_title"],
                        version_number=1,
                        page_number=12,
                        chunk_index=0,
                        content=retrieved_chunks[0]["content"],
                    )
                ],
            )

    monkeypatch.setattr(chat, "retrieval_service", MockRetrieval())
    monkeypatch.setattr(chat, "generation_service", MockGeneration())

    # 1. Ask first question (creates new conversation)
    res1 = client1.post(
        "/chat/ask",
        json={"question": "How many days of leave do I get?"},
    )
    assert res1.status_code == 200
    data1 = res1.json()
    conv_id = data1["conversation_id"]
    assert data1["abstained"] is False
    assert len(data1["citations"]) == 1

    # In turn 1, history was empty
    assert passed_histories[0] == []

    # 2. Ask follow-up in the same conversation
    res2 = client1.post(
        "/chat/ask",
        json={
            "question": "Can I carry them over to next year?",
            "conversation_id": conv_id,
        },
    )
    assert res2.status_code == 200
    assert res2.json()["conversation_id"] == conv_id

    # In turn 2, history should contain turn 1 user + assistant messages
    assert len(passed_histories[1]) == 2
    assert passed_histories[1][0]["role"] == "user"
    assert "leave do I get" in passed_histories[1][0]["content"]
    assert passed_histories[1][1]["role"] == "assistant"

    # 3. List conversations
    conv_list = client1.get("/chat/conversations")
    assert conv_list.status_code == 200
    conversations = conv_list.json()
    assert any(c["id"] == conv_id for c in conversations)
    target = next(c for c in conversations if c["id"] == conv_id)
    assert target["message_count"] == 4  # 2 user + 2 assistant

    # 4. Get conversation details
    detail_res = client1.get(f"/chat/conversations/{conv_id}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert len(detail["messages"]) == 4
    # Check that assistant message includes citation snapshot
    assistant_msg = detail["messages"][1]
    assert assistant_msg["role"] == "assistant"
    assert len(assistant_msg["citations"]) == 1
    assert assistant_msg["citations"][0]["document_title"] == "Employee Handbook"
    assert assistant_msg["citations"][0]["page_number"] == 12

    # 5. Cross-tenant isolation check with user 2
    user2_email = f"chat-user2-{uuid4().hex}@example.test"
    reg2 = client1.post(
        "/auth/register",
        json={"email": user2_email, "password": "Secure-Password-123!"},
    )
    assert reg2.status_code == 201
    user2_token = reg2.json()["access_token"]

    with TestClient(app) as client2:
        client2.headers.update({"Authorization": f"Bearer {user2_token}"})

        # User 2 list should not see User 1's conversation
        u2_list = client2.get("/chat/conversations").json()
        assert all(c["id"] != conv_id for c in u2_list)

        # User 2 cannot get User 1's conversation
        assert client2.get(f"/chat/conversations/{conv_id}").status_code == 404

        # User 2 cannot post into User 1's conversation
        u2_post = client2.post(
            "/chat/ask",
            json={"question": "Unauthorized message", "conversation_id": conv_id},
        )
        assert u2_post.status_code == 404

        # User 2 cannot delete User 1's conversation
        assert client2.delete(f"/chat/conversations/{conv_id}").status_code == 404

    # 6. User 1 deletes the conversation
    del_res = client1.delete(f"/chat/conversations/{conv_id}")
    assert del_res.status_code == 200

    # Verify conversation and messages are gone
    with factory() as db:
        assert db.get(Conversation, UUID(conv_id)) is None
        remaining_msgs = db.scalars(
            select(Message).where(Message.conversation_id == UUID(conv_id))
        ).all()
        assert len(remaining_msgs) == 0
