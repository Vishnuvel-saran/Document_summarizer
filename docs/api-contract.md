# API contract

## Initial implemented endpoints

### GET /api/v1/health

Purpose: return the health state of the backend service for local development and environment monitoring.

Successful status code: `200 OK`

Response JSON schema:

```json
{
  "status": "ok",
  "service": "document-intelligence-api"
}
```

Example response:

```json
{
  "status": "ok",
  "service": "document-intelligence-api"
}
```

Expected behavior if the backend is unavailable:

- the frontend should show a backend unavailable state;
- the HTTP request may fail with a network error or connection refused error;
- the client should not crash and should provide a retry mechanism.

### POST /api/v1/documents

Purpose: accept an authenticated PDF or DOCX upload, validate the file size and type, parse text content, and persist the document metadata with a storage path.

Successful status code: `201 Created`

Request type: multipart form-data with a single file field named `file`.

Required auth: Bearer token verified by the Supabase JWT boundary.

Example request:

```bash
curl -X POST http://127.0.0.1:8000/api/v1/documents \
  -H "Authorization: Bearer <jwt>" \
  -F "file=@samp2.pdf"
```

Example response:

```json
{
  "id": "8d68f59b-2eb6-4269-836e-024a4d6f4c67",
  "filename": "sample.pdf",
  "file_type": "pdf",
  "status": "uploaded",
  "storage_path": "user-123/8d68f59b-2eb6-4269-836e-024a4d6f4c67/sample.pdf",
  "extraction": {
    "block_count": 2,
    "warnings": []
  }
}
```

Validation rules:

- only `.pdf` and `.docx` files are accepted;
- files exceeding 15 MB are rejected with `413`;
- empty files are rejected with `400`;
- invalid or unreadable content is rejected with `400`;
- the endpoint requires a valid bearer token.

### POST /api/v1/documents/{document_id}/process

Purpose: process an already uploaded document owned by the authenticated user. The backend downloads the private Storage object, reuses the Day 3 parser, chunks the extraction, generates embeddings through OpenRouter, and atomically replaces the stored chunks and vectors.

Successful status code: `200 OK`

Request body: none.

Required auth: Bearer token verified by the Supabase JWT boundary. Ownership is derived from the verified JWT subject and checked in database queries; the caller cannot provide a `user_id`.

Example response:

```json
{
  "document_id": "b66d5af1-717b-4c12-83ef-5ccb924bdd39",
  "status": "ready",
  "chunk_count": 4,
  "embedding_model": "openai/text-embedding-3-small",
  "skipped": false
}
```

Repeated processing with the same file, chunking settings, model, and dimension skips embedding calls when the stored fingerprint and chunk count still match. Processing requires `OPENROUTER_API_KEY`; if it is not configured, the API returns `503` without changing the document.

Expected failures include `404` when the document is not owned by the caller, `500` for a sanitized processing failure, and `503` when provider configuration is unavailable. A failed run does not replace the last valid chunk set.

## Planned endpoints

### POST /api/v1/documents/{document_id}/chat

Not implemented. Use `POST /api/v1/chat/ask` for persistent conversational Q&A, or `POST /api/v1/documents/{document_id}/answer` for a single-turn answer.

## Implemented document, chat, and analysis endpoints

### GET /api/v1/documents

Purpose: list documents owned by the authenticated user, newest first. The response includes document ID, filename, file type, processing status, created/updated timestamps, and a safe processing error code when available. It never includes the private Storage object path.

Required auth: Bearer token verified by the Supabase JWT boundary. Ownership is derived from the verified token subject.

Successful response:

```json
{
  "documents": [
    {
      "id": "8d68f59b-2eb6-4269-836e-024a4d6f4c67",
      "filename": "agreement.pdf",
      "file_type": "pdf",
      "status": "ready",
      "created_at": "2026-12-20T12:00:00Z",
      "updated_at": "2026-12-20T12:01:00Z",
      "processing_error": null
    }
  ]
}
```

### GET /api/v1/documents/{document_id}

Purpose: return the authenticated user's document metadata and current processing status. An unowned or unknown document returns `404`.

The response fields are the same as one item from `GET /api/v1/documents`. Storage paths and source file bytes are not returned.

### DELETE /api/v1/documents/{document_id}

Purpose: permanently delete a document owned by the authenticated user, its private Storage object, and database records that cascade from the document (including chunks and conversations).

Required auth: Bearer token verified by the Supabase JWT boundary. An unowned or unknown document returns `404`. The backend removes the private Storage object before deleting the owner-scoped database record. If Storage deletion fails, the API returns `503` and keeps the database record.

Successful response: `204 No Content`.

### GET /api/v1/documents/{document_id}/chunks/{chunk_id}

Purpose: return the original stored text and provenance for one chunk, for opening a cited source in the evidence viewer.

Required auth: Bearer token. Both the document and chunk must belong to the authenticated user and the chunk must belong to the requested document; unknown and unauthorized references return `404`.

Successful response:

```json
{
  "chunk_id": "<chunk-id>",
  "document_id": "<document-id>",
  "content": "The original stored chunk text...",
  "page_number": 4,
  "page_start": 4,
  "page_end": 4,
  "section_title": "Termination"
}
```

### GET /api/v1/documents/{document_id}/chat

Purpose: restore the most recently updated conversation for an owned document, including persisted assistant evidence citations. This endpoint does not call the model.

