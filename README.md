# Document Intelligence Platform

This repository is the foundation for an AI-powered document intelligence platform. Day 1 established the app foundation, Day 2 added the Supabase database/auth boundary, Day 3 implemented secure PDF/DOCX ingestion, Day 4 adds structure-aware chunking, embeddings, and pgvector persistence, and Day 5 implements BM25, semantic search, and hybrid RRF retrieval.

## Current implementation status

Completed for Day 1 through Day 10:

- React + Vite frontend with Supabase Auth and responsive document dashboard/workspace
- FastAPI API with `GET /api/v1/health`
- `GET /api/v1/db-health` for database reachability checks
- SQLAlchemy + Psycopg configuration module
- versioned SQL migration for the initial schema
- Supabase-oriented environment configuration examples
- JWT verification helper boundary for authenticated backend routes
- secure `POST /api/v1/documents` upload endpoint for PDF/DOCX files
- parser service that extracts text and preserves heading/table blocks
- storage service boundary for a private Supabase Storage bucket
- document metadata persistence in the `public.documents` table
- structure-aware chunking with page, section, table, and source-block provenance
- LangChain `OpenAIEmbeddings` adapter routed to OpenRouter's `openai/text-embedding-3-small`
- pgvector persistence and authenticated `POST /api/v1/documents/{document_id}/process`
- idempotent reprocessing with transactional chunk replacement
- **BM25 lexical retrieval** with `rank-bm25` for exact terminology matching
- **Semantic retrieval** via pgvector cosine similarity and OpenRouter query embeddings
- **Hybrid retrieval** combining BM25 and semantic with Reciprocal Rank Fusion (RRF, k0=60)
- **Search API**: `POST /api/v1/documents/{document_id}/search` supporting `bm25`, `semantic`, and `hybrid` modes
- **Single-turn grounded answers**: `POST /api/v1/documents/{document_id}/answer` with validated chunk citations
- **Conversational RAG**: `POST /api/v1/chat/ask` resolves follow-ups, validates citations/page references, abstains on unsupported answers, and persists conversation turns
- **Hierarchical summary**: `POST /api/v1/documents/{document_id}/summary` with map, reduce, and evidence-validation stages
- **Fine-print extraction**: `POST /api/v1/documents/{document_id}/extract` returns structured clauses with exact, validated source quotations and stored page metadata
- **Authenticated document workspace**: Supabase sign-in, owner-scoped document dashboard, PDF/DOCX upload and processing, document detail routes, and summary/clause/chat entry points
- **Evidence viewer and conversational workspace**: summary and clause citations open the owner-scoped source chunk; chat history and validated citations restore from persisted conversations after refresh
- architecture, database, ingestion, and API documentation
- backend and frontend tests

Deferred to future phases:

- advanced reranking workflows
- production deployment and monitoring

The local environment has no `OPENROUTER_API_KEY`, so real OpenRouter embedding calls remain unverified. Unit tests mock embedding responses; the live Supabase integration path uses deterministic stub vectors.

## Architecture overview

The system separates the browser UI from the trusted backend service boundary.

- Frontend: React + Vite + TypeScript
- Backend: Python + FastAPI
- API style: versioned `/api/v1`
- Persistence: Supabase PostgreSQL with SQLAlchemy + Psycopg and pgvector
- Auth boundary: Supabase Auth + backend JWT verification and owner-scoped processing
- Retrieval: BM25, pgvector semantic search, and hybrid RRF over owner-authorized chunks
- Generation: separate answer, conversational QA, hierarchical summarization, and fine-print extraction services using the configured chat model
- Evidence: answer citations, summary references, and extracted clause quotations are validated against owner-scoped chunks
- Conversations: owner/document-scoped conversations and user/assistant messages are persisted in PostgreSQL

See the architecture, API, and database documents under `docs/`.

## Prerequisites

- Node.js 20+ and npm
- Python 3.11+
- Git configured locally if you want to create a checkpoint
- A Supabase project and PostgreSQL connection details if you want to test the real DB path

## Backend setup

1. Create and activate the virtual environment:

```bash
python -m venv .venv
source .venv/Scripts/activate
```

2. Install dependencies:

```bash
cd backend
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

3. Configure environment variables:

```bash
cp .env.example .env
```

Update the values in `.env` with your Supabase and database settings. Keep real credentials out of Git.

4. Run the API:

```bash
cd backend
source ../.venv/Scripts/activate
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

The app exposes:

- `GET /api/v1/health`
- `GET /api/v1/db-health`
- `POST /api/v1/documents` for secure PDF/DOCX upload validation and content extraction
- `GET /api/v1/documents` and `GET /api/v1/documents/{document_id}` for owner-scoped document discovery and metadata
- `GET /api/v1/documents/{document_id}/chunks/{chunk_id}` for owner-scoped original source text and evidence provenance
- `GET /api/v1/documents/{document_id}/chat` for the latest persisted conversation and citations
- `DELETE /api/v1/documents/{document_id}` for owner-scoped document and private Storage deletion
- `POST /api/v1/documents/{document_id}/process` for authenticated chunking, embeddings, and vector persistence
- `POST /api/v1/documents/{document_id}/search` for BM25, semantic, and hybrid retrieval
- `POST /api/v1/documents/{document_id}/answer` for grounded document questions
- `POST /api/v1/documents/{document_id}/summary` for hierarchical document summarization
- `POST /api/v1/documents/{document_id}/extract` for evidence-backed clause extraction
- `POST /api/v1/chat/ask` for persistent conversational document Q&A with abstention and citations
- Swagger UI at `http://127.0.0.1:8000/docs`
## Supabase and database setup

