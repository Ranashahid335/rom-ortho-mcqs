CREATE TABLE IF NOT EXISTS public.specialized_modules (
    id VARCHAR(36) PRIMARY KEY,
    mode VARCHAR(32) NOT NULL,
    title VARCHAR(200) NOT NULL,
    category VARCHAR(100) DEFAULT 'General Orthopaedics',
    difficulty VARCHAR(20) DEFAULT 'Medium',
    image_url TEXT DEFAULT '',
    structured_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    reference_book VARCHAR(200) DEFAULT '',
    is_published BOOLEAN DEFAULT TRUE,
    created_by VARCHAR(36) DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS public.specialized_attempts (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL,
    module_id VARCHAR(36) NULL,
    mode VARCHAR(32) NOT NULL,
    score INTEGER DEFAULT 0,
    total_steps INTEGER DEFAULT 1,
    responses JSONB DEFAULT '{}'::jsonb,
    completed_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_spec_mod_mode ON public.specialized_modules(mode, is_published);
CREATE INDEX IF NOT EXISTS idx_spec_att_user ON public.specialized_attempts(user_id, completed_at DESC);
