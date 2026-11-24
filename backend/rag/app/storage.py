"""Small durable metadata store; PostgreSQL is recommended for deployments."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from datetime import timedelta

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


class Conversation(Base):
    __tablename__ = "rag_conversations"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    owner: Mapped[str] = mapped_column(String(200), default="local")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    messages: Mapped[list["Message"]] = relationship(back_populates="conversation", cascade="all, delete-orphan")


class Message(Base):
    __tablename__ = "rag_messages"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("rag_conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    citations_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    conversation: Mapped[Conversation] = relationship(back_populates="messages")


class DocumentRecord(Base):
    __tablename__ = "rag_documents"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner: Mapped[str] = mapped_column(String(200), default="local", index=True)
    filename: Mapped[str] = mapped_column(String(512))
    storage_path: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    parser_version: Mapped[str] = mapped_column(String(40), default="pypdf-v1")
    embedding_model: Mapped[str] = mapped_column(String(256))
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    jobs: Mapped[list["IngestionJob"]] = relationship(back_populates="document", cascade="all, delete-orphan")


class IngestionJob(Base):
    __tablename__ = "rag_ingestion_jobs"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("rag_documents.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(32), default="queued", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    document: Mapped[DocumentRecord] = relationship(back_populates="jobs")


class RagStore:
    def __init__(self) -> None:
        url = get_settings().database_url
        kwargs = {"check_same_thread": False} if url.startswith("sqlite:") else {}
        self.engine = create_engine(url, pool_pre_ping=True, connect_args=kwargs)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)

    def initialize(self) -> None:
        settings = get_settings()
        if settings.auto_create_schema:
            Base.metadata.create_all(self.engine)

    def purge_expired_conversations(self) -> int:
        cutoff = datetime.now(timezone.utc) - timedelta(days=get_settings().conversation_retention_days)
        with self.sessions.begin() as session:
            expired = session.scalars(select(Conversation).where(Conversation.updated_at < cutoff)).all()
            count = len(expired)
            for conversation in expired:
                session.delete(conversation)
            return count

    def check_schema(self) -> bool:
        from sqlalchemy import inspect
        expected = set(Base.metadata.tables)
        return expected.issubset(set(inspect(self.engine).get_table_names()))

    def save_exchange(self, conversation_id: str | None, question: str, answer: str, citations: list[dict[str, Any]], owner: str = "local") -> str:
        from uuid import uuid4
        conversation_id = conversation_id or str(uuid4())
        now = datetime.now(timezone.utc)
        assistant_time = now + timedelta(microseconds=1)
        with self.sessions.begin() as session:
            conversation = session.get(Conversation, conversation_id)
            if conversation is None:
                conversation = Conversation(id=conversation_id, owner=owner, created_at=now, updated_at=now)
                session.add(conversation)
            elif conversation.owner != owner:
                raise PermissionError("Conversation does not belong to this principal.")
            session.add_all([
                Message(id=str(uuid4()), conversation_id=conversation_id, role="user", content=question, created_at=now),
                Message(id=str(uuid4()), conversation_id=conversation_id, role="assistant", content=answer, citations_json=json.dumps(citations), created_at=assistant_time),
            ])
            conversation.updated_at = now
        return conversation_id

    def get_conversation(self, conversation_id: str, owner: str) -> dict[str, Any] | None:
        with self.sessions() as session:
            conversation = session.get(Conversation, conversation_id)
            if conversation is None or conversation.owner != owner:
                return None
            messages = session.scalars(select(Message).where(Message.conversation_id == conversation_id).order_by(Message.created_at, Message.id)).all()
            return {
                "conversation_id": conversation.id,
                "messages": [{"role": item.role, "content": item.content, "citations": json.loads(item.citations_json), "created_at": item.created_at.isoformat()} for item in messages],
            }

    def delete_conversation(self, conversation_id: str, owner: str) -> bool:
        with self.sessions.begin() as session:
            conversation = session.get(Conversation, conversation_id)
            if conversation is None or conversation.owner != owner:
                return False
            session.delete(conversation)
            return True

    def add_document(self, **values: Any) -> None:
        with self.sessions.begin() as session:
            session.add(DocumentRecord(**values))

    def add_ingestion_job(self, job_id: str, document_id: str) -> None:
        with self.sessions.begin() as session:
            session.add(IngestionJob(id=job_id, document_id=document_id))

    def update_job(self, job_id: str, status: str, error_summary: str | None = None) -> None:
        with self.sessions.begin() as session:
            item = session.get(IngestionJob, job_id)
            if item:
                item.status = status
                item.attempts += 1 if status == "processing" else 0
                item.error_summary = error_summary

    def list_documents(self, owner: str) -> list[dict[str, Any]]:
        with self.sessions() as session:
            rows = session.scalars(select(DocumentRecord).where(DocumentRecord.owner == owner).order_by(DocumentRecord.created_at.desc())).all()
            return [{
                "document_id": row.id,
                "filename": row.filename,
                "status": row.status,
                "metadata": {key: value for key, value in json.loads(row.metadata_json).items() if key != "owner"},
                "error": row.error_summary,
                "created_at": row.created_at.isoformat(),
            } for row in rows]

    def job(self, job_id: str) -> IngestionJob | None:
        with self.sessions() as session:
            item = session.get(IngestionJob, job_id)
            if item:
                session.expunge(item)
            return item

    def job_for_owner(self, job_id: str, owner: str) -> dict[str, Any] | None:
        with self.sessions() as session:
            item = session.get(IngestionJob, job_id)
            document = session.get(DocumentRecord, item.document_id) if item else None
            if not item or not document or document.owner != owner:
                return None
            return {"job_id": item.id, "document_id": item.document_id, "status": item.status, "attempts": item.attempts, "error": item.error_summary}

    def update_document(self, document_id: str, status: str, error_summary: str | None = None) -> None:
        with self.sessions.begin() as session:
            item = session.get(DocumentRecord, document_id)
            if item:
                item.status = status
                item.error_summary = error_summary

    def update_document_metadata(self, document_id: str, metadata: dict[str, Any]) -> None:
        with self.sessions.begin() as session:
            item = session.get(DocumentRecord, document_id)
            if item:
                item.metadata_json = json.dumps(metadata)

    def document(self, document_id: str, owner: str | None = None) -> DocumentRecord | None:
        with self.sessions() as session:
            item = session.get(DocumentRecord, document_id)
            if item and (owner is None or item.owner == owner):
                session.expunge(item)
                return item
            return None

    def delete_document(self, document_id: str, owner: str | None = None) -> bool:
        with self.sessions.begin() as session:
            item = session.get(DocumentRecord, document_id)
            if not item or (owner is not None and item.owner != owner):
                return False
            session.delete(item)
            return True


store = RagStore()
