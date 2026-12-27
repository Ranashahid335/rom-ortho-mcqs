-- R6 AI Orthopaedic Learning Assistant. Additive and safe to rerun.
-- User IDs are plain VARCHAR(36) by design (no foreign key to users).
CREATE TABLE IF NOT EXISTS public.ai_generations (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL,
    mcq_id VARCHAR(36) NULL,
    tool VARCHAR(40) NOT NULL,
    model VARCHAR(120) NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.ai_suggestions (
    id VARCHAR(36) PRIMARY KEY,
    mcq_id VARCHAR(36) NOT NULL,
    mcq_updated_at VARCHAR(40) NOT NULL DEFAULT '',
    flags JSON NOT NULL,
    rationale TEXT NOT NULL DEFAULT '',
    proposed_changes JSON NOT NULL,
    reference_suggestions JSON NOT NULL,
    model VARCHAR(120) NOT NULL DEFAULT '',
    status VARCHAR(16) NOT NULL DEFAULT 'PENDING',
    created_by VARCHAR(36) NOT NULL,
    reviewed_by VARCHAR(36) NULL,
    review_note TEXT NOT NULL DEFAULT '',
    applied_changes JSON NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    reviewed_at TIMESTAMPTZ NULL
);

CREATE INDEX IF NOT EXISTS idx_ai_generations_user_created ON public.ai_generations(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_ai_generations_tool_mcq ON public.ai_generations(tool, mcq_id);
CREATE INDEX IF NOT EXISTS idx_ai_suggestions_status ON public.ai_suggestions(status, created_at);
CREATE INDEX IF NOT EXISTS idx_ai_suggestions_mcq ON public.ai_suggestions(mcq_id);

-- The app connects as the table owner. RLS with no policies keeps these tables
-- closed to Supabase's public REST roles.
ALTER TABLE public.ai_generations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_suggestions ENABLE ROW LEVEL SECURITY;
