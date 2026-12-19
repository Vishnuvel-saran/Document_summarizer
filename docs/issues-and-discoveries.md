# Issues and discoveries

Use this file as the running engineering log for concrete issues, how they were diagnosed, what changed, what was rolled back, and what remains to verify. Never put passwords, access tokens, service-role keys, database URLs, or other secrets here.

## 2026-10-14: Day 3 document upload and Supabase integration

### Core issue

The authenticated PDF upload initially failed at several stages, and its first `201 Created` response did not mean the entire persistence path was durable. The request successfully wrote the original PDF to Supabase Storage, but the `public.documents` metadata row was later confirmed missing.

### Errors and observations

- `404 Not Found` on port `8000`: the process then serving that port had only the health and DB-health routes registered. The current app source included `POST /api/v1/documents`; starting it on port `8001` provided a known-current server. Port `8000` later served the upload route too.
- `401 Invalid or expired JWT`: the Bash token was at first pasted incorrectly, then safe server logs identified additional configuration/validation failures: malformed Supabase URL caused `PyJWKClientConnectionError`; missing crypto support prevented ES256 key parsing; and missing expected audience caused `InvalidAudienceError`.
- `400 The PDF does not contain any extractable text`: the test PDF was scanned, with six pages, zero embedded text on every page, and one image per page. OCR is not part of the current parser.
- `500 Document upload failed`: the Supabase project had no Storage buckets. The database health endpoint independently returned `200`.
- `201 Created`: the API returned a successful upload response and the `sample.pdf` object was confirmed in the `documents` Storage bucket. A read-only query for the returned document ID found no corresponding database row.

### Diagnosis methods

- Checked `GET /api/v1/health` and `/openapi.json` to distinguish a running server from a process that had registered the document route.
- Read Uvicorn logs after adding safe diagnostics that log only JWT exception classes, never bearer values.
- Queried the public JWKS endpoint and confirmed it was reachable and included the ES256 signing key.
- Checked runtime configuration without printing credential values; the configured Supabase URL had been malformed as `s:/http/...`.
- Queried `/api/v1/db-health`, listed Storage bucket names, and used a read-only SQL query to verify whether upload metadata persisted.
- Inspected the PDF's page text and image counts with PyMuPDF.
- Ran focused and full backend pytest suites.

### Changes made

- `backend/.env`: corrected `SUPABASE_URL` to an HTTPS URL. This file is local configuration and must remain untracked; do not copy its secrets into this log.
- `backend/app/core/config.py`: corrected `.env` loading to target `backend/.env` directly instead of relying on import order.
- `backend/requirements.txt`: changed PyJWT to include its `crypto` extra so ES256 keys can be parsed.
- `backend/app/auth.py`: allowed ES256 and RS256 JWKS signing keys, required Supabase's `authenticated` audience, and added safe logging of the JWT validation exception class.
- Supabase project setup: created the private `documents` Storage bucket; the service writes user-scoped paths beneath it.
- `backend/app/db.py`: changed `db_session()` from `engine.connect()` to `engine.begin()` so successful writes commit when the context exits.
- `backend/app/tests/test_auth.py` and `backend/app/tests/test_db_health.py`: added coverage for the accepted JWT algorithms/audience and successful DB transaction commit.

### Verification

- Direct Python JWKS retrieval succeeded and parsed the project's ES256 key.
- Focused database tests: `4 passed`.
- Full backend tests after the transaction fix: `11 passed` (six dependency deprecation warnings).
- Live upload before the transaction fix: Storage object exists; metadata row absent.
- The metadata row from the successful upload was repaired using its known Storage path and returned document ID; a subsequent read confirmed the row exists. A new authenticated upload after the transaction fix was not separately run.

### Changes reverted

- No intentional code changes from this investigation were reverted.
- Existing user changes and unrelated untracked files were left untouched.

### Security note

Bearer tokens and a test user's password were pasted into terminal/chat context during debugging. Rotate the test user's password and revoke existing sessions; use a newly issued access token for further tests. Never store those values in this file.

## 2026-10-14: Day 4 chunking, OpenRouter embeddings, and pgvector

### Core issue

The Day 3 extraction and upload path existed, but chunks were not generated, no embedding provider was selected, and the live `document_chunks` table had no vector/provenance fields. DOCX parsing also emitted all paragraphs before all tables, losing body order.

