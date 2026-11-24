"""Best-effort Redis response cache with tenant-scoped keys and TTLs."""

import hashlib
import json
from functools import lru_cache

from redis import Redis

from ..config import get_settings


def cache_key(*, subject: str, question: str, language: str, filters: dict[str, str]) -> str:
    settings = get_settings()
    material = json.dumps({
        "subject": subject,
        "question": " ".join(question.casefold().split()),
        "language": language,
        "filters": filters,
        "index_version": settings.index_version,
        "answer_provider": settings.answer_provider,
    }, sort_keys=True, ensure_ascii=False)
    return "rag:answer:" + hashlib.sha256(material.encode("utf-8")).hexdigest()


@lru_cache(maxsize=1)
def get_cache() -> Redis:
    return Redis.from_url(get_settings().redis_url, decode_responses=True, socket_timeout=0.5)
