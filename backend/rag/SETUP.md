# Disaster guidance RAG

The RAG API is a separate service from the geospatial backend. Local development uses Chroma, multilingual E5 embeddings, and Ollama. PostgreSQL, Redis, and an RQ worker are available for the Compose/deployment profile.

## Local install

From PowerShell:

```powershell
Set-Location D:\python_projects\disaster-risk-intelligence\backend\rag
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
Copy-Item .env.example .env.local
```

Install Ollama and download the answer model:

```powershell
ollama pull gemma3:4b
```

The embedding model can be downloaded/warmed before the first request:

```powershell
python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('intfloat/multilingual-e5-base')"
```

Keep `.env.local`, `.chroma`, `.uploads`, model caches, and secrets out of Git. `LOCAL_EMBEDDING_FILES_ONLY=true` is appropriate after the model is cached. The RAG configuration loader resolves `.env.local` relative to `backend/rag`, regardless of the launch directory.

## Ingest source documents

Text PDFs can be checked before indexing:

```powershell
python -m app.ingest "D:\path\to\flood-guidance.pdf" --district "Mumbai Suburban" --disaster-type flood --dry-run
```

Review the extracted chunk count, then omit `--dry-run` to index. For scanned PDFs, add `--ocr` after installing Tesseract with English and Marathi language data plus Poppler. The dashboard upload form can also request OCR; OCR runs in the ingestion task and may take longer.

The local Mumbai Suburban disaster management plan used by the baseline evaluation is in the repository's `data/` folder. Re-ingest it with the same metadata before evaluating. Filters are strict; a district filter will never silently return evidence from another district.

## Run the services

Keep the three services in separate terminals:

```powershell
# Terminal 1: from backend/rag
.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --host 127.0.0.1 --port 8080
```

```powershell
# Terminal 2: from repository root, use the risk API environment
Set-Location D:\python_projects\disaster-risk-intelligence
& D:\python_projects\.venv\Scripts\Activate.ps1
uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

```powershell
# Terminal 3: from frontend
Set-Location D:\python_projects\disaster-risk-intelligence\frontend
npm run dev
```

Check `http://127.0.0.1:8080/live`, `/health`, and `/ready`; use `/docs` for the HTTP contract. The backend forwards guidance to `RAG_API_URL` and can pass `RAG_API_TOKEN` when `AUTH_REQUIRED=true`.

To enable the dashboard's document management panel locally, set `ENABLE_RAG_DOCUMENT_ADMIN_API=true` in the risk API environment, restart that API, and leave RAG authentication disabled only on localhost. The proxy is disabled by default. In a deployed environment, expose upload and delete operations only behind an authenticated administrator gateway. Never put a RAG admin token in frontend code.

## Durable deployment profile

For Compose, configure the root `.env` with strong, separate secrets. Example relationship (use your own generated secret):

```dotenv
RAG_AUTH_REQUIRED=true
RAG_API_KEYS=admin:disaster-api=replace-with-a-long-random-secret
RAG_API_TOKEN=replace-with-a-long-random-secret
```

The `RAG_API_TOKEN` value must match the `disaster-api` key secret. Add additional `reader:subject=secret` entries for trusted clients. Keep secrets in a secret manager for deployment. The Compose RAG service uses PostgreSQL metadata, Redis, persistent Chroma/model/upload volumes, and an RQ worker. It runs the Alembic migration before starting the single local API instance. For replicated production deployments, run migrations as a separate one-shot release step and set `AUTO_CREATE_SCHEMA=false`.

Set `RAG_INGESTION_QUEUE_REQUIRED=true` to require the Redis/RQ worker instead of in-process background ingestion. Enable response caching and rate limiting with `RAG_CACHE_ENABLED=true` and `RAG_RATE_LIMIT_ENABLED=true` only when the private Redis service is healthy. The cache stores generated answers and citation excerpts for the configured TTL; protect Redis as sensitive data.

Apply PostgreSQL schema changes manually in a deployment release:

```powershell
Set-Location D:\python_projects\disaster-risk-intelligence\backend\rag
$env:DATABASE_URL = "postgresql+psycopg://USER:PASSWORD@HOST:5432/DB"
alembic -c alembic.ini upgrade head
```

## Evaluation and operations

Run checks from the repository root:

```powershell
& D:\python_projects\.venv\Scripts\python.exe -m pytest backend\rag\app\test -q
& D:\python_projects\.venv\Scripts\python.exe backend\rag\evaluation\evaluate.py --url http://127.0.0.1:8080
```

The evaluation script reports citation Recall@K, MRR, and abstention accuracy over reviewed cases. Re-ingest the local source documents before evaluating. Extend `evaluation/baseline.jsonl` with reviewed answerable and unanswerable English/Marathi questions before using it as a release gate. `/metrics` contains operational counters only; it does not record questions or retrieved document text.

## Provider choices

Supported answer providers are `ollama`, `grok`, `gemini`, and `bedrock`; embeddings support `local` and `bedrock`. The configured provider is used directly. It does not silently route private evidence to a different provider if the selected one fails. Configure credentials and approved outbound access before choosing a cloud provider.

## Production boundary

The repository now has a durable service foundation, not a turnkey public emergency-response system. Before public or operational deployment, complete OIDC/JWT at a trusted gateway, malware scanning and parser sandboxing, backup/restore exercises for PostgreSQL and vector data, managed secrets and key rotation, security/load testing, OpenTelemetry export, and human approval for high-impact guidance. See [the audit and phase status](../../docs/rag-audit-and-roadmap.md) and [the production plan](../../docs/production-rag.md).
