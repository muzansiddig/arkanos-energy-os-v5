-- =====================================================================
-- ARKANOS ENERGY OS v5.0-ENTERPRISE — PostgreSQL 15+ Financial Engine Hardening Migration
-- Version: 003_v5_financial_engine_hardening_postgres.sql
-- Depends On: 002_v5_p0_financial_integrity_postgres.sql
--
-- Adds authoritative GL per-account balance architecture & financial engine controls:
--   1. Currency display metadata (`symbol`, `display_format`) on `currency_registry`
--   2. Per-account financial policy, ownership scope & ledger mapping on `payment_accounts`:
--      (`owner_scope`, `gl_account_code`, `allow_negative_balance`, `overdraft_limit_minor`,
--       `opening_balance_policy`)
--   3. Per-account GL attribution (`payment_account_id`) on `gl_journal_lines` so the
--      General Ledger is 100% authoritative for per-account Ledger Balance reconstruction!
--   4. Explicit Holds / Reservations ledger (`account_reservations`)
--   5. Derived Account Balance Projections (`account_balance_projections`) — reconciled
--      against authoritative GL, never treated as independent financial truth
--   6. Idempotent Obligation Settlement Ledger (`financial_settlements`)
--   7. Persistent Reconciliation Runs & Discrepancies (`reconciliation_runs`,
--      `reconciliation_discrepancies`) with resolution lifecycle
-- =====================================================================

BEGIN;

-- 1. Enrich Currency Precision & Display Registry
ALTER TABLE currency_registry ADD COLUMN IF NOT EXISTS symbol VARCHAR(12) NOT NULL DEFAULT '';
ALTER TABLE currency_registry ADD COLUMN IF NOT EXISTS display_format VARCHAR(32) NOT NULL DEFAULT '{amount} {code}';

UPDATE currency_registry SET symbol = '$',   display_format = '${amount} USD'   WHERE code = 'USD';
UPDATE currency_registry SET symbol = 'ر.س', display_format = '{amount} SAR'    WHERE code = 'SAR';
UPDATE currency_registry SET symbol = 'د.إ', display_format = '{amount} AED'    WHERE code = 'AED';
UPDATE currency_registry SET symbol = 'ج.س', display_format = '{amount} SDG'    WHERE code = 'SDG';
UPDATE currency_registry SET symbol = '€',   display_format = '€{amount} EUR'   WHERE code = 'EUR';
UPDATE currency_registry SET symbol = 'د.ك', display_format = '{amount} KWD'    WHERE code = 'KWD';
UPDATE currency_registry SET symbol = 'د.ب', display_format = '{amount} BHD'    WHERE code = 'BHD';
UPDATE currency_registry SET symbol = '¥',   display_format = '¥{amount} JPY'   WHERE code = 'JPY';

-- 2. Account Ownership Scope, Ledger Mapping & Configurable Negative-Balance Policy
ALTER TABLE payment_accounts ADD COLUMN IF NOT EXISTS owner_scope VARCHAR(64) NOT NULL DEFAULT 'ARKANOS_ENERGY';
ALTER TABLE payment_accounts ADD COLUMN IF NOT EXISTS gl_account_code VARCHAR(16) NOT NULL DEFAULT '1000';
ALTER TABLE payment_accounts ADD COLUMN IF NOT EXISTS allow_negative_balance SMALLINT NOT NULL DEFAULT 0 CHECK (allow_negative_balance IN (0, 1));
ALTER TABLE payment_accounts ADD COLUMN IF NOT EXISTS overdraft_limit_minor BIGINT NOT NULL DEFAULT 0 CHECK (overdraft_limit_minor >= 0);
ALTER TABLE payment_accounts ADD COLUMN IF NOT EXISTS opening_balance_policy VARCHAR(32) NOT NULL DEFAULT 'ZERO_LEDGER_DERIVED';

-- Ensure existing LC_FACILITY accounts reflect their configured credit-facility mapping & negative-balance policy
UPDATE payment_accounts
   SET gl_account_code = '2100',
       allow_negative_balance = 1
 WHERE type = 'LC_FACILITY' AND gl_account_code = '1000';

-- 3. Authoritative Per-Account Attribution on General Ledger Lines
ALTER TABLE gl_journal_lines
    ADD COLUMN IF NOT EXISTS payment_account_id BIGINT REFERENCES payment_accounts(id) ON DELETE RESTRICT;
CREATE INDEX IF NOT EXISTS ix_gl_lines_pay_acct ON gl_journal_lines(payment_account_id) WHERE payment_account_id IS NOT NULL;

-- 4. Explicit Holds / Reservations Ledger (Reserved Balance Lifecycle)
CREATE TABLE IF NOT EXISTS account_reservations (
    id BIGSERIAL PRIMARY KEY,
    reservation_ref VARCHAR(64) UNIQUE NOT NULL,
    payment_account_id BIGINT NOT NULL REFERENCES payment_accounts(id) ON DELETE RESTRICT,
    currency VARCHAR(3) NOT NULL REFERENCES currency_registry(code) ON DELETE RESTRICT,
    amount_minor BIGINT NOT NULL CHECK (amount_minor > 0),
    purpose VARCHAR(80) NOT NULL,
    reference_type VARCHAR(40) NOT NULL DEFAULT '',
    reference_id VARCHAR(64) NOT NULL DEFAULT '',
    status VARCHAR(16) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'RELEASED', 'CONSUMED', 'EXPIRED')),
    created_by VARCHAR(64) NOT NULL,
    created_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved_by VARCHAR(64),
    resolved_at_utc TIMESTAMPTZ,
    note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_acct_res_active ON account_reservations(payment_account_id, status);

