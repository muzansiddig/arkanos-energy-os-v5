-- =====================================================================
-- ARKANOS ENERGY OS v5.0-ENTERPRISE — PostgreSQL 15+ P0 Financial Integrity Migration
-- Version: 002_v5_p0_financial_integrity_postgres.sql
-- Depends On: 001_v5_enterprise_postgres.sql
--
-- Adds database-enforced P0 financial integrity controls:
--   1. Centralized Currency Metadata Registry (`currency_registry`) supporting 0/2/3 dp
--   2. Multi-currency Functional Currency (`USD`) columns & constraints on GL tables
--   3. Scoped source-event deduplication `(source_type, source_id, posting_purpose)`
--   4. Database-level Immutability Triggers on `gl_journal_entries` & `gl_journal_lines`
--   5. Database-level Deferred Constraint Trigger verifying `SUM(debit) == SUM(credit)`
--      and `SUM(func_debit) == SUM(func_credit)` at COMMIT boundary!
--   6. Full & Partial Reversal Allocation Ledger (`gl_reversal_allocations`) with
--      `CHECK (cumulative_reversed_minor <= original_amount_minor)`
--   7. Transactional Financial Outbox (`financial_outbox`)
--   8. Persistent Idempotency State Machine (`PROCESSING` -> `COMPLETED`/`FAILED`)
--   9. Optimistic Concurrency `version` columns on accounts, payments, deals, periods
-- =====================================================================

BEGIN;

-- 1. Currency Metadata Registry
CREATE TABLE IF NOT EXISTS currency_registry (
    code VARCHAR(3) PRIMARY KEY,
    minor_units SMALLINT NOT NULL CHECK (minor_units BETWEEN 0 AND 4),
    supported SMALLINT NOT NULL DEFAULT 1 CHECK (supported IN (0, 1)),
    rounding_policy VARCHAR(32) NOT NULL DEFAULT 'ROUND_HALF_UP',
    functional_eligible SMALLINT NOT NULL DEFAULT 0 CHECK (functional_eligible IN (0, 1))
);

INSERT INTO currency_registry (code, minor_units, supported, rounding_policy, functional_eligible) VALUES
    ('USD', 2, 1, 'ROUND_HALF_UP', 1),
    ('SAR', 2, 1, 'ROUND_HALF_UP', 0),
    ('AED', 2, 1, 'ROUND_HALF_UP', 0),
    ('SDG', 2, 1, 'ROUND_HALF_UP', 0),
    ('EUR', 2, 1, 'ROUND_HALF_UP', 1),
    ('KWD', 3, 1, 'ROUND_HALF_UP', 0),
    ('BHD', 3, 1, 'ROUND_HALF_UP', 0),
    ('JPY', 0, 1, 'ROUND_HALF_UP', 0)
ON CONFLICT (code) DO NOTHING;

-- 2. Optimistic Concurrency Version Columns
ALTER TABLE payment_accounts ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE payments ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE deals ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE gl_fiscal_periods ADD COLUMN IF NOT EXISTS version INTEGER NOT NULL DEFAULT 1;

-- Allow multiple partial reversals per original payment; ceiling enforced by gl_reversal_allocations
DROP INDEX IF EXISTS ux_payments_reversal_of;
CREATE INDEX IF NOT EXISTS ix_payments_reversal_of ON payments(reversal_of) WHERE reversal_of IS NOT NULL;

-- 3. Upgrade GL Accounts, Journal Entries & Journal Lines for Multi-Currency Functional Accounting
ALTER TABLE gl_accounts ADD COLUMN IF NOT EXISTS is_postable SMALLINT NOT NULL DEFAULT 1 CHECK (is_postable IN (0, 1));

