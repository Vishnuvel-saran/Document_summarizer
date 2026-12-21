# Document Intelligence frontend

The React/Vite application provides Supabase password sign-in, a document dashboard, PDF/DOCX upload and processing, and an owner-scoped document workspace. The backend remains responsible for authorization, storage access, parsing, and analysis.

## Local setup

1. Copy `.env.example` to `.env` and set `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, and `VITE_API_BASE_URL`. The API URL defaults to `http://127.0.0.1:8000`. These are browser-visible configuration values; never put a Supabase service-role key or model-provider key in the frontend.
2. Ensure the backend is running and configured with its Supabase and model-provider settings.
3. From this directory, install dependencies and start Vite:

```powershell
npm install
npm run dev
```

Sign in with an existing Supabase Auth account. Account registration and password recovery are not implemented.

## Validation

```powershell
npm test -- --run
npm run lint
npm run build
```

Dashboard and workspace operations use the authenticated user's bearer token. Upload success only confirms the source file was uploaded; processing may still be pending or fail, and the workspace exposes analysis actions only when the backend reports `ready`. See [the API contract](../docs/api-contract.md) for routes and response shapes.
