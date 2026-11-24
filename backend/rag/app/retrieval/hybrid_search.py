"""Small-corpus lexical/vector fusion using reciprocal-rank fusion."""

from collections import Counter, defaultdict
from typing import Any

from .query_rewriter import terms


def lexical_rank(question: str, documents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    query_terms = set(terms(question))
    ranked = []
    for document in documents:
        text = str(document.get("text") or "")
        token_counts = Counter(terms(text))
        if not token_counts:
            continue
        counts = {token: token_counts[token] for token in query_terms.intersection(token_counts)}
        if not counts:
            continue
        # Saturating term-frequency score with a mild length penalty.
        score = sum(1.0 + min(count - 1, 2) * 0.25 for count in counts.values())
        score /= max(1.0, sum(token_counts.values()) ** 0.25)
        ranked.append((score, document))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return [document for _, document in ranked]


def reciprocal_rank_fusion(
    *rankings: list[str],
    k: int = 60,
    weights: tuple[float, ...] | None = None,
) -> dict[str, float]:
    scores: dict[str, float] = defaultdict(float)
    for position, ranking in enumerate(rankings):
        weight = weights[position] if weights and position < len(weights) else 1.0
        for rank, identity in enumerate(ranking, start=1):
            scores[identity] += weight / (k + rank)
    return dict(scores)
