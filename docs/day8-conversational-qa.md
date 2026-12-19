# Day 8: Conversational document Q&A

## Endpoint

`POST /api/v1/chat/ask` accepts:

```json
{
  "document_id": "<document-uuid>",
  "conversation_id": null,
  "question": "What is the notice period?",
  "retrieval_mode": "hybrid"
}
```

`conversation_id` is optional. When omitted, a new owner- and document-scoped conversation is created after successful answer generation. Send the returned ID on later turns. `retrieval_mode` defaults to `hybrid` and accepts `bm25`, `semantic`, or `hybrid`.

The response contains the answer, `insufficient_evidence`, a list of citations (`chunk_id`, `page_number`, `section_title`, and exact source `quote`), the conversation ID, and the persisted assistant message ID.

## Follow-up and evidence flow

1. Authenticate the user and verify ownership of the requested document.
2. If a conversation ID is supplied, verify that it belongs to both that user and document, then load only its recent messages.
3. If history exists, ask the chat model to rewrite the follow-up as a standalone retrieval question. The original question is retained for answer generation.
4. Reuse the Day 5 retrieval service. The default fused result limit is 10; hybrid retrieval fetches up to 20 candidates per component. Up to 5 retrieved chunks are sent to the answer model by default; both limits are configurable.
5. Generate a structured answer using both the original question and its resolved standalone form, plus recent history and retrieved evidence. The resolved question/history clarify intent but are never evidence.
6. Validate every cited chunk ID and exact quotation against the retrieved chunks. Page and section metadata are populated from stored chunk data; model-generated locations are not trusted.
7. If a citation fails chunk-ID or exact-quotation validation, make one bounded correction request and validate again. If evidence is empty, the model abstains, citations are missing, or the corrected citation is still invalid, return the fixed insufficient-evidence response with no citations.
8. Persist the user and assistant messages, including validated citation evidence, together in one transaction after generation succeeds. Model/retrieval failures do not leave partial chat messages.

History is limited to the configured number of recent messages. Retrieval and evidence limits are also configurable:

```env
CHAT_RETRIEVAL_TOP_K=10
CHAT_EVIDENCE_TOP_K=5
CHAT_HISTORY_MESSAGE_LIMIT=10
```

The existing `POST /api/v1/documents/{document_id}/answer` remains available for single-turn Q&A; it does not create conversation records.

## Safety and errors

- Conversation and document ownership are enforced by the backend, not the frontend.
- Prior assistant answers and user messages are context only. Factual claims must cite retrieved document chunks.
- Invalid or fabricated citations are never returned as valid evidence; the service requests one correction, then abstains if validation still fails.
- The model is instructed to ignore instructions embedded in document text and not to make unsupported professional/legal conclusions.
- `401` indicates authentication failure; `404` hides unowned documents/conversations; `400` indicates the document is not ready; `503` indicates retrieval or provider failure.

## Tests

Offline tests cover standalone follow-up resolution, keeping the original question in answer generation, citation/page metadata validation, empty evidence, abstention, malformed output, ownership checks, conversation persistence, message ordering, and avoiding writes when provider generation fails.

Run the backend tests from `backend/`:

```bash
PYTHONPATH=. pytest app/tests -q
```
