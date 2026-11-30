from app.services.generation.context_builder import ContextBuilder


def test_context_never_exceeds_serialized_character_limit():
    builder = ContextBuilder(max_context_chars=1200, max_chunk_chars=1000)
    chunks = [
        {"chunk_id": f"id-{i}", "document_title": "Policy \"quoted\"", "version_number": 1,
         "page_number": i + 1, "chunk_index": i, "content": ('Text\\\n"' * 300)}
        for i in range(5)
    ]
    result = builder.build(chunks)
    assert len(result.text) <= 1200
    assert result.sources
    assert all(source.chunk_id for source in result.sources)