### Diagnosis and provider selection

- Inspected Git status/history, installed packages, parser contract, upload/storage/auth code, initial migration, and actual Supabase constraints.
- Queried Supabase: the existing `(document_id, chunk_index)` unique constraint and cascading foreign key were present; `vector` was absent. The vector extension was available at version `0.8.2`.
- Repaired and verified the previously missing Day 3 metadata row; the earlier `201` had proven the Storage write, not durable metadata persistence. The DB session transaction behavior was corrected and covered by a regression test.
- Added an interleaved DOCX paragraph/table test; it failed before the parser was changed to traverse body XML order, then passed.
- User selected OpenRouter. Official OpenRouter docs verify `POST https://openrouter.ai/api/v1/embeddings`, batched text inputs, the model ID `openai/text-embedding-3-small`, 8192 context length, and catalog prompt pricing of `$0.02 / 1M` tokens as checked on 2026-10-14. Account credits/entitlement were not inspected.
- OpenRouter's docs/catalog do not state the output dimension or document a `dimensions` request parameter. The implementation expects the upstream OpenAI model's default 1536 dimensions and validates responses; a live OpenRouter response has not verified this assumption.
- The provider uses LangChain `OpenAIEmbeddings` only as an OpenAI-compatible HTTP client, with `base_url=https://openrouter.ai/api/v1`; requests route to OpenRouter, not directly to OpenAI.
- No `OPENROUTER_API_KEY` is configured. Real provider output, account entitlement, and billing behavior were not exercised.

### Changes made

- Added tokenizer-backed structure-aware chunking with configurable 500/75/700 token target/overlap/maximum settings and `cl100k_base` counts.
- Added chunk provenance for ordered source blocks, headings/sections, tables, page ranges, token-count method, and deterministic content hashes.
- Added a LangChain OpenAI-compatible embedding client routed to OpenRouter with 32-text batches, a 30-second timeout, two SDK retries, 8192-token input validation, dimension/finiteness/count checks, and sanitized failures.
- Added migration `backend/migrations/002_chunk_embeddings.sql` for pgvector `vector(1536)`, provenance columns, and processing fingerprint/model/error fields. No ANN index was added. Migration was applied live to Supabase.
- Added owner-scoped chunk repository and transactionally replaceable chunk sets; remote embeddings are generated before opening the replacement transaction.
- Added private Storage download and the authenticated processing endpoint/service. It reuses the Day 3 parser and rejects cross-owner access.
- Added fingerprint-based reprocessing skip and sanitized failure status handling.

### Verification

- Full backend suite after the OpenRouter change: `30 passed, 2 skipped` (the skipped tests require explicit live integration opt-in).
- Opt-in live Supabase integration: `2 passed`; it uploaded a temporary synthetic PDF to the private bucket, downloaded it, parsed/chunked it, persisted deterministic stub vectors/provenance to pgvector, confirmed unchanged reprocessing skips embeddings, and cleaned up the temporary row/object.
- Unit tests mock the LangChain embedding client and validate OpenRouter base URL/model configuration, batching, model/vector checks, and sanitized failures.
- Real OpenRouter embeddings remain unverified because `OPENROUTER_API_KEY` is absent.
- At this Day 4 checkpoint, retrieval/search, OCR, ANN indexing, and frontend processing UI remained deferred. Retrieval/search were implemented in later phases; OCR, ANN indexing, and frontend processing UI remain future work.

### Changes reverted

- No Day 4 changes were intentionally reverted. Existing user modifications and unrelated untracked files were preserved.

## 2026-11-03: Day 5 – Supabase direct DB connection broken by IPv6 migration

### Core issue

The direct PostgreSQL connection to Supabase (`db.<project-ref>.supabase.co`, port `5432`) worked during Day 2–4 but failed with `[Errno 11001] getaddrinfo failed` on Day 5. No application code or credentials had changed.

### Errors and observations

