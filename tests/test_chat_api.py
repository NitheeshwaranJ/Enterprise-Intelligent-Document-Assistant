
from sqlalchemy import delete, select

from app.api.routes import chat
from app.db.models import Conversation, Message
from app.db.session import get_session_factory


def test_chat_api_persists_question_and_abstention(
    monkeypatch,
    authenticated_client,
):
    client, user_id = authenticated_client

    class EmptyRetrieval:
        def search_hybrid(
            self,
            db,
            owner_id,
            query,
            top_k,
        ):
            assert owner_id == user_id
            return []

    monkeypatch.setattr(
        chat,
        "retrieval_service",
        EmptyRetrieval(),
    )

    response = client.post(
        "/chat/ask",
        json={
            "question": "What is the leave policy?",
        },
    )

    assert response.status_code == 200

    payload = response.json()

    assert payload["abstained"] is True
    assert payload["citations"] == []
    assert "couldn't find sufficient information" in (
        payload["answer"]
    )

    factory = get_session_factory()

    try:
        with factory() as db:
            conversation = db.get(
                Conversation,
                payload["conversation_id"],
            )

            assert conversation is not None
            assert conversation.user_id == user_id

            messages = db.scalars(
                select(Message)
                .where(
                    Message.conversation_id
                    == conversation.id
                )
                .order_by(Message.created_at)
            ).all()

            assert len(messages) == 2
            assert messages[0].role == "user"
            assert (
                messages[0].content
                == "What is the leave policy?"
            )
            assert messages[1].role == "assistant"
            assert messages[1].content == payload["answer"]

    finally:
        with factory.begin() as db:
            db.execute(
                delete(Conversation).where(
                    Conversation.id
                    == payload["conversation_id"]
                )
            )
