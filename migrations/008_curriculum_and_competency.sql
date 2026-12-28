CREATE TABLE IF NOT EXISTS public.curriculum_documents (
    id VARCHAR(36) PRIMARY KEY,
    program VARCHAR(40) NOT NULL,
    title VARCHAR(200) NOT NULL,
    version_label VARCHAR(80) DEFAULT '',
    verification_status VARCHAR(40) DEFAULT 'PENDING_OFFICIAL_UPLOAD',
    source_note TEXT DEFAULT '',
    uploaded_by VARCHAR(36) DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS public.mcq_curriculum_tags (
    id VARCHAR(36) PRIMARY KEY,
    mcq_id VARCHAR(36) NOT NULL,
    program VARCHAR(40) NOT NULL,
    module_code VARCHAR(80) DEFAULT '',
    topic_label VARCHAR(160) DEFAULT '',
    tagged_by VARCHAR(36) DEFAULT '',
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(mcq_id, program, module_code)
);
CREATE TABLE IF NOT EXISTS public.clinical_competency_logs (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL,
    program VARCHAR(40) DEFAULT 'FCPS-II',
    assessment_type VARCHAR(40) NOT NULL,
    case_title VARCHAR(200) NOT NULL,
    anatomical_region VARCHAR(80) DEFAULT 'General Orthopaedics',
    supervision_level VARCHAR(60) DEFAULT 'Performed under supervision',
    supervisor_name VARCHAR(120) DEFAULT '',
    reflection_notes TEXT DEFAULT '',
    logged_date VARCHAR(20) NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