INSERT INTO gl_accounts (code, name, classification, normal_side, is_active, is_postable) VALUES
    ('1000', 'Cash & Bank Treasury', 'ASSET', 'DEBIT', 1, 1),
    ('1100', 'Accounts Receivable — Deals', 'ASSET', 'DEBIT', 1, 1),
    ('1150', 'Accounts Receivable — Freight', 'ASSET', 'DEBIT', 1, 1),
    ('2000', 'Accounts Payable — Suppliers', 'LIABILITY', 'CREDIT', 1, 1),
    ('2100', 'LC / SBLC Facility Payable', 'LIABILITY', 'CREDIT', 1, 1),
    ('3000', 'Holding Equity & Capital Transfers', 'EQUITY', 'CREDIT', 1, 1),
    ('4000', 'Petroleum Deal Revenue', 'REVENUE', 'CREDIT', 1, 1),
    ('4100', 'Fleet Freight Revenue', 'REVENUE', 'CREDIT', 1, 1),
    ('5000', 'Supplier Petroleum Purchases (COGS)', 'EXPENSE', 'DEBIT', 1, 1),
    ('5100', 'Fleet Fuel Expense', 'EXPENSE', 'DEBIT', 1, 1),
    ('5200', 'Driver Allowance Expense', 'EXPENSE', 'DEBIT', 1, 1),
    ('5300', 'Fleet Maintenance Expense', 'EXPENSE', 'DEBIT', 1, 1),
    ('5400', 'Salaries & Payroll Expense', 'EXPENSE', 'DEBIT', 1, 1),
    ('5500', 'Other Operating Expenses', 'EXPENSE', 'DEBIT', 1, 1),
    ('5900', 'FX Conversion & Rounding Variance', 'EXPENSE', 'DEBIT', 1, 1)
ON CONFLICT (code) DO NOTHING;

-- Widen currency CHECK on GL tables to support all registered currencies (incl. 0-dp JPY & 3-dp KWD/BHD)
ALTER TABLE gl_journal_entries DROP CONSTRAINT IF EXISTS gl_journal_entries_currency_check;
ALTER TABLE gl_journal_entries DROP CONSTRAINT IF EXISTS gl_journal_entries_currency_fk;
ALTER TABLE gl_journal_entries ADD CONSTRAINT gl_journal_entries_currency_fk
    FOREIGN KEY (currency) REFERENCES currency_registry(code) ON DELETE RESTRICT;

ALTER TABLE gl_journal_entries ADD COLUMN IF NOT EXISTS functional_currency VARCHAR(3) NOT NULL DEFAULT 'USD';
ALTER TABLE gl_journal_entries ADD COLUMN IF NOT EXISTS fx_rate_applied NUMERIC(18, 6) NOT NULL DEFAULT 1.000000 CHECK (fx_rate_applied > 0);
ALTER TABLE gl_journal_entries ADD COLUMN IF NOT EXISTS fx_snapshot_id BIGINT REFERENCES fx_snapshots(id) ON DELETE RESTRICT;
ALTER TABLE gl_journal_entries ADD COLUMN IF NOT EXISTS posting_purpose VARCHAR(32) NOT NULL DEFAULT 'PAYMENT_POSTING';
ALTER TABLE gl_journal_entries ADD COLUMN IF NOT EXISTS total_func_debit_minor BIGINT NOT NULL DEFAULT 0 CHECK (total_func_debit_minor >= 0);
ALTER TABLE gl_journal_entries ADD COLUMN IF NOT EXISTS total_func_credit_minor BIGINT NOT NULL DEFAULT 0;

ALTER TABLE gl_journal_entries DROP CONSTRAINT IF EXISTS chk_gl_func_balanced;
ALTER TABLE gl_journal_entries ADD CONSTRAINT chk_gl_func_balanced CHECK (total_func_credit_minor = total_func_debit_minor);

DROP INDEX IF EXISTS ux_gl_source;
CREATE UNIQUE INDEX IF NOT EXISTS ux_gl_source_purpose
    ON gl_journal_entries(source_type, source_id, posting_purpose);

ALTER TABLE gl_journal_lines ADD COLUMN IF NOT EXISTS func_debit_minor BIGINT NOT NULL DEFAULT 0 CHECK (func_debit_minor >= 0);
ALTER TABLE gl_journal_lines ADD COLUMN IF NOT EXISTS func_credit_minor BIGINT NOT NULL DEFAULT 0 CHECK (func_credit_minor >= 0);

-- 4. Database-Level Immutability & Double-Entry Balance Enforcement Triggers
CREATE OR REPLACE FUNCTION fn_gl_line_immutable() RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'GL_LINE_IMMUTABLE: posted journal lines cannot be updated or deleted';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_gl_lines_immutable ON gl_journal_lines;
CREATE TRIGGER trg_gl_lines_immutable
    BEFORE UPDATE OR DELETE ON gl_journal_lines
    FOR EACH ROW EXECUTE FUNCTION fn_gl_line_immutable();

