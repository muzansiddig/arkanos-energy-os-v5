# Feature & Business Workflow Coverage Matrix

**Execution Date:** 2026-12-19 / 2026-12-20  
**Base Git Commit:** `ca1fc319c32b6a86dc74c9ea7c7cf8f815cabf03` (`main`, untouched)  
**Isolated Staging Branch:** `staging/enterprise-acceptance-fixes`  
**Application Version:** `ARKANOS ENERGY OS v5.0-ENTERPRISE`  
**Isolated Test Environment:** Dedicated local FastAPI/Uvicorn staging server (`http://127.0.0.1:8199`) + isolated Docker `postgres:17-alpine` (`PostgreSQL 17.11`, DB `arkanos_staging` & `arkanos_src1_mig`)  
**SRC-1 Baseline (`arkanos_energy_v4.db`) SHA-256 Pre & Post:** `deb9191b5cae69cadd8181544cae75a8f8f75bc805ce5c75a53601c5f4e8504c` (**UNCHANGED**)  
**Tool Versions:** Python `3.12.10`, FastAPI `0.115.0`, Starlette `0.38.6`, Uvicorn `0.30.6`, Pydantic `2.9.2`, psycopg `3.3.10`, psycopg-pool `>=3.2`, cryptography `50.0.2`, pytest `8.3.3`, hypothesis `6.177.1`, pip-audit (`0` CVEs)  


| Module / Workflow | Backend Routes | DB Persistence (PG17) | UI View | Validation & RBAC | Automated Test Coverage | Live Browser Status | Overall Status |
| :--- | :--- | :---: | :--- | :---: | :--- | :--- | :--- |
| Authentication, Refresh, Logout & MFA | `/api/auth/*` (7 routes) | `users`, `user_sessions`, `login_throttle` | `#login_stage`, `#view_security` | PBKDF2-600k, HMAC-v2, TOTP, 429 throttle | `test_prd_01`, `test_rw_01`, `test_ent_*` | Login screen verified (`final_step_2.png`) | **VERIFIED (Backend) / PARTIAL (Browser)** |
| Executive Dashboard & Alerts | `/api/dashboard-data`, `/api/alerts` | Multi-table live aggregation | `#view_overview` | Role-scoped KPI redaction | `test_rw_01`, Phase 3 harness | Prior UAT screenshot; post-8a14abc `BLOCKED` | **VERIFIED (Backend) / BLOCKED (Live EN Browser)** |
| Commercial Deals & FCO | `POST/PATCH /api/deals`, `/api/docs/fco/{id}` | `deals`, `audit_logs` | `#view_deals` | Margin floors, CEO override, no direct `paid_amount` | `test_rw_01`, Phase 3/7 harness | Prior UAT; post-8a14abc `BLOCKED` | **VERIFIED (Backend)** |
| Suppliers & WhatsApp Webhook | `/api/suppliers`, `/webhook/whatsapp` | `suppliers`, `whatsapp_leads`, `webhook_nonces` | `#view_suppliers` | HMAC + replay nonce check | `test_arkanos_v5_0`, `test_rw_01` | Prior UAT | **VERIFIED (Backend)** |
| Payment Accounts & Treasury Transfer | `/api/accounts/*` (7 routes) | `payment_accounts`, `account_reservations`, `gl_*` | `#view_accounts` | Masked refs, overdraft policy, atomic GL transfer | `test_fe_01..03`, `test_rw_01`, Phase 3 | Post-8a14abc `BLOCKED` | **VERIFIED (Backend)** |
| Payments, Approvals, Rejections, Reversals & Vouchers | `/api/payments/*`, `/api/docs/voucher/{id}` | `payments`, `payment_state_transitions`, `gl_*` | `#view_payments` | SoD, `$5k` threshold, idempotency, immutable reversals (`DEF-ACC-001` fixed!) | `test_01..04`, `test_13`, Phase 3 | Post-8a14abc `BLOCKED` | **VERIFIED (Staging Branch)** |
| Receivables, Cash Flow & Statements | `/api/finance`, `/api/docs/statement` | Live `deals` + `payments` | `#view_receivables` | Aging buckets, overdue detection, bilingual HTML | `test_08`, `test_rw_01`, Phase 3 | Post-8a14abc `BLOCKED` | **VERIFIED (Backend)** |
| General Ledger, Financial Statements, Periods & Recon | `/api/gl/*` (17 routes) | `gl_accounts`, `gl_journal_*`, `gl_fiscal_periods`, `gl_bank_reconciliations`, `financial_outbox` | `#view_gl` (`gl_stmts` added) | DB triggers (`Dr==Cr`, immutability), closed-period lock | `test_p0_01..06`, `test_10..13`, Phase 3 | Post-8a14abc `BLOCKED` | **VERIFIED (Backend)** |
| FX Rates & Holding Transfers | `/api/fx`, `/api/fx/snapshots`, `/api/holding/transfer` | `fx_rates`, `fx_snapshots`, `holding_transfers` | `#view_fx` | Immutable historical snapshots, CEO-only | `test_09_3`, `test_rw_01`, Phase 3 | Prior UAT | **VERIFIED (Backend)** |
| Fleet, Trips, Waybills & Maintenance | `/api/trucks`, `/api/trips/*`, `/api/maintenance`, `/api/docs/waybill/{id}` | `trucks`, `trips`, `maintenance_logs` | `#view_trips`, `#view_fleet` | 25% reserve, loss % alert (`>0.5%`), oil-change reset | `test_arkanos_v4_3`, `test_rw_01`, Phase 3 | Prior UAT | **VERIFIED (Backend)** |
| Market Intel, Data Quality & AI Query | `/api/data/*`, `/api/ai/query`, `/api/events/stream` | `data_sources`, `raw_ingestions`, `canonical_market_data`, `quarantined_records` | `#view_intelligence` | Read-only AI prompt-injection guard, freshness TTL | `test_09_4`, `test_arkanos_enterprise` | Prior UAT | **VERIFIED (Backend)** |
| IAM, RBAC, Audit Chain, Anomalies, Backups & Metrics | `/api/users/*`, `/api/audit/*`, `/api/security/*`, `/api/metrics`, `/api/system/backup` | `users`, `audit_logs`, `audit_checkpoints`, `security_anomalies` | `#view_security` | Instant session revocation, SHA-256 chain, Fernet backup | `test_07`, `test_09_1`, `test_ops_*`, `test_13` | Post-8a14abc `BLOCKED` | **VERIFIED (Backend)** |
