BEGIN;

ALTER TABLE public.documents
    DROP CONSTRAINT IF EXISTS documents_status_check;

ALTER TABLE public.documents
    ADD CONSTRAINT documents_status_check
    CHECK (status IN ('uploaded', 'processing', 'ready', 'failed', 'deleting'));

ALTER TABLE public.document_analysis_cache
    ADD COLUMN IF NOT EXISTS model_id TEXT NOT NULL DEFAULT 'unknown';

ALTER TABLE public.document_analysis_cache
    ADD COLUMN IF NOT EXISTS generation_config JSONB NOT NULL DEFAULT '{}'::jsonb;

COMMIT;