- `sqlalchemy.exc.OperationalError: (psycopg.OperationalError) [Errno 11001] getaddrinfo failed` — raised at engine connect time, not at query execution. This error class means the OS could not resolve the hostname to a usable socket address before a TCP connection was even attempted.
- `Resolve-DnsName db.<project-ref>.supabase.co -Type A` returned only an `SOA` record — no IPv4 `A` record exists for that hostname any more.
- `Resolve-DnsName db.<project-ref>.supabase.co -Type AAAA` returned a valid IPv6 address (`2406:da1a:b00:…`).
- `Test-NetConnection -Port 5432` to the same host returned `False` — the current network cannot reach the Supabase direct host over IPv6 on port 5432.
- `socket.getaddrinfo('db.<project-ref>.supabase.co', 5432)` raised the same error from within the `.venv` Python process, confirming the failure is at the OS resolver layer, not inside SQLAlchemy or psycopg.
- `socket.getaddrinfo('aws-0-ap-south-1.pooler.supabase.com', 6543)` resolved successfully to two IPv4 addresses (`65.0.195.55`, `3.111.105.85`).

### Root cause

**Supabase migrated direct database connections to IPv6-only** between October and November 2026. The project's direct connection hostname (`db.<project-ref>.supabase.co`) no longer publishes an IPv4 A record. The current machine and/or network have no outbound IPv6 connectivity to the Supabase region, so the hostname is unresolvable and every connection attempt fails immediately.

This is a Supabase infrastructure change, not an application bug. The code, `DATABASE_URL` format, credentials, and psycopg driver are all correct.

### Diagnosis methods

- Compared `Resolve-DnsName` A vs AAAA record responses to confirm the hostname dropped its IPv4 record.
- Used `socket.getaddrinfo` inside the virtual environment to confirm the failure is at OS level, not a library issue.
- Tested the Supabase connection pooler hostname to confirm it still resolves to IPv4 addresses.
- Ran the full test suite (68/68 passed) to confirm no application code regression — the failure is purely environmental.

### Changes made

- `backend/.env`: changed `DATABASE_URL` from the direct connection URL (`db.<project-ref>.supabase.co`, port `5432`, user `postgres`) to the Supabase Supavisor connection pooler URL (`aws-0-ap-south-1.pooler.supabase.com`, port `6543`, user `postgres.<project-ref>`). The password and database name are unchanged. `sslmode=require` is preserved.
- `backend/requirements.txt`: added explicit `openai>=1.54.0` pin. The package was already installed as a transitive dependency of `langchain-openai`, but `services/answer/client.py` imports it directly and it should be pinned.
- `backend/.env`: fixed a missing closing double-quote on `ANSWER_API_KEY` that caused `python-dotenv` to absorb the next two lines (`ANSWER_MODEL`, `ANSWER_MAX_TOKENS`) into the key's value, making both variables invisible to the app.

### Verification

- Re-ran the DB verification script after switching to the pooler URL: connected successfully to PostgreSQL 17.11, confirmed `vector` extension v0.8.2, all public tables, and the full `document_chunks` column set as defined in migrations `001` and `002`.
- Live data confirmed: `1` document row, `1` chunk row with a stored embedding.
- Full test suite: `68 passed` — no regressions.

### Note on HNSW index

The Day 5 spec mentioned adding an HNSW vector index. This project follows the convention of expressing all schema changes through numbered SQL migration files (`backend/migrations/`). The existing migrations (`001`, `002`) intentionally do not include an ANN index, as noted in the Day 4 log. No ad-hoc index was created. If an HNSW index is needed in a future phase, it must be added as `003_hnsw_index.sql` and applied through the migration process — not run as an ad-hoc statement.

### Changes reverted

- No application code changes were reverted. The `.env` changes are local configuration only and are not tracked by Git.

## 2026-12-20: Day 7 clause extraction and Day 8 conversational QA

### Day 7: clause-extraction provider output and evidence validation

- The extraction endpoint returned `502` when a model-generated clause quotation was not present verbatim in its source chunk. This is an evidence-validation failure, not proof that the document has no clauses.
- A later request returned `503` because the provider response did not match the structured output schema.
- The extraction service now makes one bounded retry to correct an inexact quotation and one bounded retry for malformed structured output. It can parse valid JSON surrounded by Markdown fences or prose, but it still rejects fabricated chunk IDs and quotations that do not occur in the source text.
- Importance remains server-classified, and page numbers are read from stored chunk metadata. Retries do not weaken evidence validation.
- The Day 7 route is `POST /api/v1/documents/{document_id}/extract` (not the Day 8 chat route). The extraction contract and behavior are documented in `docs/api-contract.md` and `docs/day7-clause-extraction.md`.

### Day 8: follow-up question returned insufficient evidence

