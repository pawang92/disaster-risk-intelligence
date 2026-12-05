"""LangGraph workflow for retrieval, grounded generation, and validation."""

from __future__ import annotations

import re
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from ..disaster_rag import DisasterRag, RetrievedChunk
from ..retrieval.langchain_retriever import DisasterRetriever
from ..observability.metrics import GENERATIONS, RETRIEVALS


class RagState(TypedDict, total=False):
    question: str
    language: str
    filters: dict[str, str]
    chunks: list[RetrievedChunk]
    answer: str
    abstained: bool
    error: str
    unsupported_claims: list[str]
    claim_validations: list[dict[str, Any]]
    citation_validation_status: str


ABSTENTION = "The available documents do not contain enough information to answer this question."


def build_rag_graph(service: DisasterRag):
    """Compile a small auditable graph; nodes remain dependency-injectable."""

    def retrieve(state: RagState) -> dict[str, Any]:
        try:
            documents = DisasterRetriever(
                service=service,
                filters=state.get("filters", {}),
            ).invoke(state["question"])
        except Exception:
            RETRIEVALS.labels(outcome="error").inc()
            raise
        chunks = [
            RetrievedChunk(
                text=document.page_content,
                document_id=str(document.metadata.get("document_id", "")),
                source_key=str(document.metadata.get("source_key", "")),
                page=int(document.metadata.get("page", 1)),
                score=float(document.metadata.get("score", 0.0)),
                language=str(document.metadata.get("language", "en")),
                chunk_id=str(document.metadata.get("chunk_id", "")),
            )
            for document in documents
        ]
        RETRIEVALS.labels(outcome="hit" if chunks else "miss").inc()
        return {"chunks": chunks, "abstained": not bool(chunks)}


    async def generate(state: RagState) -> dict[str, Any]:
        chunks = state.get("chunks", [])

        if not chunks:
            return {
                "answer": ABSTENTION,
                "abstained": True,
                "chunks": [],
            }

        provider = getattr(
            getattr(service, "settings", None),
            "answer_provider",
            "unknown",
        )

        try:
            answer = await service.answer(
                state["question"],
                state.get("language", "en"),
                chunks,
            )

            print("Generated answer:", repr(answer))

            if not isinstance(answer, str) or not answer.strip():
                raise RuntimeError(
                    "LLM returned an empty or invalid answer."
                )

        except Exception:
            GENERATIONS.labels(
                provider=provider,
                outcome="error",
            ).inc()
            raise

        if not service.validate_citations(answer, chunks):
            GENERATIONS.labels(provider=provider, outcome="citation_rejected").inc()
            return {
                "answer": ABSTENTION,
                "abstained": True,
                "chunks": chunks,
                "unsupported_claims": ["Answer contains missing or un-retrieved citations."],
                "citation_validation_status": "failed",
            }

        verifier = getattr(service, "verify_answer_grounding", None)
        validation_status = "not_configured"
        unsupported_claims: list[str] = []
        claim_validations: list[dict[str, Any]] = []
        if verifier is not None:
            try:
                audit = await verifier(answer, chunks)
                unsupported_claims = audit.get("unsupported_claims", [])
                claim_validations = audit.get("claims", [])
                validation_status = "passed" if audit.get("supported") and claim_validations and all(item.get("supported") for item in claim_validations) else "failed"
            except Exception:
                GENERATIONS.labels(provider=provider, outcome="verification_error").inc()
                return {
                    "answer": ABSTENTION,
                    "abstained": True,
                    "chunks": chunks,
                    "unsupported_claims": ["Grounding verification could not be completed."],
                    "claim_validations": [],
                    "citation_validation_status": "verification_error",
                }

            if validation_status != "passed":
                GENERATIONS.labels(provider=provider, outcome="grounding_rejected").inc()
                return {
                    "answer": ABSTENTION,
                    "abstained": True,
                    "chunks": chunks,
                    "unsupported_claims": unsupported_claims or ["One or more claims were not supported by retrieved evidence."],
                    "claim_validations": claim_validations,
                    "citation_validation_status": "failed",
                }

        GENERATIONS.labels(provider=provider, outcome="success").inc()

        result = {
            "answer": answer.strip(),
            "abstained": False,
            "chunks": chunks,
            "unsupported_claims": unsupported_claims,
            "claim_validations": claim_validations,
            "citation_validation_status": validation_status,
        }
        if not result["answer"]:
            raise RuntimeError("Generation node produced an empty answer.")
        return result

    graph = StateGraph(RagState)
    graph.add_node("retrieve", retrieve)
    graph.add_node("generate_and_validate", generate)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "generate_and_validate")
    graph.add_edge("generate_and_validate", END)
    return graph.compile()

def cited_pages(answer: str) -> set[tuple[str, int]]:
    """Extract document citations in supported formats."""
    pattern = (
        r"(?:\[|【)"
        r"\s*"
        r"(.+?)"
        r"\s+p\.(\d+)"
        r"\s*(?:\]|】)"
    )
    citations = set()
    for source, page in re.findall(pattern, answer):
        source = source.strip()
        # Remove optional descriptive prefix.
        source = re.sub(
            r"^Document:\s*",
            "",
            source,
            flags=re.IGNORECASE,
        )
        citations.add((source, int(page)))
    return citations
