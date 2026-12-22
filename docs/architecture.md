# Architecture

The application separates the browser UI from the trusted FastAPI service. The backend owns document parsing, authorization, persistence, retrieval, model-provider access, and validation of generated evidence. Document analysis is performed by separate conversational QA, single-turn answer, summarization, and clause-extraction services.

## Application components

- **Frontend:** React, Vite, and TypeScript. Supabase Auth provides password sign-in and session refresh; the responsive dashboard and document workspace use a token-bearing API client.
- **API:** FastAPI routes versioned under `/api/v1`, with Pydantic request/response contracts and centralized error handling.
- **Authentication and authorization:** Supabase-issued JWT verification. Protected routes derive the user ID from the verified token and repositories scope document queries by both document and owner IDs.
- **Persistence:** Supabase PostgreSQL via SQLAlchemy and Psycopg. Documents, ordered chunks, source metadata, embeddings, conversations, messages, and successful summary/extraction responses are persisted.
- **Storage:** Original PDFs and DOCX files are stored in the private Supabase Storage bucket and accessed server-side.
- **Models:** OpenRouter-compatible embedding and chat APIs are called from the backend. Provider keys are not exposed to the browser.

The dashboard lists the authenticated user's documents, uploads PDF/DOCX files, and starts processing. Upload completion is distinct from processing completion: analysis actions remain unavailable until the document status is `ready`. Document routes use lightweight browser-history navigation; backend ownership checks remain authoritative.

## Ingestion and persistence

The ingestion path validates and parses PDF/DOCX uploads, stores the original privately, and records document metadata. The authenticated processing endpoint downloads the file, reuses the parser, creates structure-aware chunks with page/section/source-block provenance, generates embeddings, and atomically replaces the stored chunk set and vectors. Reprocessing can skip embedding calls when the source and processing fingerprint are unchanged.

The document and chunk repository uses owner-scoped SQL even when its database role can bypass row-level security. Chunk order is preserved by `chunk_index`; page and section metadata remains associated with the original chunk.

## Retrieval and grounded answers

Search supports BM25 lexical retrieval, pgvector semantic retrieval, and hybrid retrieval using reciprocal rank fusion. The answer endpoint retrieves evidence for the user's query and generates a response grounded in those chunks. Returned citation IDs are checked against the retrieved set; the API does not treat the browser as an authorization boundary.

Advanced reranking is not implemented.

## Conversational question answering

`POST /api/v1/chat/ask` accepts a document ID, question, optional conversation ID, and retrieval mode. Without a conversation ID, a new conversation is created after successful answer generation. Existing conversations are checked against both the authenticated owner and requested document before recent messages are loaded.

When history exists, a separate model call rewrites the follow-up as a standalone retrieval query. The original question and recent history are then provided to answer generation, while only retrieved chunks are accepted as evidence. Hybrid retrieval requests 10 fused results by default (up to 20 candidates per retrieval component), and at most 5 chunks are sent to the answer model. These limits and the recent-history limit are configurable.

The answer model returns structured output with citations containing chunk IDs and quotations. The backend validates every citation against the retrieved set and obtains page/section metadata from the stored chunks. Invalid citations receive one bounded correction request and are validated again; empty evidence, model abstention, missing citations, or a still-invalid correction yields an explicit insufficient-evidence response. User and assistant messages are persisted with validated evidence in one transaction only after generation succeeds; history is context, never evidence.

## Document-wide analysis

Summarization and clause extraction are independent of top-k search. Each loads the owner's ordered document chunks and groups them into bounded model inputs using configured character limits.

The summary service performs map/reduction stages and validates source chunk IDs before returning findings. The extraction service identifies supported conditions, obligations, restrictions, exceptions, financial terms, deadlines, penalties, and liability clauses. It validates each model-referenced chunk against the authorized source set and requires the quoted clause text to occur verbatim in that chunk. Page numbers come from stored chunk metadata, not model output. Importance is classified by backend rules rather than accepted from the model.

Successful summary and extraction responses are cached in `document_analysis_cache`, keyed by document, analysis type, style/version, and the current processing fingerprint. Reopening a document reuses its last successful results without another model call. Reprocessing changes the fingerprint, so the next request regenerates and replaces the cache. Deleting a document cascades to its cached analysis.

Answer generation, summarization, and extraction use the configured chat model through `ANSWER_API_KEY`. Embeddings use the separately configured embedding model and `OPENROUTER_API_KEY`. Extraction shares the summarization input-character and output-token settings; it does not use embeddings to generate clauses.

## Evidence, security, and limitations

- JWT identity and owner-scoped repository operations protect document access.
- The backend validates model output and evidence before returning it; fabricated chunk references and non-matching clause quotations are rejected.
- Source document text is sent to the configured model provider when answer, summary, or extraction operations are run. Provider credentials remain server-side.
- No legal advice or enforceability assessment is provided. Importance describes practical review significance only.
- Scanned-document OCR, advanced reranking, account registration/password recovery, and production deployment/monitoring are not implemented.
- DOCX physical page locations may be unavailable because the parser cannot infer reliable page layout; stored page metadata may therefore be null.

## End-to-end flow

1. A user uploads a PDF or DOCX; the API validates it, parses its text, and stores the original privately.
2. The authenticated processing endpoint creates ordered, provenance-bearing chunks and persists embeddings.
3. Search and conversational QA use retrieval results; summary and clause extraction operate over the complete ordered chunk set.
4. The backend validates access and evidence, persists successful chat exchanges, then returns structured results with source references to the caller.
