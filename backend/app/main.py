import hashlib
import json
import logging
import os
import uuid
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException
from app import db as db_module
from app.auth import get_current_user
from app.core.config import settings
from app.repositories.conversation_repository import (
    ConversationNotFoundError,
    ConversationRepository,
)
from app.repositories.document_analysis_cache_repository import (
    AnalysisCacheWriteConflictError,
    DocumentAnalysisCacheRepository,
)
from app.repositories.document_chunk_repository import (
    DocumentChunkRepository,
    DocumentDeletingError,
    DocumentNotFoundError,
    DocumentNotReadyError,
    DocumentProcessingInProgressError,
    EmbeddingModelMismatchError,
)
from app.schemas.db_health import DBHealthResponse
from app.schemas.chat import (
    ChatAskRequest,
    ChatAskResponse,
    ConversationHistoryResponse,
)
from app.schemas.document_processing import DocumentProcessingResponse
from app.schemas.document import (
    DocumentEvidenceResponse,
    DocumentListResponse,
    DocumentRecord,
)
from app.schemas.document_upload import DocumentUploadResponse, ExtractionSummary
from app.schemas.extraction import DocumentExtractionResponse
from app.schemas.health import HealthResponse
from app.schemas.retrieval import (
    DocumentAnswerRequest,
    DocumentAnswerResponse,
    DocumentSearchRequest,
    DocumentSearchResponse,
)
from app.schemas.summary import DocumentSummaryRequest, DocumentSummaryResponse
from app.services.answer.client import AnswerClientError, OpenRouterAnswerClient
from app.services.answer.service import AnswerService
from app.services.chunking import ChunkingConfig, StructureAwareChunker
from app.services.document_parser import parse_docx, parse_pdf
from app.services.document_processing_service import (
    DocumentProcessingError,
    DocumentProcessingService,
)
from app.services.extraction import (
    ClauseExtractionService,
    EvidenceValidationError as ExtractionEvidenceValidationError,
    ExtractionError,
)
from app.services.qa import ConversationQAService, QAError
from app.services.embeddings.openrouter_provider import EmbeddingProviderError
from app.services.embeddings.openrouter_provider import OpenRouterEmbeddingProvider
from app.services.retrieval.service import RetrievalService
from app.services.storage_service import SupabaseStorageService
from app.services.summarization import (
    EmptyDocumentError,
    EvidenceValidationError,
    HierarchicalSummarizationService,
    SummarizationError,
)

logger = logging.getLogger("document_intelligence_api")
MAX_UPLOAD_SIZE_BYTES = 15 * 1024 * 1024


