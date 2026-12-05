from functools import lru_cache
import logging
import json
import httpx
import time
import uuid
from hashlib import sha256

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from redis.asyncio import Redis as AsyncRedis

from .agents.rag_graph import build_rag_graph, cited_pages
from .api.routes.documents import router as documents_router
from .caching.redis_cache import cache_key, get_cache
from .disaster_rag import DisasterRag
from .config import get_settings
from .ingest import language_of
from .schema import (
    AskRequest,
    AskResponse,
    HealthResponse,
    RetrievalTestRequest,
    RetrievalTestResponse,
)
from .security import Principal, parse_api_keys, require_role
from .storage import store
from .observability.metrics import HTTP_LATENCY, HTTP_REQUESTS, metrics_payload

app = FastAPI(
    title="Disaster Risk Intelligence RAG",
    version="0.2.0",
)
app.include_router(documents_router)

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def rag() -> DisasterRag:
    return DisasterRag(get_settings())


@lru_cache(maxsize=1)
def rag_graph():
    return build_rag_graph(rag())


@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    request.state.request_id = request_id
    settings = get_settings()
    if settings.rate_limit_enabled and request.url.path not in {"/live", "/health", "/ready", "/metrics"}:
        authorization = request.headers.get("authorization", "")
        client_key = sha256((authorization or (request.client.host if request.client else "unknown")).encode()).hexdigest()
        bucket = int(time.time() // 60)
        redis = AsyncRedis.from_url(settings.redis_url, socket_timeout=0.5)
        try:
            key = f"rag:rate:{bucket}:{client_key}"
            count = await redis.incr(key)
            if count == 1:
                await redis.expire(key, 120)
            if count > settings.rate_limit_requests_per_minute:
                return Response(status_code=429, content="Rate limit exceeded", headers={"Retry-After": str(60 - int(time.time()) % 60), "X-Request-ID": request_id})
        except Exception:
            logger.error("Rate limit store unavailable")
            return Response(status_code=503, content="Rate limit service unavailable", headers={"X-Request-ID": request_id})
        finally:
            await redis.aclose()
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    route = getattr(request.scope.get("route"), "path", "unmatched")
    HTTP_LATENCY.labels(route=route, method=request.method).observe(time.perf_counter() - started)
    HTTP_REQUESTS.labels(route=route, method=request.method, status=str(response.status_code)).inc()
    return response


@app.on_event("startup")
def validate_security_configuration() -> None:
    settings = get_settings()
    if settings.auth_required and not parse_api_keys():
        raise RuntimeError("AUTH_REQUIRED=true but no valid RAG_API_KEYS were configured.")
    store.initialize()
    expired = store.purge_expired_conversations()
    if expired:
        logger.info("Expired conversation records removed", extra={"count": expired})
    if settings.auth_required and settings.database_url.startswith("sqlite:"):
        logger.warning("AUTH_REQUIRED is enabled with SQLite; use PostgreSQL for multi-replica production.")


@app.get("/live", tags=["system"])
def live() -> dict[str, str]:
    return {"status": "alive"}


@app.get("/metrics", include_in_schema=False)
def prometheus_metrics():
    if not get_settings().metrics_enabled:
        raise HTTPException(status_code=404, detail="Not found")
    body, media_type = metrics_payload()
    return Response(content=body, media_type=media_type)


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    settings = get_settings()
    checks: dict[str, str] = {"vector_store": "unavailable"}
    collection_name = None
    collection_count = None
    try:
        collection = rag().chroma_collection
        collection_name = collection.name
        collection_count = collection.count()
        checks["vector_store"] = "healthy"
    except Exception:
        logger.error("RAG vector-store readiness check failed")
    try:
        checks["metadata_store"] = "healthy" if store.check_schema() else "schema_missing"
    except Exception:
        logger.error("RAG metadata-store health check failed")
        checks["metadata_store"] = "unavailable"
    provider = settings.answer_provider
    provider_status = "invalid"
    if provider == "ollama":
        try:
            response = httpx.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags", timeout=2.0)
            response.raise_for_status()
            names = {item.get("name", "") for item in response.json().get("models", [])}
            provider_status = "healthy" if any(name.split(":")[0] == settings.ollama_model.split(":")[0] for name in names) else "model_missing"
        except Exception:
            provider_status = "unavailable"
    elif provider == "grok":
        provider_status = "configured" if settings.grok_api_key else "credentials_missing"
    elif provider == "gemini":
        provider_status = "configured" if settings.gemini_api_key else "credentials_missing"
    elif provider == "bedrock":
        provider_status = "credential_chain_unchecked"
    checks["answer_provider"] = provider_status
    ready = (
        checks["vector_store"] == "healthy"
        and checks["metadata_store"] == "healthy"
        and provider_status in {"healthy", "configured", "credential_chain_unchecked"}
    )
    return HealthResponse(
        status="ok" if ready else "degraded",
        ready=ready,
        store="chroma",
        collection=collection_name,
        collection_count=collection_count,
        embedding_provider=settings.embedding_provider,
        answer_provider=settings.answer_provider,
        checks=checks,
    )


@app.get("/ready", response_model=HealthResponse, tags=["system"])
def ready() -> HealthResponse:
    result = health()
    if not result.ready:
        raise HTTPException(status_code=503, detail=result.model_dump())
    return result


@app.post("/v1/retrieval-test", response_model=RetrievalTestResponse)
def retrieval_test(payload: RetrievalTestRequest, _principal: Principal = Depends(require_role("admin"))) -> RetrievalTestResponse:
    settings = get_settings()
    if not settings.debug:
        raise HTTPException(
            status_code=404,
            detail="Not found",
        )

    filters = {
        key: value
        for key, value in {
            "district": payload.district,
            "disaster_type": payload.disaster_type,
            "owner": _principal.subject if settings.auth_required else None,
        }.items()
        if value and value.strip()
    }

    try:
        diagnostics = rag().retrieval_diagnostics(
            payload.question,
            filters or None,
        )
        return RetrievalTestResponse(
            diagnostics=diagnostics,
        )
    except Exception as exc:
        logger.error("Retrieval diagnostics failed", extra={"error_type": type(exc).__name__})
        detail = f"Retrieval diagnostics unavailable ({type(exc).__name__})" if settings.debug else "Retrieval diagnostics unavailable"
        raise HTTPException(
            status_code=503,
            detail=detail,
        ) from exc


@app.post("/v1/ask", response_model=AskResponse)
async def ask(payload: AskRequest, request: Request, principal: Principal = Depends(require_role("reader"))) -> AskResponse:
    filters = {
        key: value
        for key, value in {
            "district": payload.district,
            "disaster_type": payload.disaster_type,
            "owner": principal.subject if get_settings().auth_required else None,
        }.items()
        if value and value.strip()
    }

    try:
        language = (
            language_of(payload.question)
            if payload.language == "auto"
            else payload.language
        )
        settings = get_settings()
        key = f"{cache_key(subject=principal.subject, question=payload.question, language=language, filters=filters)}:claim-audit-v2"
        cached = None
        redis_cache = None
        if settings.cache_enabled:
            try:
                redis_cache = get_cache()
                raw = redis_cache.get(key)
                cached = json.loads(raw) if raw else None
            except Exception:
                logger.warning("RAG response cache unavailable")
                cached = None

        if cached:
            print("========== CACHE HIT ==========")
            print("Cached answer:", repr(cached.get("answer")))
            print("Cached citations:", cached.get("citations"))
            print("===============================")
            answer = cached["answer"]
            citations = cached["citations"]
            abstained = bool(cached["abstained"])
            retrieval_count = int(cached["retrieval_count"])
            unsupported_claims = cached.get("unsupported_claims", [])
            claim_validations = cached.get("claim_validations", [])
            citation_validation_status = cached.get("citation_validation_status", "not_configured")
        else:
            state = await rag_graph().ainvoke({
                "question": payload.question,
                "language": language,
                "filters": filters,
            })
            print("\n========== LANGGRAPH RESPONSE ==========")
            print("Answer:", repr(state.get("answer")))
            print("Abstained:", state.get("abstained"))
            print("Chunks:", len(state.get("chunks", [])))
            print("========================================\n")
            answer = state.get("answer", "")
            chunks = state.get("chunks", [])
            cited = cited_pages(answer)
            citations = [
                chunk.citation().model_dump()
                for chunk in chunks
                if (chunk.source_key, chunk.page) in cited
            ]
            abstained = bool(state.get("abstained", False))
            retrieval_count = len(chunks)
            unsupported_claims = state.get("unsupported_claims", [])
            claim_validations = state.get("claim_validations", [])
            citation_validation_status = state.get("citation_validation_status", "not_configured")
            if settings.cache_enabled and redis_cache is not None:
                try:
                    redis_cache.setex(key, settings.response_cache_ttl_seconds, json.dumps({
                        "answer": answer,
                        "citations": citations,
                        "abstained": abstained,
                        "retrieval_count": retrieval_count,
                        "unsupported_claims": unsupported_claims,
                        "claim_validations": claim_validations,
                        "citation_validation_status": citation_validation_status,
                    }))
                except Exception:
                    logger.warning("RAG response cache write failed")
        citations = [citation.model_dump() if hasattr(citation, "model_dump") else citation for citation in citations]
        conversation_id = store.save_exchange(
            payload.conversation_id,
            payload.question,
            answer,
            citations,
            owner=principal.subject,
        )

        logger.info(
            "RAG answer prepared",
            extra={
                "request_id": request.state.request_id,
                "answer_length": len(answer or ""),
                "citation_count": len(citations),
                "abstained": abstained,
                "retrieval_count": retrieval_count,
            },
        )
        if not isinstance(answer, str) or not answer.strip():
            raise RuntimeError(
                "RAG workflow completed without a non-empty answer."
            )

        return AskResponse(
            answer=answer,
            language=language,
            citations=citations,
            abstained=abstained,
            conversation_id=conversation_id,
            request_id=request.state.request_id,
            index_version=settings.index_version,
            embedding_model=settings.local_embedding_model if settings.embedding_provider == "local" else settings.bedrock_embedding_model_id,
            answer_provider=settings.answer_provider,
            answer_model=(
                settings.ollama_model if settings.answer_provider == "ollama"
                else settings.grok_model if settings.answer_provider == "grok"
                else settings.gemini_model if settings.answer_provider == "gemini"
                else settings.bedrock_chat_model_id
            ),
            retrieval_count=retrieval_count,
            unsupported_claims=unsupported_claims,
            claim_validations=claim_validations,
            citation_validation_status=citation_validation_status,
            retrieval_parameters={
                "k": settings.retrieval_k,
                "minimum_similarity": settings.min_retrieval_score,
                "vector_rank_weight": settings.vector_rank_weight,
                "lexical_rank_weight": settings.lexical_rank_weight,
                "reranker_enabled": settings.reranker_enabled,
            },
        )

    except HTTPException:
        raise
    except PermissionError as exc:
        raise HTTPException(status_code=404, detail="Conversation not found") from exc
    except Exception as exc:
        logger.exception("RAG request failed", extra={"request_id": getattr(request.state, "request_id", None), "error_type": type(exc).__name__})
        settings = get_settings()
        detail = f"RAG service is temporarily unavailable ({type(exc).__name__})" if settings.debug else "RAG service is temporarily unavailable"
        raise HTTPException(
            status_code=503,
            detail=detail,
        ) from exc


@app.get("/v1/conversations/{conversation_id}", tags=["conversations"])
def get_conversation(conversation_id: str, principal: Principal = Depends(require_role("reader"))) -> dict:
    conversation = store.get_conversation(conversation_id, principal.subject)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


@app.delete("/v1/conversations/{conversation_id}", status_code=204, tags=["conversations"])
def delete_conversation(conversation_id: str, principal: Principal = Depends(require_role("reader"))) -> None:
    if not store.delete_conversation(conversation_id, principal.subject):
        raise HTTPException(status_code=404, detail="Conversation not found")
