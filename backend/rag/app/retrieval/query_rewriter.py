"""Conservative, deterministic query normalization for retrieval."""

import re


def rewrite_query(question: str) -> str:
    """Normalize punctuation/spacing while preserving all user-supplied terms.

    This deliberately avoids generative query expansion: names, places, dates,
    and hazard terms should not be silently invented by an LLM.
    """
    return " ".join(re.sub(r"[\t\r\n]+", " ", question).split())


def terms(text: str) -> list[str]:
    return [term.casefold() for term in re.findall(r"[\w\u0900-\u097F]+", text) if len(term) > 1]