-- 5. Derived Account Balance Projections (Strictly Derived from Authoritative GL + Active Holds/Pending)
CREATE TABLE IF NOT EXISTS account_balance_projections (
    payment_account_id BIGINT PRIMARY KEY REFERENCES payment_accounts(id) ON DELETE RESTRICT,
    currency VARCHAR(3) NOT NULL REFERENCES currency_registry(code) ON DELETE RESTRICT,
    ledger_balance_minor BIGINT NOT NULL DEFAULT 0,
    reserved_balance_minor BIGINT NOT NULL DEFAULT 0 CHECK (reserved_balance_minor >= 0),
    pending_in_minor BIGINT NOT NULL DEFAULT 0 CHECK (pending_in_minor >= 0),
    pending_out_minor BIGINT NOT NULL DEFAULT 0 CHECK (pending_out_minor >= 0),
    available_balance_minor BIGINT NOT NULL DEFAULT 0,
    last_gl_entry_id BIGINT,
    rebuilt_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    version INTEGER NOT NULL DEFAULT 1
);

-- 6. Idempotent Obligation Settlement Ledger
CREATE TABLE IF NOT EXISTS financial_settlements (
    id BIGSERIAL PRIMARY KEY,
    settlement_no VARCHAR(32) UNIQUE NOT NULL,
    idempotency_key VARCHAR(128) UNIQUE NOT NULL,
    obligation_type VARCHAR(16) NOT NULL CHECK (obligation_type IN ('DEAL', 'TRIP')),
    obligation_id BIGINT NOT NULL,
    currency VARCHAR(3) NOT NULL REFERENCES currency_registry(code) ON DELETE RESTRICT,
    obligation_total_minor BIGINT NOT NULL CHECK (obligation_total_minor > 0),
    settled_amount_minor BIGINT NOT NULL CHECK (settled_amount_minor > 0),
    fee_minor BIGINT NOT NULL DEFAULT 0 CHECK (fee_minor >= 0),
    fx_diff_minor BIGINT NOT NULL DEFAULT 0,
    remaining_obligation_minor BIGINT NOT NULL CHECK (remaining_obligation_minor >= 0),
    settlement_status VARCHAR(16) NOT NULL CHECK (settlement_status IN ('PARTIAL', 'FULL')),
    payment_ids_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    gl_entry_id BIGINT REFERENCES gl_journal_entries(id) ON DELETE RESTRICT,
    actor VARCHAR(64) NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    created_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_fin_settle_obligation ON financial_settlements(obligation_type, obligation_id);

-- 7. Persistent Reconciliation Runs & Discrepancy Tracking
CREATE TABLE IF NOT EXISTS reconciliation_runs (
    id BIGSERIAL PRIMARY KEY,
    run_ref VARCHAR(64) UNIQUE NOT NULL,
    scope VARCHAR(48) NOT NULL DEFAULT 'FULL_SYSTEM',
    accounts_checked INTEGER NOT NULL DEFAULT 0,
    payments_checked INTEGER NOT NULL DEFAULT 0,
    gl_entries_checked INTEGER NOT NULL DEFAULT 0,
    discrepancy_count INTEGER NOT NULL DEFAULT 0,
    status VARCHAR(24) NOT NULL CHECK (status IN ('CLEAN', 'DISCREPANCIES_FOUND')),
    executed_by VARCHAR(64) NOT NULL,
    executed_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS reconciliation_discrepancies (
    id BIGSERIAL PRIMARY KEY,
    reconciliation_id BIGINT NOT NULL REFERENCES reconciliation_runs(id) ON DELETE CASCADE,
    payment_account_id BIGINT REFERENCES payment_accounts(id) ON DELETE RESTRICT,
    currency VARCHAR(3) NOT NULL DEFAULT 'USD',
    category VARCHAR(48) NOT NULL,
    record_ref VARCHAR(96) NOT NULL,
    expected_amount TEXT NOT NULL,
    actual_amount TEXT NOT NULL,
    difference TEXT NOT NULL DEFAULT '0',
    severity VARCHAR(16) NOT NULL CHECK (severity IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
    resolution_status VARCHAR(16) NOT NULL DEFAULT 'OPEN' CHECK (resolution_status IN ('OPEN', 'INVESTIGATING', 'RESOLVED')),
    investigation_note TEXT NOT NULL DEFAULT '',
    detected_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved_by VARCHAR(64),
    resolved_at_utc TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_recon_disc_run ON reconciliation_discrepancies(reconciliation_id, resolution_status);

INSERT INTO schema_migrations (version, description, checksum, status)
VALUES ('003_v5_fin_engine', 'Financial Engine Hardening: Per-Account GL Attribution, 4-Balance Architecture, Holds, Overdraft Policy, Settlements, Persisted Reconciliation & Reconstruction', 'p0-fin-engine-v5.0.3', 'APPLIED')
ON CONFLICT (version) DO NOTHING;

COMMIT;
