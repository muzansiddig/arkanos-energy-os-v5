-- =====================================================================
-- ARKANOS ENERGY OS v5.0-ENTERPRISE — PostgreSQL 15+ Master Hardening Migration
-- Version: 004_v5_master_hardening_postgres.sql
-- Depends On: 003_v5_financial_engine_hardening_postgres.sql
--
-- Adds:
--   1. Hierarchical Chart of Accounts (`parent_code`) & optional `allowed_currency` restriction on `gl_accounts`
--   2. Transactional Outbox worker columns (`next_attempt_at_utc`, `last_error`, `locked_by`, `locked_until_utc`)
--      and `DEAD_LETTER` status support on `financial_outbox`
-- =====================================================================

BEGIN;

-- 1. Hierarchical COA & Currency Restriction Columns
ALTER TABLE gl_accounts ADD COLUMN IF NOT EXISTS parent_code VARCHAR(16) REFERENCES gl_accounts(code) ON DELETE RESTRICT;
ALTER TABLE gl_accounts ADD COLUMN IF NOT EXISTS allowed_currency VARCHAR(3) REFERENCES currency_registry(code) ON DELETE RESTRICT;

-- 2. Transactional Outbox Retry, Backoff, Locking & Dead-Letter Queue Support
ALTER TABLE financial_outbox ADD COLUMN IF NOT EXISTS next_attempt_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW();
ALTER TABLE financial_outbox ADD COLUMN IF NOT EXISTS last_error TEXT NOT NULL DEFAULT '';
ALTER TABLE financial_outbox ADD COLUMN IF NOT EXISTS locked_by VARCHAR(64) NOT NULL DEFAULT '';
ALTER TABLE financial_outbox ADD COLUMN IF NOT EXISTS locked_until_utc TIMESTAMPTZ;

ALTER TABLE financial_outbox DROP CONSTRAINT IF EXISTS financial_outbox_status_check;
ALTER TABLE financial_outbox ADD CONSTRAINT financial_outbox_status_check
    CHECK (status IN ('PENDING', 'DISPATCHED', 'FAILED', 'DEAD_LETTER'));

CREATE INDEX IF NOT EXISTS ix_fin_outbox_due ON financial_outbox(status, next_attempt_at_utc, id);

-- 3. Data Platform 100% SQLite-to-PostgreSQL Column Parity (Zero-Loss Migration Support)
ALTER TABLE data_sources ADD COLUMN IF NOT EXISTS upstream_origin VARCHAR(120) NOT NULL DEFAULT '';
ALTER TABLE canonical_market_data ADD COLUMN IF NOT EXISTS effective_at TIMESTAMPTZ;
ALTER TABLE canonical_market_data ADD COLUMN IF NOT EXISTS ingested_at_utc TIMESTAMPTZ;
ALTER TABLE canonical_market_data ADD COLUMN IF NOT EXISTS processed_at_utc TIMESTAMPTZ;

INSERT INTO schema_migrations (version, description, checksum, status)
VALUES ('004_v5_master_hardening', 'Master Directive Hardening: Hierarchical COA, Currency Restrictions, Outbox Worker Retry/Backoff/Dead-Letter', 'p0-master-v5.0.4', 'APPLIED')
ON CONFLICT (version) DO NOTHING;

COMMIT;
