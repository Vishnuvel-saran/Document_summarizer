# Day 9: Frontend document workspace

## What is implemented

- Password sign-in, persisted Supabase Auth sessions, refresh-token handling, and sign-out. The UI expects users to already have an account; sign-up and password recovery are not implemented.
- Authenticated API requests attach the current access token. Supabase URL and anon key are public frontend configuration; service-role and model-provider keys remain backend-only.
- Dashboard loads the signed-in user's documents from `GET /api/v1/documents`, shows loading/error/empty states, and reports total and ready counts.
- The dedicated **My Documents** route shows the full owner-scoped library with skeleton loading, a helpful empty state, list refresh, per-document status refresh, and confirmed deletion.
- PDF/DOCX upload validates type and the 15 MiB client-side limit, displays transfer progress, and refreshes the dashboard after success. It invokes the processing endpoint after upload; upload completion and processing completion are distinct.
- Document workspace fetches owner-scoped metadata from `GET /api/v1/documents/{document_id}`, displays processing state, and allows retrying processing. Summary, clause extraction, and chat are available only for documents marked `ready`.
- Backend list/detail/delete endpoints scope document operations to the verified JWT subject. Unknown and unowned document IDs return `404`; storage paths are not exposed in list/detail responses. Deletion removes the private Storage object and cascades to associated chunks and conversations.

## Local run

From `frontend/`, copy `.env.example` to `.env` and configure:

```dotenv
VITE_API_BASE_URL=http://127.0.0.1:8000
VITE_SUPABASE_URL=https://<project-ref>.supabase.co
VITE_SUPABASE_ANON_KEY=<public-anon-key>
```

Start the backend with its own environment configured, then run:

```powershell
npm install
npm run dev
```

Sign in using an existing Supabase Auth user. Upload a PDF or DOCX, wait for processing to reach `ready`, and open the document to access its analysis actions.

## Tests and known limits

Run `npm test -- --run`, `npm run lint`, and `npm run build` in `frontend/`. The component tests cover session-gated dashboard/workspace behavior, upload flow, and rejected file types. Backend ownership and list/detail contracts are covered by `backend/app/tests/test_document_list_api.py`.

The frontend does not provide account registration, password recovery, or a full interactive chat transcript/evidence viewer. Successful summaries and clause extraction results are persisted by the backend and reused until document reprocessing changes its fingerprint. Failed provider responses are not cached and remain retryable. A failed processing request leaves the uploaded record available so processing can be retried from its workspace. Live Supabase authentication, upload, deletion, processing, and model-provider behavior require configured credentials and services and are not demonstrated by the automated frontend tests.

For an existing database, apply `backend/migrations/003_document_analysis_cache.sql` before using persistent analysis caching.
