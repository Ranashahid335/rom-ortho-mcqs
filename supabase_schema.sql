-- ROM – RANA'S Ortho MCQs
-- Standalone PostgreSQL / Supabase schema reference (matches SQLAlchemy ORM models).
-- FastAPI also creates these tables automatically on startup when AUTO_CREATE_TABLES=true.

CREATE TABLE IF NOT EXISTS users (
    id VARCHAR(36) PRIMARY KEY,
    full_name VARCHAR(120) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(32) NOT NULL DEFAULT 'reader'
        CHECK (role IN ('super_admin', 'authorized_editor', 'reader')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    institution VARCHAR(160),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_login_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_users_email ON users(email);
CREATE INDEX IF NOT EXISTS ix_users_role ON users(role);

CREATE TABLE IF NOT EXISTS categories (
    id SERIAL PRIMARY KEY,
    name VARCHAR(120) NOT NULL UNIQUE,
    slug VARCHAR(120) NOT NULL UNIQUE,
    short_code VARCHAR(12) NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    display_order INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS pdf_uploads (
    id VARCHAR(36) PRIMARY KEY,
    filename VARCHAR(255) NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    uploaded_by VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL,
    extraction_method VARCHAR(64) NOT NULL DEFAULT 'pypdf',
    force_ocr BOOLEAN NOT NULL DEFAULT FALSE,
    total_pages INTEGER NOT NULL DEFAULT 0,
    pypdf_pages INTEGER NOT NULL DEFAULT 0,
    ocr_pages INTEGER NOT NULL DEFAULT 0,
    detected_mcq_count INTEGER NOT NULL DEFAULT 0,
    imported_mcq_count INTEGER NOT NULL DEFAULT 0,
    status VARCHAR(32) NOT NULL DEFAULT 'completed',
    error_message TEXT,
    extracted_text_preview TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS mcqs (
    id VARCHAR(36) PRIMARY KEY,
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE RESTRICT,
    question_text TEXT NOT NULL,
    options JSONB NOT NULL,
    correct_option VARCHAR(4) NOT NULL,
    explanation TEXT NOT NULL DEFAULT '',
    reference VARCHAR(255),
    difficulty VARCHAR(16) NOT NULL DEFAULT 'medium'
        CHECK (difficulty IN ('easy', 'medium', 'hard')),
    status VARCHAR(16) NOT NULL DEFAULT 'published'
        CHECK (status IN ('published', 'draft')),
    tags JSONB DEFAULT '[]'::jsonb,
    source_pdf_id VARCHAR(36) REFERENCES pdf_uploads(id) ON DELETE SET NULL,
    created_by VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL,
    updated_by VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_mcqs_cat_status_diff ON mcqs(category_id, status, difficulty);

CREATE TABLE IF NOT EXISTS exam_attempts (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    mode VARCHAR(20) NOT NULL DEFAULT 'mock',
    title VARCHAR(160) NOT NULL DEFAULT 'Ortho Assessment',
    category_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    question_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    total_questions INTEGER NOT NULL DEFAULT 0,
    answered_count INTEGER NOT NULL DEFAULT 0,
    correct_count INTEGER NOT NULL DEFAULT 0,
    score_percent INTEGER NOT NULL DEFAULT 0,
    duration_minutes INTEGER,
    time_spent_seconds INTEGER NOT NULL DEFAULT 0,
    status VARCHAR(20) NOT NULL DEFAULT 'in_progress',
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    submitted_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_exam_attempts_user_id ON exam_attempts(user_id);

CREATE TABLE IF NOT EXISTS exam_answers (
    id VARCHAR(36) PRIMARY KEY,
    attempt_id VARCHAR(36) NOT NULL REFERENCES exam_attempts(id) ON DELETE CASCADE,
    mcq_id VARCHAR(36) NOT NULL REFERENCES mcqs(id) ON DELETE CASCADE,
    selected_option VARCHAR(4),
    is_correct BOOLEAN NOT NULL DEFAULT FALSE,
    is_flagged BOOLEAN NOT NULL DEFAULT FALSE,
    answered_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_attempt_mcq UNIQUE (attempt_id, mcq_id)
);

CREATE TABLE IF NOT EXISTS practice_records (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    mcq_id VARCHAR(36) NOT NULL REFERENCES mcqs(id) ON DELETE CASCADE,
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    selected_option VARCHAR(4) NOT NULL,
    is_correct BOOLEAN NOT NULL,
    answered_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_practice_user_mcq ON practice_records(user_id, mcq_id);

CREATE TABLE IF NOT EXISTS bookmarks (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    mcq_id VARCHAR(36) NOT NULL REFERENCES mcqs(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_user_bookmark_mcq UNIQUE (user_id, mcq_id)
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id VARCHAR(36) PRIMARY KEY,
    actor_id VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL,
    actor_email VARCHAR(255),
    action VARCHAR(80) NOT NULL,
    target_type VARCHAR(48),
    target_id VARCHAR(80),
    details JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_audit_logs_created_at ON audit_logs(created_at DESC);
