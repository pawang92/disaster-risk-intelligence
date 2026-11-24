"""Upload and manage owned guidance documents and ingestion jobs."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile

from ...config import get_settings
from ...disaster_rag import DisasterRag
from ...ingest import index_pdf
from ...schema import DocumentAccepted, DocumentListResponse, IngestionJobResponse
from ...security import Principal, require_role
from ...storage import store
from ...observability.metrics import INGESTIONS


router = APIRouter(prefix="/v1/documents", tags=["documents"])
logger = logging.getLogger(__name__)


def process_document(job_id: str, document_id: str) -> None:
    document = store.document(document_id)
    if not document:
        store.update_job(job_id, "failed", "Document metadata was not found.")
        return
    store.update_job(job_id, "processing")
    store.update_document(document_id, "processing")
    try:
        metadata = json.loads(document.metadata_json)
        pdf_bytes = Path(document.storage_path).read_bytes()
        chunks = index_pdf(pdf_bytes, document.filename, metadata, ocr=bool(metadata.get("ocr")), document_id_override=document_id)
        if chunks < 1:
            raise ValueError("No extractable text was found; OCR reprocessing is required.")
        store.update_document(document_id, "ready")
        store.update_job(job_id, "completed")
        INGESTIONS.labels(outcome="completed").inc()
    except Exception as exc:
        logger.error("Document ingestion failed", extra={"job_id": job_id, "document_id": document_id, "error_type": type(exc).__name__})
        safe_error = f"{type(exc).__name__}: document ingestion failed"
        store.update_document(document_id, "failed", safe_error)
        store.update_job(job_id, "failed", safe_error)
        INGESTIONS.labels(outcome="failed").inc()
        raise


def enqueue_or_schedule(job_id: str, document_id: str, background_tasks: BackgroundTasks) -> None:
    settings = get_settings()
    if not settings.ingestion_queue_required:
        background_tasks.add_task(process_document, job_id, document_id)
        return
    try:
        from redis import Redis
        from rq import Queue, Retry
        queue = Queue("rag-ingestion", connection=Redis.from_url(settings.redis_url))
        queue.enqueue("app.api.routes.documents.process_document", job_id, document_id, job_timeout="1h", retry=Retry(max=3, interval=[30, 120, 600]))
    except Exception as exc:
        store.update_job(job_id, "failed", "Ingestion queue is unavailable.")
        store.update_document(document_id, "failed", "Ingestion queue is unavailable.")
        raise HTTPException(status_code=503, detail="Ingestion queue is unavailable") from exc


@router.post("", status_code=202, response_model=DocumentAccepted)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    district: str = Form(default=""),
    disaster_type: str = Form(default=""),
    ocr: bool = Form(default=False),
    principal: Principal = Depends(require_role("admin")),
) -> DocumentAccepted:
    settings = get_settings()
    filename = (file.filename or "document.pdf").replace("\\", "/").split("/")[-1]
    filename = re.sub(r"[^A-Za-z0-9._-]+", "_", filename)[:180]
    if not filename.lower().endswith(".pdf") or file.content_type not in {"application/pdf", "application/octet-stream"}:
        raise HTTPException(status_code=415, detail="Only PDF documents are accepted")
    content = await file.read(settings.max_upload_bytes + 1)
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Document exceeds the configured upload limit")
    if not content.startswith(b"%PDF-"):
        raise HTTPException(status_code=415, detail="File contents are not a PDF")

    document_id = hashlib.sha256(principal.subject.encode() + b"\0" + content).hexdigest()
    job_id = str(uuid4())
    root = Path(settings.upload_directory).resolve()
    root.mkdir(parents=True, exist_ok=True)
    destination = root / f"{document_id}.pdf"
    destination.write_bytes(content)
    metadata = {
        "district": district.strip().lower(),
        "disaster_type": disaster_type.strip().lower(),
        "owner": principal.subject,
        "ocr": ocr,
    }
    try:
        store.add_document(
            id=document_id,
            owner=principal.subject,
            filename=filename,
            storage_path=str(destination),
            status="queued",
            metadata_json=json.dumps(metadata),
            embedding_model=settings.local_embedding_model if settings.embedding_provider == "local" else settings.bedrock_embedding_model_id,
        )
        store.add_ingestion_job(job_id, document_id)
    except Exception as exc:
        destination.unlink(missing_ok=True)
        raise HTTPException(status_code=409, detail="This document is already registered") from exc

    enqueue_or_schedule(job_id, document_id, background_tasks)
    return DocumentAccepted(document_id=document_id, job_id=job_id, status="queued")


@router.get("", response_model=DocumentListResponse)
def list_documents(principal: Principal = Depends(require_role("reader"))) -> DocumentListResponse:
    return DocumentListResponse(documents=store.list_documents(principal.subject))


@router.get("/jobs/{job_id}", response_model=IngestionJobResponse)
def get_ingestion_job(job_id: str, principal: Principal = Depends(require_role("reader"))) -> IngestionJobResponse:
    item = store.job_for_owner(job_id, principal.subject)
    if item is None:
        raise HTTPException(status_code=404, detail="Ingestion job not found")
    return IngestionJobResponse(**item)


@router.post("/{document_id}/reprocess", status_code=202, response_model=DocumentAccepted)
def reprocess_document(document_id: str, background_tasks: BackgroundTasks, ocr: bool = False, principal: Principal = Depends(require_role("admin"))) -> DocumentAccepted:
    document = store.document(document_id, principal.subject)
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    job_id = str(uuid4())
    metadata = json.loads(document.metadata_json)
    metadata["ocr"] = ocr
    store.update_document_metadata(document_id, metadata)
    store.add_ingestion_job(job_id, document_id)
    store.update_document(document_id, "queued")
    enqueue_or_schedule(job_id, document_id, background_tasks)
    return DocumentAccepted(document_id=document_id, job_id=job_id, status="queued")


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: str, principal: Principal = Depends(require_role("admin"))) -> None:
    document = store.document(document_id, principal.subject)
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    try:
        service = DisasterRag(get_settings())
        service.chroma_collection.delete(where={"$and": [{"document_id": document_id}, {"owner": principal.subject}]})
    except Exception as exc:
        logger.error("Indexed document deletion failed", extra={"document_id": document_id, "error_type": type(exc).__name__})
        raise HTTPException(status_code=503, detail="Document index is unavailable") from exc
    Path(document.storage_path).unlink(missing_ok=True)
    store.delete_document(document_id, principal.subject)
