from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Citation(BaseModel):
    document_id: str
    source_key: str
    page: int = Field(ge=1)
    excerpt: str
    score: float | None = None
    chunk_id: str | None = None


class AskRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    question: str = Field(min_length=3, max_length=4000)
    language: Literal["auto", "en", "mr"] = "auto"
    district: str | None = Field(default=None, max_length=100)
    disaster_type: str | None = Field(default=None, max_length=80)
    conversation_id: str | None = Field(default=None, max_length=100)


class ClaimValidation(BaseModel):
    claim: str
    supported: bool
    supporting_chunk_ids: list[str] = Field(default_factory=list)
    reason: str = ""


class AskResponse(BaseModel):
    answer: str
    language: str
    citations: list[Citation]
    abstained: bool = False
    conversation_id: str | None = None
    request_id: str | None = None
    index_version: str | None = None
    embedding_model: str | None = None
    answer_provider: str | None = None
    answer_model: str | None = None
    retrieval_count: int = 0
    retrieval_parameters: dict[str, Any] = Field(default_factory=dict)
    unsupported_claims: list[str] = Field(default_factory=list)
    claim_validations: list[ClaimValidation] = Field(default_factory=list)
    citation_validation_status: Literal["passed", "failed", "verification_error", "not_configured"] = "not_configured"


class HealthResponse(BaseModel):
    status: str
    ready: bool = True
    store: str
    collection: str | None = None
    collection_count: int | None = None
    embedding_provider: str
    answer_provider: str
    checks: dict[str, str] = Field(default_factory=dict)


class RetrievalTestRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    question: str = Field(min_length=3, max_length=4000)
    district: str | None = Field(default=None, max_length=100)
    disaster_type: str | None = Field(default=None, max_length=80)


class RetrievalTestResponse(BaseModel):
    diagnostics: dict[str, Any]


class DocumentAccepted(BaseModel):
    document_id: str
    job_id: str
    status: str


class DocumentListResponse(BaseModel):
    documents: list[dict[str, Any]]


class IngestionJobResponse(BaseModel):
    job_id: str
    document_id: str
    status: str
    attempts: int
    error: str | None = None
