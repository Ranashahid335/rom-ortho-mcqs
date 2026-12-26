-- R1 Professional Examination Engine. Additive only; existing attempts and
-- MCQ master records remain intact. Run once in Supabase SQL Editor.
ALTER TABLE exam_attempts
    ADD COLUMN IF NOT EXISTS exam_type VARCHAR(32) NOT NULL DEFAULT 'full_mock',
    ADD COLUMN IF NOT EXISTS filter_settings JSON NOT NULL DEFAULT '{}'::json,
    ADD COLUMN IF NOT EXISTS negative_marking_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS negative_marking_value DOUBLE PRECISION NOT NULL DEFAULT 0.25,
    ADD COLUMN IF NOT EXISTS include_attempted BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS incorrect_count INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS unattempted_count INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS total_score DOUBLE PRECISION NOT NULL DEFAULT 0;

ALTER TABLE exam_answers
    ADD COLUMN IF NOT EXISTS option_order JSON NOT NULL DEFAULT '[]'::json,
    ADD COLUMN IF NOT EXISTS question_snapshot JSON,
    ADD COLUMN IF NOT EXISTS awarded_points DOUBLE PRECISION NOT NULL DEFAULT 0;

CREATE INDEX IF NOT EXISTS ix_exam_attempts_user_started
    ON exam_attempts (user_id, started_at DESC);