CREATE OR REPLACE FUNCTION fn_gl_entry_immutable() RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'GL_ENTRY_IMMUTABLE: posted journal entries cannot be deleted';
    END IF;
    -- Permit only initial assignment of entry_no from NULL -> JE-XXXXXX during atomic creation
    IF OLD.entry_no IS NOT NULL AND (
        NEW.entry_no IS DISTINCT FROM OLD.entry_no OR
        NEW.entry_date IS DISTINCT FROM OLD.entry_date OR
        NEW.period IS DISTINCT FROM OLD.period OR
        NEW.currency IS DISTINCT FROM OLD.currency OR
        NEW.functional_currency IS DISTINCT FROM OLD.functional_currency OR
        NEW.total_debit_minor IS DISTINCT FROM OLD.total_debit_minor OR
        NEW.total_credit_minor IS DISTINCT FROM OLD.total_credit_minor OR
        NEW.total_func_debit_minor IS DISTINCT FROM OLD.total_func_debit_minor OR
        NEW.total_func_credit_minor IS DISTINCT FROM OLD.total_func_credit_minor OR
        NEW.source_type IS DISTINCT FROM OLD.source_type OR
        NEW.source_id IS DISTINCT FROM OLD.source_id OR
        NEW.posting_purpose IS DISTINCT FROM OLD.posting_purpose
    ) THEN
        RAISE EXCEPTION 'GL_ENTRY_IMMUTABLE: posted journal financial fields cannot be modified';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_gl_entries_immutable ON gl_journal_entries;
CREATE TRIGGER trg_gl_entries_immutable
    BEFORE UPDATE OR DELETE ON gl_journal_entries
    FOR EACH ROW EXECUTE FUNCTION fn_gl_entry_immutable();

-- Deferred Constraint Trigger verifying Total Debits == Total Credits across all lines at COMMIT!
CREATE OR REPLACE FUNCTION fn_gl_verify_entry_balance() RETURNS TRIGGER AS $$
DECLARE
    v_entry_id BIGINT;
    v_hdr RECORD;
    v_dr BIGINT;
    v_cr BIGINT;
    v_fdr BIGINT;
    v_fcr BIGINT;
    v_dr_cnt INTEGER;
    v_cr_cnt INTEGER;
BEGIN
    v_entry_id := NEW.id;
    SELECT total_debit_minor, total_credit_minor, total_func_debit_minor, total_func_credit_minor
      INTO v_hdr
      FROM gl_journal_entries WHERE id = v_entry_id;

    SELECT COALESCE(SUM(debit_minor), 0),
           COALESCE(SUM(credit_minor), 0),
           COALESCE(SUM(func_debit_minor), 0),
           COALESCE(SUM(func_credit_minor), 0),
           COUNT(*) FILTER (WHERE debit_minor > 0),
           COUNT(*) FILTER (WHERE credit_minor > 0)
      INTO v_dr, v_cr, v_fdr, v_fcr, v_dr_cnt, v_cr_cnt
      FROM gl_journal_lines WHERE entry_id = v_entry_id;

    IF v_dr_cnt < 1 OR v_cr_cnt < 1 THEN
        RAISE EXCEPTION 'GL_BALANCE_VIOLATION: entry % requires at least 1 debit line and 1 credit line', v_entry_id;
    END IF;
    IF v_dr <= 0 OR v_dr <> v_cr OR v_dr <> v_hdr.total_debit_minor THEN
        RAISE EXCEPTION 'GL_BALANCE_VIOLATION: entry % tx debits (%) != credits (%) != header (%)', v_entry_id, v_dr, v_cr, v_hdr.total_debit_minor;
    END IF;
    IF v_fdr <> v_fcr OR v_fdr <> v_hdr.total_func_debit_minor THEN
        RAISE EXCEPTION 'GL_BALANCE_VIOLATION: entry % functional USD debits (%) != credits (%) != header (%)', v_entry_id, v_fdr, v_fcr, v_hdr.total_func_debit_minor;
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_gl_entry_balance_check ON gl_journal_entries;
CREATE CONSTRAINT TRIGGER trg_gl_entry_balance_check
    AFTER INSERT ON gl_journal_entries
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION fn_gl_verify_entry_balance();