1. Create a Supabase project if one does not already exist.
2. For a new database, run `backend/migrations/001_initial_schema.sql`, `backend/migrations/002_chunk_embeddings.sql`, and `backend/migrations/003_document_analysis_cache.sql` once each. On an existing database, apply whichever numbered migrations have not already been applied.
3. Create a private Storage bucket named `documents` if it does not already exist.
4. Ensure the database role permissions match the intended execution model.
5. Set the environment values in `backend/.env`:

```env
DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:5432/document_intelligence
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_ANON_KEY=<anon-key>
SUPABASE_SERVICE_ROLE_KEY=<service-role-key>
# Optional: legacy-only for older HS256 Supabase setups.
SUPABASE_JWT_SECRET=
OPENROUTER_API_KEY=<server-side-openrouter-api-key>
EMBEDDING_PROVIDER=openrouter
EMBEDDING_MODEL=openai/text-embedding-3-small
EMBEDDING_DIMENSIONS=1536
EMBEDDING_BATCH_SIZE=32
CHUNK_TARGET_TOKENS=500
CHUNK_OVERLAP_TOKENS=75
CHUNK_MAX_TOKENS=700
CHUNK_TOKENIZER_ENCODING=cl100k_base
ANSWER_API_KEY=<separate-openrouter-answer-key>
ANSWER_MODEL=nvidia/nemotron-3.5-super-vl:free
ANSWER_MAX_TOKENS=1024
SUMMARIZATION_MAX_TOKENS=4096
SUMMARIZATION_MAP_MAX_CHARS=12000
SUMMARIZATION_REDUCE_MAX_CHARS=12000
SUMMARIZATION_MAX_REDUCTION_LEVELS=4
CHAT_RETRIEVAL_TOP_K=10
CHAT_EVIDENCE_TOP_K=5
CHAT_HISTORY_MESSAGE_LIMIT=10
```

Conversational Q&A, clause extraction, summaries, and single-turn answers use the configured `ANSWER_API_KEY` and `ANSWER_MODEL`. Chat defaults to retrieving 10 fused results, sending up to 5 evidence chunks to the model, and including 10 recent messages for follow-up context. For hybrid retrieval, the current RRF retriever fetches up to 20 candidates from each component before fusion.

Note: modern Supabase projects normally use JWKS/RS256 verification and do not require `SUPABASE_JWT_SECRET`. The service-role key must never be exposed to the browser. The frontend should only use non-sensitive client-facing configuration.

Keep `OPENROUTER_API_KEY` in the backend environment only. Processing sends extracted document text to the selected OpenRouter embedding model. Document search and Q&A use `OPENROUTER_API_KEY` for query embeddings and `ANSWER_API_KEY` for generated answers. Document summarization and clause extraction use `ANSWER_API_KEY` only.

## Frontend setup

1. Install dependencies:

```bash
cd frontend
npm install
```

2. Copy the example environment file:

```bash
cp .env.example .env
```

3. Start the Vite dev server:

```bash
cd frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

Default frontend config uses:

```env
VITE_API_BASE_URL=http://127.0.0.1:8000
VITE_SUPABASE_URL=https://<project-ref>.supabase.co
VITE_SUPABASE_ANON_KEY=<public-anon-key>
```

The frontend uses only the public Supabase anon key for user sign-in; never set `SUPABASE_SERVICE_ROLE_KEY` or provider API keys in `VITE_*` variables. Sign in with an existing Supabase Auth user. Document upload invokes the backend upload endpoint and then processing endpoint; if processing is unavailable, the uploaded document remains visible with its current status and can be retried.

## Test commands

Backend tests:

```bash
cd backend
source ../.venv/Scripts/activate
PYTHONPATH=. pytest app/tests -q
```

Opt-in Supabase integration tests (use the configured Supabase database and private Storage bucket; temporary test rows and objects are cleaned up):

```bash
RUN_SUPABASE_INTEGRATION=1 PYTHONPATH=. pytest app/tests/test_pgvector_integration.py -q
```

Frontend tests:

```bash
cd frontend
npm test -- --run
```

## Security assumptions and current status

- Supabase Auth owns user credential management.
- The backend must verify Supabase-issued JWTs before trusting a user identity.
- Database ownership and RLS policies are designed to prevent cross-user access when requests run under a user-scoped role.
- A privileged database role can bypass RLS; therefore the backend must still enforce ownership-aware service logic when using privileged credentials.
- Protected upload, processing, search, answer, summary, extraction, and chat requests verify Supabase JWTs and derive ownership from the verified `sub` claim.
- Direct SQL uses a privileged database connection, so repository operations explicitly scope document access by both document ID and authenticated owner ID rather than relying only on RLS.

## API documentation

- API contract: `docs/api-contract.md`
- Architecture: `docs/architecture.md`
- Database design: `docs/database-design.md`
- Day 4 chunking and embeddings: `docs/day4-chunking-embeddings.md`
- Day 5 retrieval evaluation: `docs/day5-retrieval-eval.md`
- Day 7 fine-print and clause extraction: `docs/day7-clause-extraction.md`
- Day 8 conversational document Q&A: `docs/day8-conversational-qa.md`
- Day 9 frontend document workspace: `docs/day9-document-workspace.md`
- Troubleshooting history: `docs/issues-and-discoveries.md`
- Decisions: `docs/decisions.md`
- Health endpoint contract: `GET /api/v1/health`
- Database health endpoint: `GET /api/v1/db-health`
- Swagger docs: `http://127.0.0.1:8000/docs`

## Future phases

Advanced reranking, a full evidence viewer, evaluation, and production deployment and monitoring remain future work. Scanned-document OCR is not implemented; documents without extractable text cannot currently be processed.
