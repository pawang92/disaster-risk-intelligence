import asyncio
import json
from types import SimpleNamespace
import pytest

from backend.rag.app.disaster_rag import DisasterRag
from backend.rag.app.ingest import chunk_text, language_of, normalize_text


class FakeCollection:
    name = "disaster-guidance-local"

    def __init__(self):
        self.calls = []

    def count(self):
        return 2

    def query(self, **kwargs):
        self.calls.append(kwargs)
        return {
            "ids": [["chunk-1"]],
            "documents": [["Flood warning for Pune district."]],
            "metadatas": [[
                {
                    "document_id": "doc-1",
                    "source_key": "guide.pdf",
                    "page": 2,
                    "language": "en",
                }
            ]],
            "distances": [[0.18]],
        }


def make_settings(**overrides):
    values = {
        "embedding_provider": "local",
        "local_embedding_model": "intfloat/multilingual-e5-base",
        "chroma_collection": "disaster-guidance",
        "chroma_path": ".chroma-test",
        "retrieval_k": 6,
        "retrieval_fallback_k": 3,
        "min_retrieval_score": 0.20,
        "max_context_characters": 12000,
        "lexical_pool_size": 5000,
        "vector_rank_weight": 0.65,
        "lexical_rank_weight": 0.35,
        "reranker_enabled": False,
        "reranker_candidate_k": 18,
        "answer_provider": "ollama",
        "grok_api_key": "",
        "grok_base_url": "https://api.x.ai/v1",
        "grok_model": "grok-4.6",
        "grok_timeout_seconds": 30.0,
        "gemini_api_key": "",
        "gemini_model": "gemini-2.5-flash",
        "gemini_timeout_seconds": 30.0,
        "ollama_base_url": "http://127.0.0.1:11434",
        "ollama_model": "gemma3:4b",
        "ollama_timeout_seconds": 30.0,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_normalize_text():
    assert normalize_text("  Hello   world\n\n test  ") == (
        "Hello world\n\n test"
    )


def test_language_detection():
    assert language_of("Flood warning for Pune") == "en"
    assert language_of("पुणे जिल्ह्यात पूराचा इशारा") == "mr"


def test_chunk_text_respects_limit():
    text = "Sentence one. " * 250
    chunks = chunk_text(text, max_chars=300, overlap_chars=40)

    assert chunks
    assert all(len(chunk) <= 300 for chunk in chunks)


def test_retrieval_returns_chunks(monkeypatch):
    service = DisasterRag(make_settings())
    fake_collection = FakeCollection()

    monkeypatch.setattr(
        service,
        "chroma_collection",
        fake_collection,
        raising=False,
    )
    monkeypatch.setattr(
        service,
        "embed",
        lambda text, kind="query": [0.1, 0.2, 0.3],
    )

    chunks = service.retrieve(
        "What is the flood warning?",
        {"district": "Pune"},
    )

    assert len(chunks) == 1
    assert chunks[0].source_key == "guide.pdf"
    assert chunks[0].page == 2
    assert chunks[0].score == pytest.approx(0.82)


def test_retrieval_diagnostics(monkeypatch):
    service = DisasterRag(make_settings())
    fake_collection = FakeCollection()

    monkeypatch.setattr(
        service,
        "chroma_collection",
        fake_collection,
        raising=False,
    )
    monkeypatch.setattr(
        service,
        "embed",
        lambda text, kind="query": [0.1, 0.2, 0.3],
    )

    diagnostics = service.retrieval_diagnostics(
        "flood warning",
        {"district": "Pune"},
    )

    assert diagnostics["collection_count"] == 2
    assert diagnostics["strict_result_count"] == 1
    assert diagnostics["broad_result_count"] == 1


def test_build_context_skips_oversized_chunk_and_keeps_later_evidence():
    service = DisasterRag(make_settings(max_context_characters=180))
    chunks = [
        SimpleNamespace(
            source_key="large.pdf",
            page=1,
            score=0.9,
            text="A" * 500,
        ),
        SimpleNamespace(
            source_key="useful.pdf",
            page=7,
            score=0.8,
            text="Useful flood guidance.",
        ),
    ]

    context = service._build_context(chunks)

    assert "large.pdf" not in context
    assert "Useful flood guidance." in context
    assert len(context) <= 180


def test_build_context_empty_when_all_chunks_exceed_limit():
    service = DisasterRag(make_settings(max_context_characters=100))
    chunks = [
        SimpleNamespace(
            source_key="large.pdf",
            page=1,
            score=0.9,
            text="A" * 500,
        )
    ]

    assert service._build_context(chunks) == ""


def test_build_context_skips_empty_chunks():
    service = DisasterRag(make_settings(max_context_characters=500))
    chunks = [
        SimpleNamespace(
            source_key="empty.pdf",
            page=1,
            score=0.9,
            text="   ",
        ),
        SimpleNamespace(
            source_key="useful.pdf",
            page=7,
            score=0.8,
            text="Useful flood guidance.",
        ),
    ]

    context = service._build_context(chunks)

    assert "empty.pdf" not in context
    assert "Useful flood guidance." in context


def test_citation_validation_rejects_unretrieved_source():
    service = DisasterRag(make_settings())
    chunk = service._to_chunks(FakeCollection().query())[0]
    assert service.validate_citations("Evacuate [guide.pdf p.2]", [chunk])
    assert not service.validate_citations("Evacuate [other.pdf p.2]", [chunk])
    assert not service.validate_citations("Uncited claim", [chunk])


def test_hybrid_rank_fuses_vector_and_lexical_order():
    from backend.rag.app.retrieval.hybrid_search import reciprocal_rank_fusion

    scores = reciprocal_rank_fusion(["a", "b"], ["b", "a"], weights=(0.65, 0.35))
    assert scores["a"] > scores["b"]


def test_langgraph_workflow_validates_citations():
    from backend.rag.app.agents.rag_graph import build_rag_graph

    class Service:
        def retrieve(self, question, filters=None):
            return [DisasterRag(make_settings())._to_chunks(FakeCollection().query())[0]]

        async def answer(self, question, language, chunks):
            return "The guide contains a warning [guide.pdf p.2]."

        validate_citations = staticmethod(DisasterRag.validate_citations)

    result = asyncio.run(
        build_rag_graph(Service()).ainvoke({
            "question": "What does the guide say?",
            "language": "en",
            "filters": {},
        })
    )
    assert result["abstained"] is False
    assert result["answer"] == "The guide contains a warning [guide.pdf p.2]."
    assert result["chunks"][0].source_key == "guide.pdf"

    class HallucinatedSource(Service):
        async def answer(self, question, language, chunks):
            return "Follow this instruction [invented.pdf p.9]."

    rejected = __import__("asyncio").run(
        build_rag_graph(HallucinatedSource()).ainvoke({
            "question": "What does the guide say?",
            "language": "en",
            "filters": {},
        })
    )
    assert rejected["abstained"] is True
    assert rejected["answer"] == (
        "The available documents do not contain enough information to answer this question."
    )
    # Preserve retrieved evidence for diagnostics even when generation is rejected.
    assert len(rejected["chunks"]) == 1


def test_citation_returns_complete_excerpt():
    from backend.rag.app.disaster_rag import RetrievedChunk

    text = "Evidence sentence. " * 80
    citation = RetrievedChunk(
        text=text,
        document_id="doc-1",
        source_key="guide.pdf",
        page=4,
        score=0.9,
        language="en",
        chunk_id="chunk-4",
    ).citation()
    assert citation.excerpt == text
    assert citation.document_id == "doc-1"
    assert citation.chunk_id == "chunk-4"


def test_grounding_verifier_accepts_supported_json(monkeypatch):
    service = DisasterRag(make_settings())
    async def fake_provider(system_prompt, prompt):
        assert "Evidence JSON" in prompt
        return json.dumps({"supported": True, "claims": [{"claim": "Flood warning [guide.pdf p.2]", "supported": True, "supporting_chunk_ids": ["chunk-1"], "reason": "Directly supported."}], "reason": "Supported."})
    monkeypatch.setattr(service, "_answer_with_ollama", fake_provider)
    chunk = service._to_chunks(FakeCollection().query())[0]
    result = asyncio.run(service.verify_answer_grounding(
        "Flood warning [guide.pdf p.2]", [chunk]
    ))
    assert result["supported"] is True
    assert result["unsupported_claims"] == []


def test_grounding_verifier_reports_unsupported_claims(monkeypatch):
    service = DisasterRag(make_settings())
    async def fake_provider(system_prompt, prompt):
        return json.dumps({
            "supported": False,
            "claims": [{"claim": "The relief amount is ₹50,000. [guide.pdf p.2]", "supported": False, "supporting_chunk_ids": [], "reason": "No amount appears in the evidence."}],
            "reason": "No amount appears in the evidence.",
        })
    import json
    monkeypatch.setattr(service, "_answer_with_ollama", fake_provider)
    chunk = service._to_chunks(FakeCollection().query())[0]
    result = asyncio.run(service.verify_answer_grounding(
        "The relief amount is ₹50,000. [guide.pdf p.2]", [chunk]
    ))
    assert result["supported"] is False
    assert "₹50,000" in result["unsupported_claims"][0]


def test_grounding_verifier_rejects_supported_claim_with_wrong_chunk_id(monkeypatch):
    service = DisasterRag(make_settings())
    async def fake_provider(system_prompt, prompt):
        import json
        return json.dumps({"supported": True, "claims": [{"claim": "Flood warning [guide.pdf p.2]", "supported": True, "supporting_chunk_ids": ["invented-chunk"], "reason": "Incorrect evidence ID."}], "reason": "Incorrect mapping."})
    monkeypatch.setattr(service, "_answer_with_ollama", fake_provider)
    chunk = service._to_chunks(FakeCollection().query())[0]
    result = asyncio.run(service.verify_answer_grounding("Flood warning [guide.pdf p.2]", [chunk]))
    assert result["supported"] is False
    assert result["unsupported_claims"] == ["Flood warning [guide.pdf p.2]"]

def test_grounding_verifier_rejects_claim_cited_to_wrong_page(monkeypatch):
    service = DisasterRag(make_settings())
    async def fake_provider(system_prompt, prompt):
        import json
        return json.dumps({"supported": True, "claims": [{"claim": "Flood warning [guide.pdf p.9]", "supported": True, "supporting_chunk_ids": ["chunk-1"], "reason": "Wrong page."}], "reason": "Incorrect mapping."})
    monkeypatch.setattr(service, "_answer_with_ollama", fake_provider)
    chunk = service._to_chunks(FakeCollection().query())[0]
    result = asyncio.run(service.verify_answer_grounding("Flood warning [guide.pdf p.9]", [chunk]))
    assert result["supported"] is False

def test_grounding_verifier_requires_evidence_for_each_claim(monkeypatch):
    service = DisasterRag(make_settings())
    async def fake_provider(system_prompt, prompt):
        import json
        return json.dumps({"supported": True, "claims": [{"claim": "Flood warning [guide.pdf p.2]", "supported": True, "supporting_chunk_ids": ["chunk-1"], "reason": "Supported."}, {"claim": "Committee approval is mandatory.", "supported": True, "supporting_chunk_ids": [], "reason": "No evidence."}], "reason": "Second claim lacks evidence."})
    monkeypatch.setattr(service, "_answer_with_ollama", fake_provider)
    chunk = service._to_chunks(FakeCollection().query())[0]
    result = asyncio.run(service.verify_answer_grounding("Flood warning [guide.pdf p.2]. Committee approval is mandatory.", [chunk]))
    assert result["supported"] is False
    assert "Committee approval is mandatory." in result["unsupported_claims"]
def test_grounding_verifier_rejects_malformed_json(monkeypatch):
    service = DisasterRag(make_settings())
    async def fake_provider(system_prompt, prompt):
        return "This looks supported."
    monkeypatch.setattr(service, "_answer_with_ollama", fake_provider)
    chunk = service._to_chunks(FakeCollection().query())[0]
    with pytest.raises(RuntimeError, match="invalid JSON"):
        asyncio.run(service.verify_answer_grounding("Answer [guide.pdf p.2]", [chunk]))


def test_langgraph_abstains_when_grounding_fails():
    from backend.rag.app.agents.rag_graph import build_rag_graph

    class UnsupportedAnswer:
        def retrieve(self, question, filters=None):
            return [DisasterRag(make_settings())._to_chunks(FakeCollection().query())[0]]
        async def answer(self, question, language, chunks):
            return "The government pays ₹50,000 [guide.pdf p.2]."
        async def verify_answer_grounding(self, answer, chunks):
            return {
                "supported": False,
                "unsupported_claims": ["The government pays ₹50,000."],
                "claims": [{"claim": "The government pays ₹50,000. [guide.pdf p.2]", "supported": False, "supporting_chunk_ids": [], "reason": "Unsupported."}],
            }
        validate_citations = staticmethod(DisasterRag.validate_citations)

    result = asyncio.run(build_rag_graph(UnsupportedAnswer()).ainvoke({
        "question": "What is the compensation?",
        "language": "en",
        "filters": {},
    }))
    assert result["abstained"] is True
    assert result["citation_validation_status"] == "failed"
    assert "₹50,000" in result["unsupported_claims"][0]
