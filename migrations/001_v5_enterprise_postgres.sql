-- =====================================================================
-- ARKANOS ENERGY OS v5.0-ENTERPRISE — PostgreSQL 15+ Production Schema
-- Version: 001_v5_enterprise_postgres.sql
--
-- Includes:
--   - All v4.3 operational tables (users, suppliers, deals, trucks, trips,
--     maintenance_logs, holding_transfers, whatsapp_leads, fx_rates, audit_logs)
--   - v5.0 financial tables (payment_accounts, payments with exact NUMERIC &
--     BIGINT minor units, idempotency_keys, schema_migrations)
--   - Enterprise Security tables (user_sessions, login_throttle, audit_checkpoints,
--     security_anomalies)
--   - Enterprise Data Platform tables (fx_snapshots, data_sources, raw_ingestions,
--     data_events, quarantined_records, canonical_market_data,
--     reconciliation_decisions, external_actions_log)
-- =====================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version VARCHAR(32) PRIMARY KEY,
    description TEXT NOT NULL,
    checksum VARCHAR(64) NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    status VARCHAR(24) NOT NULL DEFAULT 'APPLIED' CHECK (status IN ('APPLIED', 'ROLLED_BACK'))
);

CREATE TABLE IF NOT EXISTS users (
    id BIGSERIAL PRIMARY KEY,
    username VARCHAR(64) UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role VARCHAR(32) NOT NULL CHECK (role IN ('holding_ceo', 'accountant', 'broker', 'dispatcher')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    totp_secret VARCHAR(128) NOT NULL DEFAULT '',
    mfa_enabled SMALLINT NOT NULL DEFAULT 0 CHECK (mfa_enabled IN (0, 1)),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS webhook_nonces (
    nonce VARCHAR(128) PRIMARY KEY,
    received_ts DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_webhook_nonces_ts ON webhook_nonces(received_ts);

CREATE TABLE IF NOT EXISTS user_sessions (
    token_hash VARCHAR(64) PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    username VARCHAR(64) NOT NULL,
    role VARCHAR(32) NOT NULL,
    source_ip VARCHAR(64),
    expires_at DOUBLE PRECISION NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS login_throttle (
    throttle_key VARCHAR(160) NOT NULL,
    attempt_ts DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_login_throttle_key_ts ON login_throttle(throttle_key, attempt_ts);

CREATE TABLE IF NOT EXISTS suppliers (
    id BIGSERIAL PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    country VARCHAR(60) NOT NULL,
    supply_mode VARCHAR(32) NOT NULL,
    chain_hops INTEGER NOT NULL DEFAULT 1 CHECK (chain_hops BETWEEN 1 AND 10),
    pop_verified BOOLEAN NOT NULL DEFAULT FALSE,
    contact_info TEXT DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS deals (
    id BIGSERIAL PRIMARY KEY,
    supplier_id BIGINT REFERENCES suppliers(id) ON DELETE SET NULL,
    deal_type VARCHAR(32) NOT NULL CHECK (deal_type IN ('B2B_VESSEL', 'B2C_TRUCK', 'B2C_DRUM')),
    client_name VARCHAR(120) NOT NULL,
    client_phone VARCHAR(40) DEFAULT '',
    product VARCHAR(80) NOT NULL,
    volume NUMERIC(18, 4) NOT NULL CHECK (volume > 0),
    unit_price NUMERIC(18, 4) NOT NULL CHECK (unit_price > 0),
    commission_or_margin NUMERIC(18, 4) NOT NULL CHECK (commission_or_margin >= 0),
    currency VARCHAR(3) NOT NULL DEFAULT 'USD' CHECK (currency IN ('USD', 'SAR', 'AED', 'SDG')),
    delivery_location VARCHAR(120) NOT NULL,
    payment_method VARCHAR(32) NOT NULL,
    docs_stage VARCHAR(32) NOT NULL DEFAULT 'LOI_PENDING',
    settlement_status VARCHAR(16) NOT NULL DEFAULT 'PENDING' CHECK (settlement_status IN ('PENDING', 'PARTIAL', 'PAID')),
    paid_amount NUMERIC(18, 2) NOT NULL DEFAULT 0.00 CHECK (paid_amount >= 0),
    is_qualified SMALLINT NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'NEW',
    due_date DATE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS trucks (
    id BIGSERIAL PRIMARY KEY,
    plate_number VARCHAR(30) UNIQUE NOT NULL,
    truck_type VARCHAR(30) NOT NULL DEFAULT 'TANKER',
    operating_hours NUMERIC(12, 2) NOT NULL DEFAULT 0,
    last_service_hours NUMERIC(12, 2) NOT NULL DEFAULT 0,
    service_interval_hours NUMERIC(12, 2) NOT NULL DEFAULT 200 CHECK (service_interval_hours > 10),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS trips (
    id BIGSERIAL PRIMARY KEY,
    truck_plate VARCHAR(30) NOT NULL REFERENCES trucks(plate_number) ON DELETE RESTRICT,
    driver_name VARCHAR(80) NOT NULL,
    route VARCHAR(160) NOT NULL,
    loaded_liters NUMERIC(18, 2) NOT NULL CHECK (loaded_liters > 0),
    delivered_liters NUMERIC(18, 2),
    loss_liters NUMERIC(18, 2) NOT NULL DEFAULT 0,
    loss_pct NUMERIC(8, 2) NOT NULL DEFAULT 0,
    hours_used NUMERIC(10, 2) NOT NULL DEFAULT 0,
    currency VARCHAR(3) NOT NULL DEFAULT 'USD' CHECK (currency IN ('USD', 'SAR', 'AED', 'SDG')),
    freight_revenue NUMERIC(18, 2) NOT NULL CHECK (freight_revenue > 0),
    fuel_cost NUMERIC(18, 2) NOT NULL DEFAULT 0,
    driver_allowance NUMERIC(18, 2) NOT NULL DEFAULT 0,
    maintenance_reserve NUMERIC(18, 2) NOT NULL DEFAULT 0,
    net_profit NUMERIC(18, 2) NOT NULL,
    payment_collected NUMERIC(18, 2) NOT NULL DEFAULT 0,
    trip_status VARCHAR(24) NOT NULL DEFAULT 'IN_TRANSIT' CHECK (trip_status IN ('IN_TRANSIT', 'DELIVERED', 'CANCELLED')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS maintenance_logs (
    id BIGSERIAL PRIMARY KEY,
    truck_plate VARCHAR(30) NOT NULL REFERENCES trucks(plate_number) ON DELETE RESTRICT,
    service_type VARCHAR(32) NOT NULL,
    cost NUMERIC(18, 2) NOT NULL CHECK (cost > 0),
    currency VARCHAR(3) NOT NULL DEFAULT 'USD' CHECK (currency IN ('USD', 'SAR', 'AED', 'SDG')),
    hours_at_service NUMERIC(12, 2) NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS holding_transfers (
    id BIGSERIAL PRIMARY KEY,
    division_name VARCHAR(64) NOT NULL DEFAULT 'ARKANOS ENERGY',
    amount NUMERIC(18, 2) NOT NULL CHECK (amount > 0),
    currency VARCHAR(3) NOT NULL DEFAULT 'USD' CHECK (currency IN ('USD', 'SAR', 'AED', 'SDG')),
    allocation_target VARCHAR(32) NOT NULL CHECK (allocation_target IN ('GOLD_RESERVE', 'WORKING_CAPITAL', 'EXPANSION')),
    notes TEXT DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS whatsapp_leads (
    id BIGSERIAL PRIMARY KEY,
    sender VARCHAR(40) NOT NULL,
    intent VARCHAR(24) NOT NULL,
    message_body TEXT NOT NULL,
    auto_reply TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS fx_rates (
    currency VARCHAR(3) PRIMARY KEY CHECK (currency IN ('USD', 'SAR', 'AED', 'SDG')),
    per_usd NUMERIC(18, 6) NOT NULL CHECK (per_usd > 0),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_by VARCHAR(64) NOT NULL
);

CREATE TABLE IF NOT EXISTS fx_snapshots (
    id BIGSERIAL PRIMARY KEY,
    base_currency VARCHAR(3) NOT NULL DEFAULT 'USD',
    quote_currency VARCHAR(3) NOT NULL CHECK (quote_currency IN ('USD', 'SAR', 'AED', 'SDG')),
    exchange_rate NUMERIC(18, 6) NOT NULL CHECK (exchange_rate > 0),
    source_provider VARCHAR(80) NOT NULL,
    source_reference TEXT NOT NULL DEFAULT '',
    retrieved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    effective_at TIMESTAMPTZ,
    rate_type VARCHAR(32) NOT NULL CHECK (rate_type IN ('OFFICIAL_PEG', 'MANUAL_OVERRIDE', 'EXTERNAL_INDICATIVE', 'COMMERCIAL_QUOTE')),
    freshness_status VARCHAR(24) NOT NULL DEFAULT 'FRESH',
    verification_status VARCHAR(24) NOT NULL DEFAULT 'VERIFIED',
    created_by VARCHAR(64) NOT NULL,
    reason TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_fx_snapshots_quote_time ON fx_snapshots(quote_currency, retrieved_at DESC);

CREATE TABLE IF NOT EXISTS payment_accounts (
    id BIGSERIAL PRIMARY KEY,
    name VARCHAR(80) NOT NULL CHECK (length(trim(name)) >= 2),
    type VARCHAR(24) NOT NULL CHECK (type IN ('CASH', 'BANK', 'MOBILE_WALLET', 'LC_FACILITY')),
    currency VARCHAR(3) NOT NULL CHECK (currency IN ('USD', 'SAR', 'AED', 'SDG')),
    bank_name VARCHAR(80) NOT NULL DEFAULT '',
    account_ref VARCHAR(40) NOT NULL DEFAULT '',
    is_active SMALLINT NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    system_code VARCHAR(40) UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS payments (
    id BIGSERIAL PRIMARY KEY,
    voucher_no VARCHAR(32) UNIQUE,
    direction VARCHAR(4) NOT NULL CHECK (direction IN ('IN', 'OUT')),
    category VARCHAR(32) NOT NULL CHECK (category IN (
        'DEAL_RECEIPT', 'FREIGHT_RECEIPT', 'SUPPLIER_PAYMENT',
        'FUEL', 'DRIVER_ALLOWANCE', 'MAINTENANCE', 'SALARY', 'OTHER_EXPENSE'
    )),
    amount NUMERIC(18, 2) NOT NULL CHECK (amount > 0),
    amount_minor BIGINT NOT NULL CHECK (amount_minor > 0),
    currency VARCHAR(3) NOT NULL CHECK (currency IN ('USD', 'SAR', 'AED', 'SDG')),
    method VARCHAR(24) NOT NULL CHECK (method IN ('CASH', 'BANK_TRANSFER', 'MOBILE_WALLET', 'CHEQUE', 'LC', 'SBLC')),
    account_id BIGINT NOT NULL REFERENCES payment_accounts(id) ON DELETE RESTRICT,
    deal_id BIGINT REFERENCES deals(id) ON DELETE RESTRICT,
    trip_id BIGINT REFERENCES trips(id) ON DELETE RESTRICT,
    supplier_id BIGINT REFERENCES suppliers(id) ON DELETE RESTRICT,
    counterparty VARCHAR(120) NOT NULL DEFAULT '',
    reference VARCHAR(80) NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    status VARCHAR(16) NOT NULL CHECK (status IN ('PENDING', 'CONFIRMED', 'REJECTED', 'REVERSED')),
    created_by VARCHAR(64) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    approved_by VARCHAR(64),
    approved_at TIMESTAMPTZ,
    decided_by VARCHAR(64),
    decided_at TIMESTAMPTZ,
    decision_note TEXT,
    reversal_of BIGINT REFERENCES payments(id) ON DELETE RESTRICT,
    fx_snapshot_id BIGINT REFERENCES fx_snapshots(id) ON DELETE RESTRICT,
    fx_snapshot_json JSONB,
    fx_rate_used NUMERIC(18, 6),
    fx_rate_source VARCHAR(80),
    fx_effective_at TIMESTAMPTZ,
    usd_equivalent_minor BIGINT
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_payments_reversal_of ON payments(reversal_of) WHERE reversal_of IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_payments_account_status ON payments(account_id, status);
CREATE INDEX IF NOT EXISTS ix_payments_deal_id ON payments(deal_id) WHERE deal_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_payments_trip_id ON payments(trip_id) WHERE trip_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_payments_created_at ON payments(created_at DESC);

CREATE TABLE IF NOT EXISTS payment_state_transitions (
    id BIGSERIAL PRIMARY KEY,
    payment_id BIGINT NOT NULL REFERENCES payments(id) ON DELETE RESTRICT,
    previous_state VARCHAR(16),
    new_state VARCHAR(16) NOT NULL CHECK (new_state IN ('PENDING', 'CONFIRMED', 'REJECTED', 'REVERSED')),
    actor VARCHAR(64) NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    transitioned_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    business_tz VARCHAR(64) NOT NULL DEFAULT 'Africa/Khartoum',
    correlation_id VARCHAR(64) NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS ix_payment_transitions_pid ON payment_state_transitions(payment_id, id);

CREATE TABLE IF NOT EXISTS idempotency_keys (
    idempotency_key VARCHAR(128) PRIMARY KEY,
    user_id BIGINT NOT NULL,
    endpoint VARCHAR(160) NOT NULL,
    request_hash VARCHAR(64) NOT NULL,
    status_code INTEGER NOT NULL,
    response_json JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id BIGSERIAL PRIMARY KEY,
    actor VARCHAR(64) NOT NULL,
    action VARCHAR(64) NOT NULL,
    entity VARCHAR(48) NOT NULL,
    entity_id VARCHAR(64) NOT NULL,
    details_json JSONB NOT NULL,
    source_ip VARCHAR(64) DEFAULT '',
    correlation_id VARCHAR(64) DEFAULT '',
    outcome VARCHAR(24) NOT NULL DEFAULT 'SUCCESS',
    hash_alg VARCHAR(16) NOT NULL DEFAULT 'SHA-256',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    prev_hash VARCHAR(64),
    row_hash VARCHAR(64)
);
CREATE INDEX IF NOT EXISTS ix_audit_logs_action_created ON audit_logs(action, created_at DESC);

CREATE TABLE IF NOT EXISTS audit_checkpoints (
    id BIGSERIAL PRIMARY KEY,
    max_audit_id BIGINT NOT NULL,
    last_row_hash VARCHAR(64) NOT NULL,
    checked_count BIGINT NOT NULL,
    hmac_signature VARCHAR(64) NOT NULL,
    created_by VARCHAR(64) NOT NULL,
    external_anchor_ref TEXT DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS security_anomalies (
    id BIGSERIAL PRIMARY KEY,
    rule_code VARCHAR(48) NOT NULL,
    severity VARCHAR(16) NOT NULL CHECK (severity IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO')),
    actor VARCHAR(64) NOT NULL DEFAULT '',
    resource_type VARCHAR(48) NOT NULL,
    resource_id VARCHAR(64) NOT NULL DEFAULT '',
    summary TEXT NOT NULL,
    evidence_json JSONB NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'INVESTIGATING', 'CONFIRMED_INCIDENT', 'FALSE_POSITIVE', 'RESOLVED')),
    dedupe_key VARCHAR(128) UNIQUE,
    recommended_action TEXT NOT NULL DEFAULT '',
    decided_by VARCHAR(64),
    decision_note TEXT,
    detected_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS data_sources (
    source_id VARCHAR(64) PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    provider VARCHAR(80) NOT NULL,
    category VARCHAR(32) NOT NULL CHECK (category IN (
        'ENERGY_MARKET', 'FX_FINANCIAL', 'MARITIME_AIS', 'PORTS_LOGISTICS',
        'SUPPLIER_INTEL', 'NEWS_GEO', 'WEATHER', 'INTERNAL_OPERATIONAL'
    )),
    base_url TEXT NOT NULL DEFAULT '',
    endpoint TEXT NOT NULL DEFAULT '',
    access_method VARCHAR(24) NOT NULL CHECK (access_method IN ('REST', 'WEBHOOK', 'WEBSOCKET', 'POLLING', 'MANUAL', 'INTERNAL')),
    auth_method VARCHAR(32) NOT NULL DEFAULT 'NONE',
    data_types_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    geo_coverage VARCHAR(120) NOT NULL DEFAULT 'GLOBAL',
    expected_interval_sec INTEGER NOT NULL DEFAULT 3600,
    observed_interval_sec INTEGER,
    last_success_at TIMESTAMPTZ,
    last_failure_at TIMESTAMPTZ,
    source_published_at TIMESTAMPTZ,
    latency_ms INTEGER,
    reliability_score NUMERIC(4, 2) NOT NULL DEFAULT 0.50 CHECK (reliability_score BETWEEN 0 AND 1),
    verification_status VARCHAR(24) NOT NULL DEFAULT 'UNVERIFIED',
    licensing TEXT NOT NULL DEFAULT '',
    quota_limit INTEGER NOT NULL DEFAULT 0,
    quota_used INTEGER NOT NULL DEFAULT 0,
    cost_tier VARCHAR(24) NOT NULL DEFAULT 'FREE',
    status VARCHAR(24) NOT NULL DEFAULT 'PENDING_VERIFICATION' CHECK (status IN (
        'ACTIVE', 'DEGRADED', 'UNAVAILABLE', 'EXPIRED', 'DISABLED', 'PENDING_VERIFICATION'
    )),
    fallback_source_id VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS raw_ingestions (
    id BIGSERIAL PRIMARY KEY,
    source_id VARCHAR(64) NOT NULL REFERENCES data_sources(source_id) ON DELETE RESTRICT,
    external_record_id VARCHAR(128) NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '',
    retrieval_method VARCHAR(24) NOT NULL,
    schema_version VARCHAR(16) NOT NULL DEFAULT '1.0',
    published_at TIMESTAMPTZ,
    event_time TIMESTAMPTZ,
    retrieved_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    content_hash VARCHAR(64) NOT NULL,
    raw_payload_json JSONB NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_raw_ingestions_source_hash ON raw_ingestions(source_id, content_hash);

CREATE TABLE IF NOT EXISTS data_events (
    event_id VARCHAR(64) PRIMARY KEY,
    event_type VARCHAR(64) NOT NULL,
    source_id VARCHAR(64) NOT NULL,
    correlation_id VARCHAR(64) NOT NULL DEFAULT '',
    schema_version VARCHAR(16) NOT NULL DEFAULT '1.0',
    idempotency_key VARCHAR(128) UNIQUE,
    status VARCHAR(24) NOT NULL CHECK (status IN (
        'RECEIVED', 'AUTHENTICATED', 'VALIDATED', 'DEDUPLICATED',
        'NORMALIZED', 'STORED', 'PROCESSED', 'DISTRIBUTED', 'FAILED', 'DEAD_LETTER'
    )),
    retry_count INTEGER NOT NULL DEFAULT 0,
    error_message TEXT DEFAULT '',
    event_time TIMESTAMPTZ,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    processed_at TIMESTAMPTZ,
    payload_json JSONB NOT NULL
);

CREATE TABLE IF NOT EXISTS quarantined_records (
    id BIGSERIAL PRIMARY KEY,
    raw_ingestion_id BIGINT REFERENCES raw_ingestions(id) ON DELETE SET NULL,
    source_id VARCHAR(64) NOT NULL,
    validation_rule VARCHAR(64) NOT NULL,
    error_category VARCHAR(32) NOT NULL,
    error_description TEXT NOT NULL,
    raw_payload_json JSONB NOT NULL,
    processing_status VARCHAR(24) NOT NULL DEFAULT 'QUARANTINED',
    detected_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS canonical_market_data (
    id BIGSERIAL PRIMARY KEY,
    raw_ingestion_id BIGINT REFERENCES raw_ingestions(id) ON DELETE RESTRICT,
    source_id VARCHAR(64) NOT NULL REFERENCES data_sources(source_id) ON DELETE RESTRICT,
    metric_key VARCHAR(64) NOT NULL,
    category VARCHAR(32) NOT NULL,
    numeric_value NUMERIC(18, 6),
    text_value TEXT DEFAULT '',
    unit VARCHAR(32) NOT NULL DEFAULT '',
    currency VARCHAR(8) NOT NULL DEFAULT '',
    quality_state VARCHAR(24) NOT NULL CHECK (quality_state IN ('VALID', 'VALID_WITH_WARNINGS', 'SUSPECT', 'INVALID', 'UNVERIFIED')),
    verification_status VARCHAR(24) NOT NULL DEFAULT 'SOURCE_REPORTED',
    data_version INTEGER NOT NULL DEFAULT 1,
    published_at TIMESTAMPTZ,
    event_time TIMESTAMPTZ,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    freshness_ttl_sec INTEGER NOT NULL DEFAULT 3600,
    transformation_history_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    content_hash VARCHAR(64) NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_canonical_metric_time ON canonical_market_data(metric_key, ingested_at DESC);

CREATE TABLE IF NOT EXISTS reconciliation_decisions (
    id BIGSERIAL PRIMARY KEY,
    metric_key VARCHAR(64) NOT NULL,
    selected_record_id BIGINT REFERENCES canonical_market_data(id) ON DELETE RESTRICT,
    selected_source_id VARCHAR(64) NOT NULL,
    selected_value NUMERIC(18, 6) NOT NULL,
    policy_applied VARCHAR(64) NOT NULL,
    spread_pct NUMERIC(10, 4) NOT NULL DEFAULT 0,
    requires_manual_review BOOLEAN NOT NULL DEFAULT FALSE,
    alternatives_json JSONB NOT NULL,
    reason TEXT NOT NULL,
    decided_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS external_actions_log (
    id BIGSERIAL PRIMARY KEY,
    actor VARCHAR(64) NOT NULL,
    destination TEXT NOT NULL,
    action VARCHAR(64) NOT NULL,
    payload_hash VARCHAR(64) NOT NULL,
    status VARCHAR(24) NOT NULL,
    response_ref TEXT DEFAULT '',
    retry_count INTEGER NOT NULL DEFAULT 0,
    auth_context VARCHAR(64) NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- =====================================================================
-- Double-Entry General Ledger (Chart of Accounts, Fiscal Periods,
-- Journal Entries & Lines, Bank Reconciliations)
-- Matches accounting_gl.py column names 1:1 for PostgreSQL 15+ parity
-- =====================================================================
CREATE TABLE IF NOT EXISTS gl_accounts (
    code VARCHAR(16) PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    classification VARCHAR(16) NOT NULL CHECK (classification IN ('ASSET', 'LIABILITY', 'EQUITY', 'REVENUE', 'EXPENSE')),
    normal_side VARCHAR(8) NOT NULL CHECK (normal_side IN ('DEBIT', 'CREDIT')),
    is_active SMALLINT NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS gl_fiscal_periods (
    period VARCHAR(7) PRIMARY KEY CHECK (period ~ '^[0-9]{4}-[0-9]{2}$'),
    status VARCHAR(16) NOT NULL CHECK (status IN ('OPEN', 'CLOSED')) DEFAULT 'OPEN',
    closed_by VARCHAR(64),
    closed_at_utc TIMESTAMPTZ,
    close_note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS gl_journal_entries (
    id BIGSERIAL PRIMARY KEY,
    entry_no VARCHAR(32) UNIQUE,
    entry_date DATE NOT NULL,
    period VARCHAR(7) NOT NULL REFERENCES gl_fiscal_periods(period) ON DELETE RESTRICT,
    currency VARCHAR(3) NOT NULL CHECK (currency IN ('USD', 'SAR', 'AED', 'SDG')),
    description TEXT NOT NULL,
    source_type VARCHAR(24) NOT NULL,
    source_id VARCHAR(64) NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'POSTED' CHECK (status IN ('POSTED', 'REVERSED')),
    reversal_of_entry_id BIGINT REFERENCES gl_journal_entries(id) ON DELETE RESTRICT,
    total_debit_minor BIGINT NOT NULL CHECK (total_debit_minor > 0),
    total_credit_minor BIGINT NOT NULL CHECK (total_credit_minor = total_debit_minor),
    created_by VARCHAR(64) NOT NULL,
    created_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_gl_source
    ON gl_journal_entries(source_type, source_id) WHERE source_type IN ('PAYMENT', 'PAYMENT_REVERSAL');
CREATE INDEX IF NOT EXISTS ix_gl_entries_period_cur ON gl_journal_entries(period, currency);

CREATE TABLE IF NOT EXISTS gl_journal_lines (
    id BIGSERIAL PRIMARY KEY,
    entry_id BIGINT NOT NULL REFERENCES gl_journal_entries(id) ON DELETE RESTRICT,
    account_code VARCHAR(16) NOT NULL REFERENCES gl_accounts(code) ON DELETE RESTRICT,
    debit_minor BIGINT NOT NULL DEFAULT 0 CHECK (debit_minor >= 0),
    credit_minor BIGINT NOT NULL DEFAULT 0 CHECK (credit_minor >= 0),
    memo TEXT NOT NULL DEFAULT '',
    CHECK ((debit_minor > 0 AND credit_minor = 0) OR (credit_minor > 0 AND debit_minor = 0))
);
CREATE INDEX IF NOT EXISTS ix_gl_lines_entry ON gl_journal_lines(entry_id);
CREATE INDEX IF NOT EXISTS ix_gl_lines_account ON gl_journal_lines(account_code);

CREATE TABLE IF NOT EXISTS gl_bank_reconciliations (
    id BIGSERIAL PRIMARY KEY,
    payment_account_id BIGINT NOT NULL REFERENCES payment_accounts(id) ON DELETE RESTRICT,
    statement_date DATE NOT NULL,
    currency VARCHAR(3) NOT NULL CHECK (currency IN ('USD', 'SAR', 'AED', 'SDG')),
    statement_closing_minor BIGINT NOT NULL,
    book_closing_minor BIGINT NOT NULL,
    discrepancy_minor BIGINT NOT NULL,
    matched_count INTEGER NOT NULL DEFAULT 0,
    unmatched_bank_count INTEGER NOT NULL DEFAULT 0,
    unmatched_book_count INTEGER NOT NULL DEFAULT 0,
    details_json JSONB NOT NULL,
    status VARCHAR(16) NOT NULL CHECK (status IN ('BALANCED', 'DISCREPANCY')),
    reconciled_by VARCHAR(64) NOT NULL,
    reconciled_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO schema_migrations (version, description, checksum, status)
VALUES ('001_v5_enterprise', 'Base v5.0 Enterprise PostgreSQL Schema: Operational, Payments, Security, Data Platform & Core GL', 'v5-enterprise-001', 'APPLIED')
ON CONFLICT (version) DO NOTHING;

COMMIT;