def _analysis_cache_key(config: dict[str, object]) -> str:
    canonical = json.dumps(config, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def persist_document_metadata(
    user_id: str,
    filename: str,
    file_type: str,
    storage_path: str,
    document_id: str,
) -> dict[str, str]:
    with db_module.db_session() as connection:
        result = connection.execute(
            text(
                """
                INSERT INTO public.documents (id, user_id, filename, file_type, storage_path, status)
                VALUES (:id, :user_id, :filename, :file_type, :storage_path, :status)
                RETURNING id, filename, file_type, storage_path, status
                """
            ),
            {
                "id": document_id,
                "user_id": user_id,
                "filename": filename,
                "file_type": file_type,
                "storage_path": storage_path,
                "status": "uploaded",
            },
        )
        row = result.mappings().first()
        if row is None:
            raise RuntimeError("Failed to persist document metadata.")
        return {
            "id": str(row["id"]),
            "filename": row["filename"],
            "file_type": row["file_type"],
            "storage_path": row["storage_path"],
            "status": row["status"],
        }


app = FastAPI(
    title=settings.app_title,
    version=settings.app_version,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_document_processing_service() -> DocumentProcessingService:
    embedding_provider = get_embedding_provider()
    return DocumentProcessingService(
        repository=DocumentChunkRepository(),
        storage=SupabaseStorageService(),
        chunker=StructureAwareChunker(
            ChunkingConfig(
                target_tokens=settings.chunk_target_tokens,
                overlap_tokens=settings.chunk_overlap_tokens,
                max_tokens=settings.chunk_max_tokens,
                tokenizer_encoding=settings.chunk_tokenizer_encoding,
            )
        ),
        embedding_provider=embedding_provider,
    )


def get_storage_service() -> SupabaseStorageService:
    return SupabaseStorageService()


def get_document_analysis_cache_repository() -> DocumentAnalysisCacheRepository:
    return DocumentAnalysisCacheRepository()


def get_embedding_provider() -> OpenRouterEmbeddingProvider:
    """FastAPI dependency: builds and validates the embedding provider from settings.

    Shared by the /search and /answer endpoints so provider construction is
    never duplicated and config validation happens in one place.
    """
    if not settings.openrouter_api_key:
        raise HTTPException(
            status_code=503, detail="Embedding provider is not configured."
        )
    if settings.embedding_dimensions != 1536:
        raise HTTPException(
            status_code=503,
            detail="Configured embedding dimension does not match the database schema.",
        )
    return OpenRouterEmbeddingProvider(
        api_key=settings.openrouter_api_key,
        model_id=settings.embedding_model,
        dimension=settings.embedding_dimensions,
        batch_size=settings.embedding_batch_size,
        timeout_seconds=settings.embedding_timeout_seconds,
        max_retries=settings.embedding_max_retries,
    )


@app.get(f"{settings.api_v1_prefix}/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", service="document-intelligence-api")


@app.get(f"{settings.api_v1_prefix}/db-health", response_model=DBHealthResponse)
def db_health() -> DBHealthResponse:
    if not db_module.is_database_available():
        raise HTTPException(status_code=503, detail="Database unavailable")
    return DBHealthResponse(status="ok", database="connected")


@app.get(
    f"{settings.api_v1_prefix}/documents",
    response_model=DocumentListResponse,
)
def list_documents(
    user: Annotated[dict, Depends(get_current_user)],
    repository: Annotated[DocumentChunkRepository, Depends()],
) -> DocumentListResponse:
    owner_user_id = str(user.get("sub") or user.get("id") or "")
    if not owner_user_id:
        raise HTTPException(status_code=401, detail="Invalid authenticated user.")
    records = repository.list_owned_documents(owner_user_id)
    return DocumentListResponse(
        documents=[DocumentRecord.model_validate(record) for record in records]
    )


@app.get(
    f"{settings.api_v1_prefix}/documents/{{document_id}}",
    response_model=DocumentRecord,
)
def get_document(
    document_id: UUID,
    user: Annotated[dict, Depends(get_current_user)],
    repository: Annotated[DocumentChunkRepository, Depends()],
) -> DocumentRecord:
    owner_user_id = str(user.get("sub") or user.get("id") or "")
    if not owner_user_id:
        raise HTTPException(status_code=401, detail="Invalid authenticated user.")
    record = repository.get_owned_document(str(document_id), owner_user_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    return DocumentRecord.model_validate(record)


@app.get(
    f"{settings.api_v1_prefix}/documents/{{document_id}}/chunks/{{chunk_id}}",
    response_model=DocumentEvidenceResponse,
)
def get_document_evidence(
    document_id: UUID,
    chunk_id: UUID,
    user: Annotated[dict, Depends(get_current_user)],
    repository: Annotated[DocumentChunkRepository, Depends()],
) -> DocumentEvidenceResponse:
    owner_user_id = str(user.get("sub") or user.get("id") or "")
    if not owner_user_id:
        raise HTTPException(status_code=401, detail="Invalid authenticated user.")
    record = repository.get_owned_chunk(
        str(document_id), str(chunk_id), owner_user_id
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Document evidence not found.")
    return DocumentEvidenceResponse(
        chunk_id=record["id"],
        document_id=record["document_id"],
        content=record["content"],
        page_number=record.get("page_number"),
        page_start=record.get("page_start"),
        page_end=record.get("page_end"),
        section_title=record.get("section_title"),
    )


@app.delete(
    f"{settings.api_v1_prefix}/documents/{{document_id}}",
    status_code=204,
)
def delete_document(
    document_id: UUID,
    user: Annotated[dict, Depends(get_current_user)],
    repository: Annotated[DocumentChunkRepository, Depends()],
    storage: Annotated[SupabaseStorageService, Depends(get_storage_service)],
) -> None:
    owner_user_id = str(user.get("sub") or user.get("id") or "")
    if not owner_user_id:
        raise HTTPException(status_code=401, detail="Invalid authenticated user.")

    record = repository.get_owned_document(str(document_id), owner_user_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Document not found.")

    try:
        marked = repository.mark_deleting(str(document_id), owner_user_id)
    except Exception as exc:
        logger.warning("Could not mark document for deletion: %s", document_id)
        raise HTTPException(
            status_code=503, detail="Could not begin document deletion. Retry this request."
        ) from exc
    if not marked:
        raise HTTPException(status_code=404, detail="Document not found.")

    try:
        storage.delete_document(str(record["storage_path"]))
    except Exception as exc:
        logger.warning("Document storage deletion failed for document %s", document_id)
        raise HTTPException(
            status_code=503,
            detail="Deletion is pending because storage cleanup failed. Retry this request.",
        ) from exc

    try:
        deleted = repository.delete_owned_document(str(document_id), owner_user_id)
    except Exception as exc:
        logger.warning("Document database cleanup failed for document %s", document_id)
        raise HTTPException(
            status_code=503,
            detail="Storage was cleaned up, but database cleanup is pending. Retry this request.",
        ) from exc
    if not deleted:
        if repository.get_owned_document(str(document_id), owner_user_id) is not None:
            raise HTTPException(
                status_code=503,
                detail="Storage was cleaned up, but database cleanup is pending. Retry this request.",
            )


@app.post(
    f"{settings.api_v1_prefix}/documents",
    response_model=DocumentUploadResponse,
    status_code=201,
)
async def upload_document(
    file: Annotated[UploadFile, File()],
    user: Annotated[dict, Depends(get_current_user)],
) -> DocumentUploadResponse:
    filename = os.path.basename(file.filename or "document")
    if not filename:
        raise HTTPException(status_code=400, detail="A filename is required.")

    suffix = Path(filename).suffix.lower().lstrip(".")
    if suffix not in {"pdf", "docx"}:
        raise HTTPException(
            status_code=415,
            detail="Unsupported file type. Upload a PDF or DOCX document.",
        )

    file_bytes = await file.read()
    if len(file_bytes) == 0:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if len(file_bytes) > MAX_UPLOAD_SIZE_BYTES:
        raise HTTPException(
            status_code=413,
            detail="The uploaded file exceeds the supported 15 MB maximum size.",
        )

    try:
        extraction = (
            parse_pdf(file_bytes, filename)
            if suffix == "pdf"
            else parse_docx(file_bytes, filename)
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    user_identifier = str(user.get("sub") or user.get("id") or "anonymous")
    document_id = str(uuid.uuid4())
    storage_service = SupabaseStorageService()
    storage_path = ""
    try:
        storage_path = storage_service.upload_document(
            user_identifier,
            document_id,
            filename,
            file_bytes,
            suffix,
        )
        metadata = persist_document_metadata(
            user_identifier,
            filename,
            suffix,
            storage_path,
            document_id,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (
        Exception
    ) as exc:  # pragma: no cover - defensive guard for storage/database outages
        if storage_path:
            logger.exception("Document upload failed after storage write", exc_info=exc)
        raise HTTPException(status_code=500, detail="Document upload failed.") from exc

    return DocumentUploadResponse(
        id=metadata.get("id", document_id),
        filename=metadata.get("filename", filename),
        file_type=metadata.get("file_type", suffix),
        status=metadata.get("status", "uploaded"),
        storage_path=metadata.get("storage_path", storage_path),
        extraction=ExtractionSummary(
            block_count=len(extraction.blocks),
            warnings=extraction.warnings,
        ),
    )


@app.post(
    f"{settings.api_v1_prefix}/documents/{{document_id}}/process",
    response_model=DocumentProcessingResponse,
)
def process_document(
    document_id: UUID,
    user: Annotated[dict, Depends(get_current_user)],
    processor: Annotated[
        DocumentProcessingService, Depends(get_document_processing_service)
    ],
) -> DocumentProcessingResponse:
    owner_user_id = str(user.get("sub") or user.get("id") or "")
    if not owner_user_id:
        raise HTTPException(status_code=401, detail="Invalid authenticated user.")

    try:
        return processor.process_document(str(document_id), owner_user_id)
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Document not found.") from exc
    except DocumentDeletingError as exc:
        raise HTTPException(status_code=409, detail="Document is being deleted.") from exc
    except DocumentProcessingInProgressError as exc:
        raise HTTPException(
            status_code=409, detail="Document processing is already in progress."
        ) from exc
    except DocumentNotReadyError as exc:
        raise HTTPException(status_code=409, detail="Document is not ready to process.") from exc
    except DocumentProcessingError as exc:
        raise HTTPException(
            status_code=500,
            detail="Document processing failed. Check server configuration and retry.",
        ) from exc


@app.post(
    f"{settings.api_v1_prefix}/documents/{{document_id}}/search",
    response_model=DocumentSearchResponse,
)
def search_document_chunks(
    document_id: UUID,
    request: DocumentSearchRequest,
    user: Annotated[dict, Depends(get_current_user)],
    repository: Annotated[DocumentChunkRepository, Depends()],
    embedding_provider: Annotated[
        OpenRouterEmbeddingProvider, Depends(get_embedding_provider)
    ],
) -> DocumentSearchResponse:
    owner_user_id = str(user.get("sub") or user.get("id") or "")
    if not owner_user_id:
        raise HTTPException(status_code=401, detail="Invalid authenticated user.")

    # Ensure the request document_id matches the path parameter
    if str(document_id) != request.document_id:
        raise HTTPException(
            status_code=400,
            detail="Document ID in path does not match document ID in request body",
        )

    # Initialize retrieval service
    retrieval_service = RetrievalService(repository, embedding_provider)

    try:
        results = retrieval_service.search(request, owner_user_id)
        return DocumentSearchResponse(
            document_id=request.document_id,
            query=request.query,
            mode=request.mode,
            results=results,
        )
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Document not found.") from exc
    except DocumentNotReadyError as exc:
        raise HTTPException(
            status_code=400, detail="Document is not ready for retrieval."
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except EmbeddingProviderError as exc:
        raise HTTPException(
            status_code=503, detail="Embedding provider unavailable."
        ) from exc


def get_answer_client() -> OpenRouterAnswerClient:
    """FastAPI dependency that builds the answer-generation client."""
    if not settings.answer_api_key:
        raise HTTPException(
            status_code=503,
            detail="Answer generation is not configured. Set ANSWER_API_KEY.",
        )
    return OpenRouterAnswerClient(
        api_key=settings.answer_api_key,
        model=settings.answer_model,
        max_tokens=settings.answer_max_tokens,
    )


def get_chat_retrieval_service(
    repository: Annotated[DocumentChunkRepository, Depends()],
    embedding_provider: Annotated[
        OpenRouterEmbeddingProvider, Depends(get_embedding_provider)
    ],
) -> RetrievalService:
    return RetrievalService(repository, embedding_provider)


@app.post(
    f"{settings.api_v1_prefix}/documents/{{document_id}}/answer",
    response_model=DocumentAnswerResponse,
)
def answer_document_question(
    document_id: UUID,
    request: DocumentAnswerRequest,
    user: Annotated[dict, Depends(get_current_user)],
    repository: Annotated[DocumentChunkRepository, Depends()],
    embedding_provider: Annotated[
        OpenRouterEmbeddingProvider, Depends(get_embedding_provider)
    ],
    answer_client: Annotated[OpenRouterAnswerClient, Depends(get_answer_client)],
) -> DocumentAnswerResponse:
    owner_user_id = str(user.get("sub") or user.get("id") or "")
    if not owner_user_id:
        raise HTTPException(status_code=401, detail="Invalid authenticated user.")

    # Step 1: retrieve evidence chunks
    search_request = DocumentSearchRequest(
        document_id=str(document_id),
        query=request.query,
        mode=request.mode,
        top_k=request.top_k,
    )
    retrieval_service = RetrievalService(repository, embedding_provider)

    try:
        chunks = retrieval_service.search(search_request, owner_user_id)
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Document not found.") from exc
    except DocumentNotReadyError as exc:
        raise HTTPException(
            status_code=400, detail="Document is not ready for retrieval."
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except EmbeddingProviderError as exc:
        raise HTTPException(
            status_code=503, detail="Embedding provider unavailable."
        ) from exc

    # Step 2: generate grounded answer from retrieved evidence
    answer_service = AnswerService(answer_client)
    try:
        result = answer_service.answer(query=request.query, chunks=chunks)
    except AnswerClientError as exc:
        raise HTTPException(
            status_code=503, detail="Answer generation service unavailable."
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return DocumentAnswerResponse(
        document_id=str(document_id),
        query=request.query,
        mode=request.mode,
        answer=result.answer,
        cited_chunk_ids=result.cited_chunk_ids,
        invalid_citations=result.invalid_citations,
        retrieved_chunks=chunks,
    )


@app.post(
    f"{settings.api_v1_prefix}/chat/ask",
    response_model=ChatAskResponse,
)
def ask_document_chat(
    request: ChatAskRequest,
    user: Annotated[dict, Depends(get_current_user)],
    document_repository: Annotated[DocumentChunkRepository, Depends()],
    conversation_repository: Annotated[ConversationRepository, Depends()],
    retrieval_service: Annotated[
        RetrievalService, Depends(get_chat_retrieval_service)
    ],
    answer_client: Annotated[OpenRouterAnswerClient, Depends(get_answer_client)],
) -> ChatAskResponse:
    owner_user_id = str(user.get("sub") or user.get("id") or "")
    if not owner_user_id:
        raise HTTPException(status_code=401, detail="Invalid authenticated user.")

    document_id = str(request.document_id)
    document = document_repository.get_owned_document(document_id, owner_user_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    if document.get("status") != "ready":
        raise HTTPException(
            status_code=400, detail="Document is not ready for retrieval."
        )

    conversation_id = (
        str(request.conversation_id) if request.conversation_id is not None else None
    )
    history: list[dict] = []
    if conversation_id is not None:
        loaded_history = conversation_repository.get_recent_messages(
            conversation_id,
            owner_user_id,
            document_id,
            settings.chat_history_message_limit,
        )
        if loaded_history is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        history = loaded_history

    qa_service = ConversationQAService(
        answer_client,
        max_history_messages=settings.chat_history_message_limit,
    )
    try:
        retrieval_query = qa_service.resolve_question(request.question, history)
    except QAError as exc:
        logger.warning("Chat question resolution failed for document %s: %s", document_id, str(exc))
        raise HTTPException(
            status_code=503, detail="Chat service unavailable."
        ) from exc

    search_request = DocumentSearchRequest(
        document_id=document_id,
        query=retrieval_query,
        mode=request.retrieval_mode,
        top_k=settings.chat_retrieval_top_k,
    )
    try:
        retrieved_chunks = retrieval_service.search(search_request, owner_user_id)
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Document not found.") from exc
    except DocumentNotReadyError as exc:
        raise HTTPException(
            status_code=400, detail="Document is not ready for retrieval."
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except EmbeddingModelMismatchError as exc:
        raise HTTPException(
            status_code=503,
            detail="Retrieval embeddings are unavailable. Reprocess the document.",
        ) from exc
    except EmbeddingProviderError as exc:
        raise HTTPException(
            status_code=503, detail="Embedding provider unavailable."
        ) from exc

    evidence_chunks = retrieved_chunks[: settings.chat_evidence_top_k]
    logger.info(
        "Chat retrieval returned %d chunks; passing %d evidence chunks to answer generation.",
        len(retrieved_chunks),
        len(evidence_chunks),
    )
    try:
        result = qa_service.answer(
            question=request.question,
            resolved_question=retrieval_query,
            history=history,
            chunks=evidence_chunks,
        )
    except QAError as exc:
        logger.warning("Chat answer generation failed for document %s: %s", document_id, str(exc))
        raise HTTPException(
            status_code=503, detail="Chat service unavailable."
        ) from exc

    try:
        persisted = conversation_repository.persist_exchange(
            conversation_id=conversation_id,
            document_id=document_id,
            user_id=owner_user_id,
            question=request.question,
            answer=result.answer,
            evidence=[citation.model_dump(mode="json") for citation in result.citations],
        )
    except ConversationNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Conversation not found.") from exc

    return ChatAskResponse(
        answer=result.answer,
        citations=result.citations,
        insufficient_evidence=result.insufficient_evidence,
        conversation_id=persisted["conversation_id"],
        message_id=persisted["assistant_message_id"],
    )


@app.get(
    f"{settings.api_v1_prefix}/documents/{{document_id}}/chat",
    response_model=ConversationHistoryResponse,
)
def get_document_chat_history(
    document_id: UUID,
    user: Annotated[dict, Depends(get_current_user)],
    document_repository: Annotated[DocumentChunkRepository, Depends()],
    conversation_repository: Annotated[ConversationRepository, Depends()],
) -> ConversationHistoryResponse:
    owner_user_id = str(user.get("sub") or user.get("id") or "")
    if not owner_user_id:
        raise HTTPException(status_code=401, detail="Invalid authenticated user.")
    if document_repository.get_owned_document(str(document_id), owner_user_id) is None:
        raise HTTPException(status_code=404, detail="Document not found.")

    history = conversation_repository.get_latest_conversation_history(
        str(document_id), owner_user_id
    )
    if history is None:
        return ConversationHistoryResponse()
    return ConversationHistoryResponse.model_validate(history)


@app.post(
    f"{settings.api_v1_prefix}/documents/{{document_id}}/summary",
    response_model=DocumentSummaryResponse,
)
def summarize_document(
    document_id: UUID,
    request: DocumentSummaryRequest,
    user: Annotated[dict, Depends(get_current_user)],
    repository: Annotated[DocumentChunkRepository, Depends()],
    analysis_cache: Annotated[
        DocumentAnalysisCacheRepository,
        Depends(get_document_analysis_cache_repository),
    ],
    answer_client: Annotated[OpenRouterAnswerClient, Depends(get_answer_client)],
) -> DocumentSummaryResponse:
    owner_user_id = str(user.get("sub") or user.get("id") or "")
    if not owner_user_id:
        raise HTTPException(status_code=401, detail="Invalid authenticated user.")

    document = repository.get_owned_document(str(document_id), owner_user_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    if document.get("status") != "ready":
        raise HTTPException(
            status_code=409, detail="Document must be ready before it can be summarized."
        )

    processing_fingerprint = document.get("processing_fingerprint")
    map_max_chars = settings.summarization_map_max_chars
    reduce_max_chars = settings.summarization_reduce_max_chars
    max_output_tokens = settings.summarization_max_tokens
    max_reduction_levels = settings.summarization_max_reduction_levels
    generation_config: dict[str, object] = {
        "prompt_version": "summary-v1",
        "model_id": settings.answer_model,
        "style": request.style,
        "map_max_chars": map_max_chars,
        "reduce_max_chars": reduce_max_chars,
        "max_output_tokens": max_output_tokens,
        "max_reduction_levels": max_reduction_levels,
    }
    analysis_key = _analysis_cache_key(generation_config)
    if processing_fingerprint:
        cached = analysis_cache.get_cached_response(
            document_id=str(document_id),
            user_id=owner_user_id,
            analysis_type="summary",
            analysis_key=analysis_key,
            processing_fingerprint=str(processing_fingerprint),
            model_id=settings.answer_model,
        )
        if cached is not None:
            return DocumentSummaryResponse.model_validate(cached)

    chunks = repository.list_chunks(str(document_id), owner_user_id)
    service = HierarchicalSummarizationService(
        answer_client,
        map_max_chars=map_max_chars,
        reduce_max_chars=reduce_max_chars,
        max_output_tokens=max_output_tokens,
        max_reduction_levels=max_reduction_levels,
    )
    try:
        result = service.summarize(
            document_id=str(document_id),
            style=request.style,
            chunks=chunks,
        )
        if processing_fingerprint:
            analysis_cache.save_response(
                document_id=str(document_id),
                user_id=owner_user_id,
                analysis_type="summary",
                analysis_key=analysis_key,
                processing_fingerprint=str(processing_fingerprint),
                response=result.model_dump(mode="json"),
                model_id=settings.answer_model,
                generation_config=generation_config,
            )
        return result
    except AnalysisCacheWriteConflictError as exc:
        raise HTTPException(
            status_code=409, detail="Document changed during analysis. Retry when it is ready."
        ) from exc
    except EmptyDocumentError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except EvidenceValidationError as exc:
        logger.warning(
            "Summary evidence validation failed for document %s: %s",
            document_id,
            str(exc),
        )
        raise HTTPException(status_code=502, detail="Summary evidence validation failed.") from exc
    except SummarizationError as exc:
        logger.warning("Summarization failed for document %s: %s", document_id, str(exc))
        raise HTTPException(status_code=503, detail="Summarization service unavailable.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post(
    f"{settings.api_v1_prefix}/documents/{{document_id}}/extract",
    response_model=DocumentExtractionResponse,
)
def extract_document_clauses(
    document_id: UUID,
    user: Annotated[dict, Depends(get_current_user)],
    repository: Annotated[DocumentChunkRepository, Depends()],
    analysis_cache: Annotated[
        DocumentAnalysisCacheRepository,
        Depends(get_document_analysis_cache_repository),
    ],
    answer_client: Annotated[OpenRouterAnswerClient, Depends(get_answer_client)],
) -> DocumentExtractionResponse:
    owner_user_id = str(user.get("sub") or user.get("id") or "")
    if not owner_user_id:
        raise HTTPException(status_code=401, detail="Invalid authenticated user.")

    document = repository.get_owned_document(str(document_id), owner_user_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    if document.get("status") != "ready":
        raise HTTPException(
            status_code=409, detail="Document must be ready before clauses can be extracted."
        )

    processing_fingerprint = document.get("processing_fingerprint")
    max_input_chars = settings.summarization_map_max_chars
    max_output_tokens = settings.summarization_max_tokens
    generation_config: dict[str, object] = {
        "prompt_version": "extraction-v1",
        "model_id": settings.answer_model,
        "max_input_chars": max_input_chars,
        "max_output_tokens": max_output_tokens,
    }
    analysis_key = _analysis_cache_key(generation_config)
    if processing_fingerprint:
        cached = analysis_cache.get_cached_response(
            document_id=str(document_id),
            user_id=owner_user_id,
            analysis_type="extraction",
            analysis_key=analysis_key,
            processing_fingerprint=str(processing_fingerprint),
            model_id=settings.answer_model,
        )
        if cached is not None:
            return DocumentExtractionResponse.model_validate(cached)

    chunks = repository.list_chunks(str(document_id), owner_user_id)
    service = ClauseExtractionService(
        answer_client,
        max_input_chars=max_input_chars,
        max_output_tokens=max_output_tokens,
    )
    try:
        result = service.extract(document_id=str(document_id), chunks=chunks)
        if processing_fingerprint:
            analysis_cache.save_response(
                document_id=str(document_id),
                user_id=owner_user_id,
                analysis_type="extraction",
                analysis_key=analysis_key,
                processing_fingerprint=str(processing_fingerprint),
                response=result.model_dump(mode="json"),
                model_id=settings.answer_model,
                generation_config=generation_config,
            )
        return result
    except AnalysisCacheWriteConflictError as exc:
        raise HTTPException(
            status_code=409, detail="Document changed during analysis. Retry when it is ready."
        ) from exc
    except ExtractionEvidenceValidationError as exc:
        logger.warning(
            "Clause extraction evidence validation failed for document %s: %s",
            document_id,
            str(exc),
        )
        raise HTTPException(
            status_code=502, detail=str(exc)
        ) from exc
    except ExtractionError as exc:
        logger.warning("Clause extraction failed for document %s: %s", document_id, str(exc))
        raise HTTPException(
            status_code=503, detail="Clause extraction service unavailable."
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(
    _request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(Exception)
async def unhandled_exception_handler(
    _request: Request, exc: Exception
) -> JSONResponse:
    logger.exception("Unhandled server error", exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)
