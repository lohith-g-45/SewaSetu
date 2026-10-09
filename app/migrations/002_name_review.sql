-- 002_name_review.sql — non-destructive flags for names damaged by the old
-- byte-truncating sanitize(). Adds columns only; never changes a name here.
ALTER TABLE applications ADD COLUMN IF NOT EXISTS name_review BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE applications ADD COLUMN IF NOT EXISTS name_review_reason VARCHAR(40);
