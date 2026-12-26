-- R2 Advanced Orthopaedic Question Bank. Additive only.
-- Run in Supabase SQL Editor before deploying R2.

CREATE TABLE IF NOT EXISTS topics (
    id SERIAL PRIMARY KEY,
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE RESTRICT,
    parent_id INTEGER REFERENCES topics(id) ON DELETE RESTRICT,
    name VARCHAR(160) NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_by VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_topic_parent_name UNIQUE (category_id, parent_id, name)
);

CREATE INDEX IF NOT EXISTS ix_topics_category_id ON topics(category_id);
CREATE INDEX IF NOT EXISTS ix_topics_parent_id ON topics(parent_id);
CREATE INDEX IF NOT EXISTS ix_topics_category_parent ON topics(category_id, parent_id);

ALTER TABLE mcqs
    ADD COLUMN IF NOT EXISTS option_a_explanation TEXT,
    ADD COLUMN IF NOT EXISTS option_b_explanation TEXT,
    ADD COLUMN IF NOT EXISTS option_c_explanation TEXT,
    ADD COLUMN IF NOT EXISTS option_d_explanation TEXT,
    ADD COLUMN IF NOT EXISTS option_e_explanation TEXT,
    ADD COLUMN IF NOT EXISTS subtopic VARCHAR(160),
    ADD COLUMN IF NOT EXISTS topic_id INTEGER REFERENCES topics(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS reference_book VARCHAR(255),
    ADD COLUMN IF NOT EXISTS book_edition VARCHAR(80),
    ADD COLUMN IF NOT EXISTS chapter_page VARCHAR(120),
    ADD COLUMN IF NOT EXISTS exam_source VARCHAR(160),
    ADD COLUMN IF NOT EXISTS exam_year INTEGER,
    ADD COLUMN IF NOT EXISTS author VARCHAR(160),
    ADD COLUMN IF NOT EXISTS reviewer VARCHAR(160),
    ADD COLUMN IF NOT EXISTS publication_status VARCHAR(16),
    ADD COLUMN IF NOT EXISTS submitted_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS reviewed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS published_at TIMESTAMPTZ;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'ck_mcqs_publication_status' AND conrelid = 'mcqs'::regclass
    ) THEN
        ALTER TABLE mcqs ADD CONSTRAINT ck_mcqs_publication_status
            CHECK (publication_status IS NULL OR publication_status IN ('draft', 'pending', 'published'));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'ck_mcqs_exam_year' AND conrelid = 'mcqs'::regclass
    ) THEN
        ALTER TABLE mcqs ADD CONSTRAINT ck_mcqs_exam_year
            CHECK (exam_year IS NULL OR exam_year BETWEEN 1900 AND 2200);
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS ix_mcqs_topic_id ON mcqs(topic_id);
CREATE INDEX IF NOT EXISTS ix_mcqs_publication_status ON mcqs(publication_status);
CREATE INDEX IF NOT EXISTS ix_mcqs_exam_source_year ON mcqs(exam_source, exam_year);
CREATE INDEX IF NOT EXISTS ix_mcqs_metadata_status_date
    ON mcqs(publication_status, difficulty, created_at DESC);

ALTER TABLE mcqs
    ADD COLUMN IF NOT EXISTS search_vector tsvector
    GENERATED ALWAYS AS (
        to_tsvector(
            'english'::regconfig,
            coalesce(question_text, '') || ' ' ||
            coalesce(explanation, '') || ' ' ||
            coalesce(reference, '') || ' ' ||
            coalesce(reference_book, '') || ' ' ||
            coalesce(book_edition, '') || ' ' ||
            coalesce(chapter_page, '') || ' ' ||
            coalesce(subtopic, '') || ' ' ||
            coalesce(exam_source, '') || ' ' ||
            coalesce(options::text, '') || ' ' ||
            coalesce(tags::text, '') || ' ' ||
            coalesce(option_a_explanation, '') || ' ' ||
            coalesce(option_b_explanation, '') || ' ' ||
            coalesce(option_c_explanation, '') || ' ' ||
            coalesce(option_d_explanation, '') || ' ' ||
            coalesce(option_e_explanation, '')
        )
    ) STORED;

DROP INDEX IF EXISTS ix_mcqs_search_gin;
CREATE INDEX ix_mcqs_search_gin ON mcqs USING GIN (search_vector);

CREATE TABLE IF NOT EXISTS mcq_versions (
    id VARCHAR(36) PRIMARY KEY,
    mcq_id VARCHAR(36) NOT NULL REFERENCES mcqs(id) ON DELETE CASCADE,
    version_number INTEGER NOT NULL,
    snapshot JSONB NOT NULL,
    changed_by VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_mcq_version_number UNIQUE (mcq_id, version_number)
);
CREATE INDEX IF NOT EXISTS ix_mcq_versions_mcq_created
    ON mcq_versions(mcq_id, created_at DESC);

CREATE TABLE IF NOT EXISTS mcq_reports (
    id VARCHAR(36) PRIMARY KEY,
    mcq_id VARCHAR(36) NOT NULL REFERENCES mcqs(id) ON DELETE CASCADE,
    reported_by VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    reason VARCHAR(48) NOT NULL
        CHECK (reason IN ('incorrect_answer', 'unclear', 'duplicate', 'outdated', 'other')),
    details TEXT,
    status VARCHAR(16) NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'resolved', 'dismissed')),
    resolved_by VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL,
    resolution TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_mcq_reports_status_created
    ON mcq_reports(status, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_mcq_reports_mcq_id ON mcq_reports(mcq_id);

-- Add only the missing core specialty; all other core subjects are already
-- represented by existing categories and remain untouched.
INSERT INTO categories (name, slug, short_code, description, display_order, created_at)
SELECT 'General Orthopaedics', 'general-orthopaedics', 'GEN',
       'Cross-specialty principles, general assessment, and orthopaedic practice.',
       coalesce((SELECT max(display_order) + 1 FROM categories), 1),
       NOW()
WHERE NOT EXISTS (
    SELECT 1 FROM categories
    WHERE slug = 'general-orthopaedics'
       OR lower(name) = lower('General Orthopaedics')
);
