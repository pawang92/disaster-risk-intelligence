# RAG baseline audit and implementation record

## Baseline audit

The existing service was a single FastAPI module backed by a local Chroma collection. It could ingest PDFs from a CLI, extract page text, optionally invoke OCR, create multilingual E5 embeddings, filter metadata, call Ollama/Grok/Gemini, and return page citations. The public contract was `POST /v1/ask` with `answer`, `language`, and `citations`; `/health` returned a collection count. There was no durable conversation store, document API, authentication boundary, job tracking, offline evaluation harness, or operational rate limiting.

The audit found and fixed these correctness risks:

- A metadata-query error or empty filtered result fell back to an unfiltered search. That could return evidence from a different district. Search now keeps filters strict.
- Provider failures silently fell through to other providers, potentially sending private excerpts to a provider the operator had not selected. Generation now calls only the configured provider.
- The Bedrock adapter was missing its runtime client and was absent from the answer-provider map.
- Answers could cite sources that were never retrieved. The graph now rejects missing or unknown page citations and returns a grounded abstention.
- Health checked only that Chroma opened. Readiness now also checks metadata persistence and provider availability/configuration; `/live` stays lightweight.
- Existing RAG tests failed collection from the repository root because of import paths. They now collect from that invocation.

## API contracts

### `POST /v1/ask`

Request: `question` (3–4000 characters), `language` (`auto`, `en`, `mr`), optional `district`, `disaster_type`, and `conversation_id`.

Response retains the existing `answer`, `language`, and `citations` fields and adds `abstained`, `conversation_id`, `request_id`, `index_version`, embedding and answer models, retrieval count, and retrieval parameters. Citations include `document_id`, `source_key`, `page`, excerpt, similarity/rank score, and chunk ID. The response remains compatible with the dashboard’s current use of the original fields.

### Other routes

- `GET /live`: process liveness.
- `GET /health`: readiness details without loading the embedding model.
- `GET /ready`: readiness response or HTTP 503.
- `GET /metrics`: low-cardinality Prometheus metrics; disabled by configuration if desired.
- `GET/DELETE /v1/conversations/{id}`: owner-scoped conversation history and deletion.
- `POST/GET/DELETE /v1/documents`, `GET /v1/documents/jobs/{id}`, and `POST /v1/documents/{id}/reprocess`: document ingestion and lifecycle API.
- `POST /v1/retrieval-test`: admin-only diagnostics, hidden unless `DEBUG=true`.

## Phase status

| Phase | Implemented in this repository | Remaining production work |
|---|---|---|
| 0. Audit and baseline | This audit, compatible API contract, reviewed question set based on the local Mumbai Suburban plan, runnable citation/abstention evaluation script | Run against a freshly ingested corpus and retain a signed baseline artifact before model/index changes |
| 1. Core RAG | LangChain retriever + LangGraph retrieval/generation/validation graph, structured response, explicit abstention, strict citations, prompt injection boundary | A claim-level entailment verifier and human review workflow for high-impact recommendations |
| 2. Advanced retrieval | Conservative query normalization, metadata filters, vector/lexical reciprocal-rank fusion, rank deduplication, optional multilingual cross-encoder, context budget | True context compression; lexical scan is bounded to 5,000 records and is suitable only for modest local collections |
| 3. PostgreSQL | SQLAlchemy metadata for conversations, messages, documents, jobs; Alembic baseline migration; owner checks; conversation retention | Configure managed PostgreSQL, backups, restore drills, and migration execution as a one-shot deployment job before scaling replicas |
| 4. Document management | PDF upload validation/size and page limits, metadata, ingestion status, local background processing, optional Redis/RQ queue, OCR opt-in, reprocess and deletion, dashboard upload/list/status UI through the backend | Malware scanning, object storage, OCR sandboxing, and OIDC authorization at the application gateway before enabling the admin proxy |
| 5. Performance/cost | Local embedding batches, context/output limits, opt-in Redis exact-query cache, opt-in Redis rate limits, explicit provider selection and no hidden provider fallback | True token streaming, semantic cache, load-tested model routing, and measured cost accounting |
| 6. Evaluation/observability | Reviewed JSONL baseline, citation recall/MRR/abstention evaluation, request IDs, Prometheus counters/histograms, structured non-content logs | Add RAGAS faithfulness/context metrics to the CI gate, OpenTelemetry exporter/collector, trace dashboards, and an operator UI |
| 7. Production readiness | Role-separated API keys, per-key subject isolation, admin-only ingestion, upload limits, safe error responses, Docker worker and PostgreSQL wiring | OIDC/JWT through a trusted gateway, key rotation/secrets manager, malware scanning, backup and restore, security review, deployment canary/rollback, and cloud-specific policies |

## Local setup

See [backend/rag/SETUP.md](../backend/rag/SETUP.md). Run unit checks from the repository root with `python -m pytest backend/rag/app/test -q`. After ingesting the local guidance PDFs, run `python backend/rag/evaluation/evaluate.py` against the RAG API to capture Recall@citations, MRR, and abstention accuracy.

The API is production-oriented, but it is not safe to expose directly to the public internet. Use the authenticated API gateway and complete the remaining deployment controls in the table before handling operational emergency guidance.
