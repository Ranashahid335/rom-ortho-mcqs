"""Idempotent PostgreSQL schema verification for Sources & References."""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session


_SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS public.mcq_sources (
        id VARCHAR(36) PRIMARY KEY,
        name VARCHAR(160) NOT NULL UNIQUE,
        code VARCHAR(40),
        description TEXT,
        is_active BOOLEAN NOT NULL DEFAULT TRUE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS public.mcq_source_sections (
        id VARCHAR(36) PRIMARY KEY,
        source_id VARCHAR(36) NOT NULL REFERENCES public.mcq_sources(id) ON DELETE CASCADE,
        name VARCHAR(160) NOT NULL,
        sort_order INTEGER NOT NULL DEFAULT 0,
        is_active BOOLEAN NOT NULL DEFAULT TRUE,
        CONSTRAINT uq_mcq_source_section_name UNIQUE (source_id, name)
    )
    """,
    "ALTER TABLE public.mcqs ADD COLUMN IF NOT EXISTS source_id VARCHAR(36)",
    "ALTER TABLE public.mcqs ADD COLUMN IF NOT EXISTS source_section_id VARCHAR(36)",
    "ALTER TABLE public.mcqs ADD COLUMN IF NOT EXISTS reference_detail VARCHAR(255)",
    """
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_mcqs_source_id') THEN
            ALTER TABLE public.mcqs ADD CONSTRAINT fk_mcqs_source_id
                FOREIGN KEY (source_id) REFERENCES public.mcq_sources(id) ON DELETE SET NULL;
        END IF;
        IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_mcqs_source_section_id') THEN
            ALTER TABLE public.mcqs ADD CONSTRAINT fk_mcqs_source_section_id
                FOREIGN KEY (source_section_id) REFERENCES public.mcq_source_sections(id) ON DELETE SET NULL;
        END IF;
    END
    $$
    """,
    "CREATE INDEX IF NOT EXISTS ix_mcq_source_sections_source_id ON public.mcq_source_sections(source_id)",
    "CREATE INDEX IF NOT EXISTS ix_mcqs_source_id ON public.mcqs(source_id)",
    "CREATE INDEX IF NOT EXISTS ix_mcqs_source_section_id ON public.mcqs(source_section_id)",
)


def ensure_source_schema(db: Session) -> None:
    """Create missing source tables/MCQ columns for deployments without migration tooling."""
    for statement in _SCHEMA_STATEMENTS:
        db.execute(text(statement))
    db.commit()
