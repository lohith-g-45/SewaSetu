-- 001_hardening.sql — idempotent schema hardening.
-- Safe to run repeatedly and against the existing production database; adds
-- only constraints/columns, never drops or rewrites data.

-- Audit trail for every decision (admin or RTPS-AUTO) and withdrawal.
CREATE TABLE IF NOT EXISTS audit_log (
    id             SERIAL PRIMARY KEY,
    application_id INTEGER,
    action         VARCHAR(40) NOT NULL,
    actor          VARCHAR(80) NOT NULL,
    reason         TEXT,
    at             TIMESTAMP NOT NULL DEFAULT now()
);

-- OTP: single-use + verify-attempt tracking (brute-force defence).
ALTER TABLE otps ADD COLUMN IF NOT EXISTS used     BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE otps ADD COLUMN IF NOT EXISTS attempts INTEGER NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS ix_otps_mobile_created ON otps(mobile, created_at);

-- Status-portal accounts: lockout + transparent rehash bookkeeping.
ALTER TABLE portal_users ADD COLUMN IF NOT EXISTS failed_attempts INTEGER NOT NULL DEFAULT 0;
ALTER TABLE portal_users ADD COLUMN IF NOT EXISTS locked_until    TIMESTAMP;

-- Applications: withdrawal support, uniqueness, and a scan index.
ALTER TABLE applications ADD COLUMN IF NOT EXISTS withdrawn_at TIMESTAMP;
CREATE UNIQUE INDEX IF NOT EXISTS ux_app_no ON applications(application_no);
-- One active application per mobile (a WITHDRAWN one frees the number).
CREATE UNIQUE INDEX IF NOT EXISTS ux_app_mobile_active
    ON applications(mobile) WHERE status <> 'WITHDRAWN';
CREATE INDEX IF NOT EXISTS ix_app_status_submitted ON applications(status, submitted_at);