- The first `samp2.pdf` question, asking for the lowest salary-package category, correctly returned `Regular` with a page-1 citation.
- The follow-up, “What are the other packages before it?”, returned the insufficient-evidence response even though page 1 lists `Marquee`, `Super Dream`, `Dream`, then `Regular`.
- The follow-up resolver's standalone question was already used for retrieval, but answer generation received only the original pronoun-based question and recent history. It therefore had to infer the referent again and could abstain.
- Answer generation now receives both the original question and the resolver's standalone question. The original intent and history remain available, while only retrieved document chunks count as evidence. A regression test covers the package-order follow-up.
- The chat implementation is split across `backend/app/schemas/chat.py`, `backend/app/services/qa.py`, `backend/app/repositories/conversation_repository.py`, and `POST /api/v1/chat/ask` in `backend/app/main.py`; `docs/day8-conversational-qa.md` and the API contract describe its request and response.

### Day 8: first-turn package ranking returned insufficient evidence

- A fresh conversation asked which package is second-highest and its LPA range. The endpoint returned `200` with the fixed insufficient-evidence answer.
- Running the local `samp2.pdf` through the same parser and chunker produced five chunks; the explicit `Marquee`, `Super Dream`, `Dream`, and `Regular` ranges are together in the page-1 chunk. Local BM25 ranks that chunk within the configured five-chunk evidence window. This supports that the source contains an answer, but it does not prove which chunks the live database returned.
- The response alone cannot distinguish an empty retrieval result, an explicit model abstention, absent citations, or a rejected citation. The service now logs these outcomes separately (without logging document text or credentials), and the API logs retrieved/evidence chunk counts.
- The answer prompt now permits simple, deterministic comparisons from explicit numeric ranges and ordering in retrieved evidence. A regression test verifies that the stated `10–20 lakh per annum` range can support `Super Dream` as the second-highest category.
- After that prompt/logging update, first-turn questions for the second- and third-highest package and their LPA ranges still returned `200` with the fixed insufficient-evidence answer. The source indicates `Super Dream` (`10–20 lakh per annum`) and `Dream` (`5–10 lakh per annum`), respectively.
- The user supplied the backend warning `Chat answer contained invalid citation evidence`. This confirms retrieval and answer generation ran, but the server rejected at least one model citation because its chunk ID was not in the retrieved set or its quotation was not an exact substring. The warning deliberately does not log the quote or document content, so it does not identify which of those two checks failed.
- The QA service now asks the model once to correct an invalid citation, requiring an exact source substring and a supplied chunk ID. It validates the retry with the same strict checks and abstains if the correction is still invalid. Tests cover successful correction and continued rejection of invalid evidence.
- The subsequent live behavior remains to be verified after restarting the API. Do not copy access tokens into shared logs.

### Day 8: duplicate prepared statement during retrieval

- A fresh `POST /api/v1/chat/ask` request returned `500` while hybrid retrieval was executing a database `SELECT` for the document. The traceback identifies `psycopg.errors.DuplicatePreparedStatement: prepared statement "_pg3_0" already exists`, raised through SQLAlchemy/psycopg before answer generation. This is separate from authentication, document ownership, and answer-model errors.
- The configured Supabase connection uses the transaction pooler. The error is consistent with psycopg's automatic named prepared statements colliding when pooled backend sessions are reused.
- The database engine now passes `connect_args={"prepare_threshold": None}` to psycopg, disabling automatic prepared-statement creation for this pooled connection. This preserves the existing database URL and pooler setup.
- A unit test verifies that the application engine supplies this psycopg option. A successful live Supabase retry is still needed to confirm the diagnosis end to end.

### Verification and next checks

- Day 7 focused extraction tests passed after the bounded retries and evidence-validation changes.
- The full backend suite after the follow-up, package-ranking, citation-retry, and database-engine changes: `123 passed, 3 skipped`.
- The follow-up regression test verifies that the resolved standalone question reaches answer generation. Unit tests verify the psycopg option, but do not exercise Supabase's live transaction pooler.
- After restarting the API with the updated code, check `GET /api/v1/db-health`, then test chat with a newly created conversation. If the prepared-statement error persists, capture the new sanitized traceback and verify which driver/pooler URL the running process actually loaded.
- Revoke any previously exposed Supabase access token and use a newly issued token for manual testing. Never add bearer tokens, passwords, database URLs, or service-role credentials to this log.