Required auth: Bearer token. An unowned document returns `404`. If no conversation exists, the endpoint returns `{"conversation_id":null,"messages":[]}`. The response includes at most the latest 100 messages in chronological order.

Successful response:

```json
{
  "conversation_id": "<conversation-id>",
  "messages": [
    {
      "id": "<message-id>",
      "role": "assistant",
      "content": "The tenant must give thirty days' written notice.",
      "evidence": [
        {
          "chunk_id": "<chunk-id>",
          "page_number": 4,
          "section_title": "Termination",
          "quote": "thirty days' written notice"
        }
      ],
      "created_at": "2026-12-22T10:01:00Z"
    }
  ]
}
```

### POST /api/v1/chat/ask

Purpose: answer a question about an authenticated user's document, resolve follow-up references from recent conversation history, retrieve document evidence, and persist the user/assistant exchange.

Required auth: Bearer token verified by the Supabase JWT boundary. `document_id` and any supplied `conversation_id` must belong to the authenticated user and the same document. If `conversation_id` is omitted or `null`, the API creates a conversation after answer generation succeeds.

Request:

```json
{
  "document_id": "8d68f59b-2eb6-4269-836e-024a4d6f4c67",
  "conversation_id": null,
  "question": "What is the notice period?",
  "retrieval_mode": "hybrid"
}
```

`retrieval_mode` is optional and defaults to `hybrid`; supported values are `bm25`, `semantic`, and `hybrid`. For follow-ups, send the `conversation_id` returned by the prior response. The resolved standalone question is used for retrieval and passed alongside the original question during answer generation, so history clarifies intent without becoming evidence.

Successful response:

```json
{
  "answer": "The tenant must give thirty days' written notice.",
  "citations": [
    {
      "chunk_id": "<chunk-id>",
      "page_number": 4,
      "section_title": "Termination",
      "quote": "The tenant must give thirty days' written notice."
    }
  ],
  "insufficient_evidence": false,
  "conversation_id": "<conversation-id>",
  "message_id": "<assistant-message-id>"
}
```

The service uses at most the configured recent-message limit as context; history helps resolve follow-ups but is never treated as document evidence. It retrieves the configured number of candidates and sends only the configured evidence limit to the model. Citation chunk IDs and exact quotations are validated against those retrieved chunks, while page and section values come from stored metadata. An invalid citation triggers one bounded correction request; if evidence is missing, the model abstains, citations remain missing, or the correction is still invalid, the API returns the insufficient-evidence response.

After generation, the user message and assistant response (including validated citations in `messages.evidence`) are saved together in one database transaction. A failed provider call does not persist a user or assistant message. The response `message_id` identifies the persisted assistant message. The workspace restores the latest conversation through `GET /api/v1/documents/{document_id}/chat`.

Expected failures include `401` for missing/invalid authentication, `404` for an unowned document or conversation, `400` when the document is not ready, and `503` when embedding retrieval or answer generation is unavailable.

### POST /api/v1/documents/{document_id}/summary

Purpose: generate an owner-scoped hierarchical summary over all ordered chunks of a ready document. The request style is `concise` or `detailed`. Successful responses are cached by document processing fingerprint and style; reprocessing the document invalidates the previous cache.

```json
{"style":"concise"}
```

Successful response:

```json
{
  "document_id":"8d68f59b-2eb6-4269-836e-024a4d6f4c67",
  "style":"concise",
  "executive_summary":"...",
  "findings":[{"text":"...","category":"obligation","evidence":[{"chunk_id":"<chunk-id>","page_number":3,"page_start":3,"page_end":3,"section_title":"Payment Terms"}]}],
  "limitations":["..."],
  "map_group_count":2,
  "reduction_level_count":1
}
```

The backend validates every model-returned chunk ID against the authenticated owner's original authorized chunks. Database metadata replaces any page or section values returned by the model. Unknown evidence IDs fail validation; no summary is accepted with fabricated citations.

### POST /api/v1/documents/{document_id}/extract

Purpose: return structured clause findings for an authenticated user's document. The response includes the category, exact source quotation, plain-language explanation, server-classified importance, source chunk ID, and page number from stored chunk metadata. Successful responses are cached by document processing fingerprint; reprocessing the document invalidates the previous cache.

Request body: none.

Successful response:

```json
{
  "document_id": "8d68f59b-2eb6-4269-836e-024a4d6f4c67",
  "clauses": [
    {
      "category": "termination",
      "title": "Termination notice period",
      "clause_text": "The tenant shall provide thirty days' written notice before terminating the agreement.",
      "explanation": "The tenant must give written notice at least thirty days before termination.",
      "importance": "medium",
      "chunk_id": "<chunk-id>",
      "page_number": 4
    }
  ]
}
```

Only evidence-backed findings are returned. The backend verifies each referenced chunk belongs to the authorized document and that the quotation occurs verbatim in that chunk; page numbers are read from stored metadata, and importance is classified by the server rather than accepted from the model. Documents without usable text or relevant clauses return an empty `clauses` list. Unknown references or non-matching quotations fail validation.

## Remaining planned endpoints

### GET /api/v1/documents/{document_id}/findings

Not implemented. Use `POST /api/v1/documents/{document_id}/extract` for the current cached clause findings.

The frontend is not an authorization boundary; any future endpoint must enforce document ownership in the backend.
