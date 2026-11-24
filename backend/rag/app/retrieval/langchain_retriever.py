"""LangChain retriever adapter around the configured hybrid search engine."""

from typing import Any

from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pydantic import ConfigDict, Field

from ..disaster_rag import DisasterRag


class DisasterRetriever(BaseRetriever):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    service: Any
    filters: dict[str, str] = Field(default_factory=dict)

    def _get_relevant_documents(
        self,
        query: str,
        *,
        run_manager: CallbackManagerForRetrieverRun,
    ) -> list[Document]:
        return [
            Document(
                page_content=chunk.text,
                metadata={
                    "document_id": chunk.document_id,
                    "source_key": chunk.source_key,
                    "page": chunk.page,
                    "score": chunk.score,
                    "language": chunk.language,
                    "chunk_id": chunk.chunk_id,
                },
            )
            for chunk in self.service.retrieve(query, self.filters or None)
        ]
