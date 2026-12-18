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

The following endpoints are intentionally planned for later phases and are not implemented here.

### GET /api/v1/documents

Planned. This endpoint will list documents available to the current user or service context.

### GET /api/v1/documents/{document_id}

Planned. This endpoint will fetch a document record and its current metadata.

### POST /api/v1/documents/{document_id}/chat

Planned. The current grounded question endpoint is `POST /api/v1/documents/{document_id}/answer`.

## Implemented document analysis endpoints

### POST /api/v1/documents/{document_id}/summary

Purpose: generate a transient, owner-scoped hierarchical summary over all ordered chunks of a ready document. The request style is `concise` or `detailed`; summaries are not persisted.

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

Purpose: return transient, structured clause findings for an authenticated user's document. The response includes the category, exact source quotation, plain-language explanation, server-classified importance, source chunk ID, and page number from stored chunk metadata.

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

Not implemented. Use `POST /api/v1/documents/{document_id}/extract` for the current transient clause findings.

Document-specific authorization will be enforced by the backend when these endpoints are implemented. The frontend will not be trusted to enforce document access restrictions.