-- 5. Full & Partial Reversal Allocation Ledger
CREATE TABLE IF NOT EXISTS gl_reversal_allocations (
    id BIGSERIAL PRIMARY KEY,
    original_payment_id BIGINT NOT NULL REFERENCES payments(id) ON DELETE RESTRICT,
    original_entry_id BIGINT NOT NULL REFERENCES gl_journal_entries(id) ON DELETE RESTRICT,
    reversal_payment_id BIGINT NOT NULL UNIQUE REFERENCES payments(id) ON DELETE RESTRICT,
    reversal_entry_id BIGINT NOT NULL UNIQUE REFERENCES gl_journal_entries(id) ON DELETE RESTRICT,
    reversal_type VARCHAR(16) NOT NULL CHECK (reversal_type IN ('FULL', 'PARTIAL')),
    currency VARCHAR(3) NOT NULL REFERENCES currency_registry(code) ON DELETE RESTRICT,
    original_amount_minor BIGINT NOT NULL CHECK (original_amount_minor > 0),
    reversal_amount_minor BIGINT NOT NULL CHECK (reversal_amount_minor > 0),
    cumulative_reversed_minor BIGINT NOT NULL CHECK (cumulative_reversed_minor > 0),
    remaining_reversible_minor BIGINT NOT NULL CHECK (remaining_reversible_minor >= 0),
    original_posting_date DATE NOT NULL,
    reversal_posting_date DATE NOT NULL,
    reversal_period VARCHAR(7) NOT NULL REFERENCES gl_fiscal_periods(period) ON DELETE RESTRICT,
    reason TEXT NOT NULL,
    actor VARCHAR(64) NOT NULL,
    created_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (cumulative_reversed_minor <= original_amount_minor),
    CHECK (cumulative_reversed_minor + remaining_reversible_minor = original_amount_minor)
);
CREATE INDEX IF NOT EXISTS ix_gl_rev_orig_pay ON gl_reversal_allocations(original_payment_id);

-- 6. Transactional Financial Outbox
CREATE TABLE IF NOT EXISTS financial_outbox (
    id BIGSERIAL PRIMARY KEY,
    event_id VARCHAR(64) UNIQUE NOT NULL,
    event_type VARCHAR(64) NOT NULL,
    aggregate_type VARCHAR(48) NOT NULL,
    aggregate_id VARCHAR(64) NOT NULL,
    payload_json JSONB NOT NULL,
    correlation_id VARCHAR(64) NOT NULL DEFAULT '',
    status VARCHAR(16) NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'DISPATCHED', 'FAILED')),
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    dispatched_at_utc TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_fin_outbox_status ON financial_outbox(status, id);

-- 7. Upgrade Persistent Idempotency Keys State Machine
ALTER TABLE idempotency_keys ADD COLUMN IF NOT EXISTS scope_key VARCHAR(256);
ALTER TABLE idempotency_keys ADD COLUMN IF NOT EXISTS actor_role VARCHAR(32) NOT NULL DEFAULT '';
ALTER TABLE idempotency_keys ADD COLUMN IF NOT EXISTS operation_type VARCHAR(48) NOT NULL DEFAULT '';
ALTER TABLE idempotency_keys ADD COLUMN IF NOT EXISTS resource_scope VARCHAR(96) NOT NULL DEFAULT '';
ALTER TABLE idempotency_keys ADD COLUMN IF NOT EXISTS state VARCHAR(16) NOT NULL DEFAULT 'COMPLETED' CHECK (state IN ('PROCESSING', 'COMPLETED', 'FAILED'));
ALTER TABLE idempotency_keys ADD COLUMN IF NOT EXISTS result_resource_id VARCHAR(64) NOT NULL DEFAULT '';
ALTER TABLE idempotency_keys ADD COLUMN IF NOT EXISTS lease_owner VARCHAR(64) NOT NULL DEFAULT '';
ALTER TABLE idempotency_keys ADD COLUMN IF NOT EXISTS lease_expires_at_utc TIMESTAMPTZ;
ALTER TABLE idempotency_keys ADD COLUMN IF NOT EXISTS completed_at_utc TIMESTAMPTZ;
ALTER TABLE idempotency_keys ADD COLUMN IF NOT EXISTS expires_at_utc TIMESTAMPTZ;
ALTER TABLE idempotency_keys ADD COLUMN IF NOT EXISTS recovery_note TEXT NOT NULL DEFAULT '';
CREATE UNIQUE INDEX IF NOT EXISTS ux_idem_scope_key ON idempotency_keys(scope_key) WHERE scope_key IS NOT NULL;

-- Align webhook_nonces column name with security_engine.py (`received_ts`) if created with `received_at`
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'webhook_nonces' AND column_name = 'received_at'
    ) AND NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'webhook_nonces' AND column_name = 'received_ts'
    ) THEN
        ALTER TABLE webhook_nonces RENAME COLUMN received_at TO received_ts;
    END IF;
END $$;

INSERT INTO schema_migrations (version, description, checksum, status)
VALUES ('002_v5_p0_fin', 'P0 Financial Integrity: Currency Registry, Functional GL, Triggers, Partial Reversals, Outbox, Idempotency State Machine', 'p0-fin-v5.0.2', 'APPLIED')
ON CONFLICT (version) DO NOTHING;

COMMIT;
