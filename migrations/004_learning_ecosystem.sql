-- R5 Multi-User Learning Ecosystem & Faculty Examinations
CREATE TABLE IF NOT EXISTS public.resident_profiles (
    user_id VARCHAR(36) PRIMARY KEY,
    display_name VARCHAR(120) NOT NULL DEFAULT '',
    institution VARCHAR(160) DEFAULT '',
    specialty VARCHAR(100) DEFAULT 'Orthopaedics',
    training_level VARCHAR(30) DEFAULT 'FCPS',
    training_year INTEGER DEFAULT 1,
    avatar_url TEXT DEFAULT '',
    leaderboard_opt_in BOOLEAN DEFAULT FALSE,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.study_groups (
    id VARCHAR(36) PRIMARY KEY,
    name VARCHAR(150) NOT NULL,
    description TEXT DEFAULT '',
    institution VARCHAR(160) DEFAULT '',
    invite_code VARCHAR(24) UNIQUE NOT NULL,
    created_by VARCHAR(36) NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.study_group_members (
    id VARCHAR(36) PRIMARY KEY,
    group_id VARCHAR(36) NOT NULL REFERENCES public.study_groups(id) ON DELETE CASCADE,
    user_id VARCHAR(36) NOT NULL,
    role VARCHAR(20) NOT NULL DEFAULT 'MEMBER',
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    joined_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(group_id, user_id)
);

CREATE TABLE IF NOT EXISTS public.study_group_collections (
    id VARCHAR(36) PRIMARY KEY,
    group_id VARCHAR(36) NOT NULL REFERENCES public.study_groups(id) ON DELETE CASCADE,
    collection_id VARCHAR(36) NOT NULL,
    shared_by VARCHAR(36) NOT NULL,
    shared_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(group_id, collection_id)
);

CREATE TABLE IF NOT EXISTS public.faculty_exams (
    id VARCHAR(36) PRIMARY KEY,
    title VARCHAR(200) NOT NULL,
    description TEXT DEFAULT '',
    created_by VARCHAR(36) NOT NULL,
    duration_minutes INTEGER NOT NULL DEFAULT 60,
    starts_at TIMESTAMPTZ NOT NULL,
    ends_at TIMESTAMPTZ NOT NULL,
    mcq_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_published BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.faculty_exam_assignments (
    id VARCHAR(36) PRIMARY KEY,
    exam_id VARCHAR(36) NOT NULL REFERENCES public.faculty_exams(id) ON DELETE CASCADE,
    target_type VARCHAR(20) NOT NULL,
    target_id VARCHAR(36) NOT NULL,
    assigned_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(exam_id, target_type, target_id)
);

CREATE TABLE IF NOT EXISTS public.faculty_exam_submissions (
    id VARCHAR(36) PRIMARY KEY,
    exam_id VARCHAR(36) NOT NULL REFERENCES public.faculty_exams(id) ON DELETE CASCADE,
    user_id VARCHAR(36) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'IN_PROGRESS',
    answers JSONB DEFAULT '{}'::jsonb,
    score INTEGER DEFAULT 0,
    total_questions INTEGER DEFAULT 0,
    started_at TIMESTAMPTZ DEFAULT NOW(),
    submitted_at TIMESTAMPTZ NULL,
    UNIQUE(exam_id, user_id)
);

CREATE TABLE IF NOT EXISTS public.mcq_discussions (
    id VARCHAR(36) PRIMARY KEY,
    mcq_id VARCHAR(36) NOT NULL,
    parent_id VARCHAR(36) NULL REFERENCES public.mcq_discussions(id) ON DELETE CASCADE,
    user_id VARCHAR(36) NOT NULL,
    author_name VARCHAR(120) DEFAULT 'Resident',
    body TEXT NOT NULL,
    reference_citation TEXT DEFAULT '',
    is_hidden BOOLEAN DEFAULT FALSE,
    is_pinned BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.discussion_reports (
    id VARCHAR(36) PRIMARY KEY,
    discussion_id VARCHAR(36) NOT NULL REFERENCES public.mcq_discussions(id) ON DELETE CASCADE,
    reported_by VARCHAR(36) NOT NULL,
    reason VARCHAR(255) NOT NULL,
    status VARCHAR(20) DEFAULT 'OPEN',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_sg_members_user ON public.study_group_members(user_id, status);
CREATE INDEX IF NOT EXISTS idx_fexam_window ON public.faculty_exams(starts_at, ends_at);
CREATE INDEX IF NOT EXISTS idx_fexam_sub_exam ON public.faculty_exam_submissions(exam_id, status);
CREATE INDEX IF NOT EXISTS idx_mcq_disc_mcq ON public.mcq_discussions(mcq_id, created_at);

ALTER TABLE public.resident_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.study_groups ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.study_group_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.study_group_collections ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.faculty_exams ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.faculty_exam_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.faculty_exam_submissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.mcq_discussions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.discussion_reports ENABLE ROW LEVEL SECURITY;

DO $$
DECLARE tbl TEXT;
BEGIN
    FOR tbl IN SELECT unnest(ARRAY[
        'resident_profiles','study_groups','study_group_members','study_group_collections',
        'faculty_exams','faculty_exam_assignments','faculty_exam_submissions',
        'mcq_discussions','discussion_reports'
    ]) LOOP
        EXECUTE format('DROP POLICY IF EXISTS r5_select_%I ON public.%I', tbl, tbl);
        EXECUTE format('CREATE POLICY r5_select_%I ON public.%I FOR SELECT USING (true)', tbl, tbl);
        EXECUTE format('DROP POLICY IF EXISTS r5_modify_%I ON public.%I', tbl, tbl);
        EXECUTE format(
            'CREATE POLICY r5_modify_%I ON public.%I FOR ALL USING (coalesce(nullif(current_setting(''app.user_id'', true), ''''), auth.uid()::text) IS NOT NULL)',
            tbl, tbl
        );
    END LOOP;
END $$;
