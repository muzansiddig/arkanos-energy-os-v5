# ARKANOS ENERGY OS — Data Security & Governance Report

## 1. Data Classification Matrix

| Class | Examples in ARKANOS | Protection Controls |
|---|---|---|
| **Restricted / Highly Sensitive** | `users.password_hash`, `user_sessions.token_hash`, `ARKANOS_AUDIT_SIGNING_KEY`, `ARKANOS_BACKUP_KEY`, `ARKANOS_WEBHOOK_SECRET`, full bank account numbers | Never stored in plaintext (PBKDF2 600k / SHA-256 / env secrets); full bank numbers rejected at API boundary (`>6` digits blocked); never logged or returned in API |
| **Confidential** | `payments`, `payment_accounts`, `deals` (pricing, margins, volumes), `holding_transfers`, `fx_snapshots`, `audit_logs`, `security_anomalies`, `suppliers.contact_info` | Server-side RBAC (`holding_ceo`/`accountant`/`broker` scoped), TLS in transit, Fernet-encrypted backups (`backup_manager.py`), CSV formula neutralization, audit hash chain + external checkpoints |
| **Internal** | `trucks`, `trips` (non-financial routes/plates), `maintenance_logs`, `whatsapp_leads`, `data_sources`, `canonical_market_data` | Authenticated role-scoped access, provenance hashing, freshness & quarantine controls |
| **Public** | `GET /api/health` (service status & version only) | Zero PII, zero paths, zero secrets |

## 2. Database Security & Integrity

- **Referential & Domain Integrity**: `PRAGMA foreign_keys = ON`, `ON DELETE RESTRICT` preventing deletion of accounts/deals/trips/suppliers with financial history, `UNIQUE(voucher_no)`, partial unique `reversal_of`, `CHECK` constraints on enums and `amount > 0` / `amount_minor > 0`.
- **PostgreSQL Production Schema**: Delivered in `migrations/001_v5_enterprise_postgres.sql` with `NUMERIC(18,2)`/`BIGINT` minor units, `JSONB`, and `TIMESTAMPTZ`.
- **Backup & Restore Security**: `backup_manager.py` creates SQLite online backups, verifies `PRAGMA integrity_check`, encrypts with Fernet (`AES-128-CBC + HMAC-SHA256`), writes SHA-256 manifest, and validates checksum + integrity before atomic restore (`test_ent_04`).

## 3. Data Lifecycle Governance

1. **Collection**: Strict Pydantic schemas (`allow_inf_nan=False`, bounded strings/numbers) + SSRF URL checks + untrusted text sanitization.
2. **Validation**: Business-rule + data-quality validation; invalid external records preserved in `quarantined_records` rather than silently discarded.
3. **Storage**: Exact `Decimal` minor units, immutable `raw_ingestions` and `fx_snapshots`, SHA-256 content hashes.
4. **Access & Export**: Role-scoped APIs, `csv_safe()` formula guard, full non-truncated exports for authorized roles.
5. **Retention & Archival**: Financial records & audit logs are append-only/non-destructive (reversals create independent `REV-` entries); recommended minimum 7-year encrypted archive retention for financial records (subject to local Sudanese/UAE/KSA statutory confirmation).
