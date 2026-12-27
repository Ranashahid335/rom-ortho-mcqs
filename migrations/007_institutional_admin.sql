CREATE TABLE IF NOT EXISTS public.audit_logs (
    id VARCHAR(36) PRIMARY KEY,
    actor_id VARCHAR(36) NOT NULL,
    actor_email VARCHAR(160) DEFAULT '',
    action VARCHAR(80) NOT NULL,
    target_type VARCHAR(50) DEFAULT '',
    target_id VARCHAR(36) DEFAULT '',
    institution VARCHAR(160) DEFAULT '',
    details JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
ALTER TABLE public.audit_logs
  ADD COLUMN IF NOT EXISTS actor_email VARCHAR(160) DEFAULT '',
  ADD COLUMN IF NOT EXISTS institution VARCHAR(160) DEFAULT '';

CREATE TABLE IF NOT EXISTS public.institutions (
    id VARCHAR(36) PRIMARY KEY,
    name VARCHAR(160) UNIQUE NOT NULL,
    department VARCHAR(120) DEFAULT 'Orthopaedics',
    code VARCHAR(32) UNIQUE NOT NULL,
    created_by VARCHAR(36) NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.cohort_memberships (
    id VARCHAR(36) PRIMARY KEY,
    institution_id VARCHAR(36) NOT NULL REFERENCES public.institutions(id) ON DELETE CASCADE,
    user_id VARCHAR(36) NOT NULL,
    user_email VARCHAR(160) DEFAULT '',
    cohort_label VARCHAR(80) DEFAULT 'PGY-1',
    role VARCHAR(30) DEFAULT 'READER',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(institution_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_cohort_inst ON public.cohort_memberships(institution_id, cohort_label);
