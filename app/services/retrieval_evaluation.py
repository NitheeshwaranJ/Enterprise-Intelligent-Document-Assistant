
def evaluate_retrieval(
    retrieved_chunk_ids: list[str],
    relevant_chunk_ids: list[str],
    k: int = 5,
) -> dict:
    """
    Calculate Precision@K, Recall@K and Reciprocal Rank.

    Duplicate retrieved chunk IDs are removed while preserving their
    original order. Only the first K unique results are evaluated.

    Precision@K uses K as its denominator, even when fewer than K
    unique results are available.
    """
    if not 1 <= k <= 100:
        raise ValueError("k must be between 1 and 100.")

    relevant = set(relevant_chunk_ids)

    if not relevant:
        raise ValueError(
            "At least one relevant chunk ID is required."
        )

    # Preserve ranking order while removing duplicate chunk IDs.
    unique_retrieved = list(dict.fromkeys(retrieved_chunk_ids))

    retrieved = unique_retrieved[:k]

    relevant_retrieved = [
        chunk_id
        for chunk_id in retrieved
        if chunk_id in relevant
    ]

    precision = len(relevant_retrieved) / k

    recall = len(relevant_retrieved) / len(relevant)

    reciprocal_rank = 0.0

    for rank, chunk_id in enumerate(retrieved, start=1):
        if chunk_id in relevant:
            reciprocal_rank = 1.0 / rank
            break

    return {
        "k": k,
        "retrieved_count": len(retrieved),
        "relevant_count": len(relevant),
        "relevant_retrieved_count": len(relevant_retrieved),
        "precision_at_k": round(precision, 6),
        "recall_at_k": round(recall, 6),
        "mrr": round(reciprocal_rank, 6),
    }
