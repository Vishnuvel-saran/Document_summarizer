# Day 7: Fine-print and clause extraction

## Purpose

`POST /api/v1/documents/{document_id}/extract` returns structured, transient findings from all stored chunks of an authenticated user's document. Clause extraction is a separate workflow from summarization: it aims to preserve specific source conditions rather than compress the document into a synopsis.

The endpoint has no request body. It verifies document ownership, loads the owner-scoped chunks in document order, and returns a `DocumentExtractionResponse`. No findings are persisted.

## Finding schema

Each item in `clauses` contains:

- `category`: one of `payment`, `termination`, `penalty`, `obligation`, `restriction`, `liability`, `deadline`, `exception`, or `other`;
- `title`: short descriptive label;
- `clause_text`: exact quotation from the source chunk;
- `explanation`: plain-language description, not legal advice;
- `importance`: `low`, `medium`, or `high`, assigned by the backend;
- `chunk_id`: ID of the stored source chunk;
- `page_number`: page metadata stored with that chunk, or `null` when unavailable.

The model is not asked to supply importance or page numbers. The API contract contains the complete response example.

## Processing and evidence validation

1. The route authenticates the user and verifies the document belongs to that user before listing chunks.
2. Empty or whitespace-only chunk sets produce an empty `clauses` list.
3. Chunks are grouped into bounded character-sized model inputs using `SUMMARIZATION_MAP_MAX_CHARS` (default `12000`). Oversized chunk text is split into segments while retaining its source chunk ID.
4. The configured chat model (`ANSWER_MODEL`) receives each group. `ANSWER_API_KEY` is used; embeddings are not used for clause generation.
5. The model response must be valid JSON with a `findings` array and supported category values. Fenced or prose-wrapped JSON is parsed when a valid object can be extracted. One bounded format-correction retry is allowed; persistent malformed output fails rather than becoming an empty result.
6. Every returned chunk ID must be both in the current model input group and in the authorized document's chunk set. The exact quotation must occur in the stored text for that chunk. After a mismatch, the service makes one bounded retry with stricter copy-exact instructions; a second mismatch is rejected.
7. Page numbers are copied from chunk metadata. Identical findings are deduplicated by category, source chunk, and whitespace-normalized quotation; distinct conditions are retained.

The model prompt requires source-grounded extraction, ignores instructions embedded in source text, and prohibits legal advice or enforceability claims.

## Importance classification

Importance indicates practical review significance, not legal risk or enforceability. It is calculated after evidence validation:

- `high`: category is `penalty` or `liability`, or the quotation contains a configured high-significance term such as penalty, fine, forfeiture, indemnification, liability, default, breach, eviction, early termination, liquidated damages, or legal action;
- `medium`: otherwise, category is `payment`, `termination`, `obligation`, `restriction`, `deadline`, or `exception`;
- `low`: otherwise.

These are deterministic heuristics, not legal judgments.

## Errors and limitations

- `401`: missing or invalid authenticated user.
- `404`: document is not available to the authenticated user.
- `502`: model evidence failed chunk/quotation validation; the response and server log identify the safe failure reason (unknown chunk reference or non-matching quotation) without logging source text.
- `503`: answer provider is unconfigured/unavailable or returned invalid structured output.

Extraction can only find text present in the parsed and stored chunks. Scanned PDFs without OCR, missing parser text, and unavailable physical page metadata cannot be recovered by this endpoint. Source document text is sent to the configured chat provider during extraction.

## Tests

The offline extraction tests cover empty input, no findings, multiple clause categories, long-document grouping, malformed model output, fabricated chunk IDs, inexact quotations, server-side importance classification, metadata page numbers, deduplication, authentication, and document ownership.

Run the backend tests from `backend/`:

```bash
PYTHONPATH=. pytest app/tests -q
```
