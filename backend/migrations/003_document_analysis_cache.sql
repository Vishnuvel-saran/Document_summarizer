BEGIN;

CREATE TABLE IF NOT EXISTS public.document_analysis_cache (
    document_id UUID NOT NULL REFERENCES public.documents(id) ON DELETE CASCADE,
    analysis_type TEXT NOT NULL CHECK (analysis_type IN ('summary', 'extraction')),
    analysis_key TEXT NOT NULL,
    processing_fingerprint TEXT NOT NULL,
    response JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (document_id, analysis_type, analysis_key)
);

ALTER TABLE public.document_analysis_cache ENABLE ROW LEVEL SECURITY;

CREATE POLICY "document_analysis_cache_owner_select"
    ON public.document_analysis_cache
    FOR SELECT
    USING (
        EXISTS (
            SELECT 1
            FROM public.documents d
            WHERE d.id = document_analysis_cache.document_id
              AND d.user_id = auth.uid()
        )
    );

CREATE POLICY "document_analysis_cache_owner_insert"
    ON public.document_analysis_cache
    FOR INSERT
    WITH CHECK (
        EXISTS (
            SELECT 1
            FROM public.documents d
            WHERE d.id = document_analysis_cache.document_id
              AND d.user_id = auth.uid()
        )
    );

CREATE POLICY "document_analysis_cache_owner_update"
    ON public.document_analysis_cache
    FOR UPDATE
    USING (
        EXISTS (
            SELECT 1
            FROM public.documents d
            WHERE d.id = document_analysis_cache.document_id
              AND d.user_id = auth.uid()
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1
            FROM public.documents d
            WHERE d.id = document_analysis_cache.document_id
              AND d.user_id = auth.uid()
        )
    );

CREATE POLICY "document_analysis_cache_owner_delete"
    ON public.document_analysis_cache
    FOR DELETE
    USING (
        EXISTS (
            SELECT 1
            FROM public.documents d
            WHERE d.id = document_analysis_cache.document_id
              AND d.user_id = auth.uid()
        )
    );

COMMIT;
