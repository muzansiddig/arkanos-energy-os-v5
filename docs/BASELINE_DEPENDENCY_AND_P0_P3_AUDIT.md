# ARKANOS ENERGY OS — Baseline Dependency Map & P0–P3 Audit Classification

## 1. Cross-Module Data Dependency Matrix

| Module / Service | Creates | Reads | Modifies | Consumes |
|---|---|---|---|---|
| Auth & IAM (`security_engine.py`, `/api/auth/*`, `/api/users*`) | `users`, `user_sessions`, `login_throttle`, `audit_logs` | `users`, `user_sessions`, `login_throttle` | `users.password_hash`, `users.role`, `users.is_active` | RBAC `ROLE_PERMISSIONS` |
| Commercial Desk (`/api/suppliers`, `/api/deals*`) | `suppliers`, `deals`, `audit_logs` | `suppliers`, `deals`, `fx_rates` | `deals.docs_stage`, `deals.due_date` (paid totals blocked!) | `MARGIN_FLOORS`, `qualify_deal()` |
| Fleet & Logistics (`/api/trucks`, `/api/trips*`, `/api/maintenance`) | `trucks`, `trips`, `maintenance_logs`, `audit_logs` | `trucks`, `trips`, `maintenance_logs` | `trips.trip_status/loss`, `trucks.operating_hours/last_service_hours` | `LOSS_TOLERANCE_PCT` |
| Payment & Treasury Engine (`/api/accounts*`, `/api/payments*`) | `payment_accounts`, `payments`, `payment_state_transitions`, `idempotency_keys`, `security_anomalies`, `audit_logs` | `payment_accounts`, `payments`, `deals`, `trips`, `suppliers`, `fx_rates`, `fx_snapshots` | `payments.status`, `deals.paid_amount/settlement_status`, `trips.payment_collected`, `payment_accounts.is_active` | `Decimal` precision, `VALID_PAYMENT_TRANSITIONS`, `APPROVAL_THRESHOLD_USD` |
| FX & Snapshots (`/api/fx*`) | `fx_rates`, `fx_snapshots`, `security_anomalies`, `audit_logs` | `fx_rates`, `fx_snapshots` | `fx_rates.per_usd` (never overwrites `fx_snapshots`) | `EVENT_BUS` |
| Data Platform (`data_platform.py`, `/api/data/*`, `/api/ai/query`, `/api/events/stream`) | `data_sources`, `raw_ingestions`, `data_events`, `quarantined_records`, `canonical_market_data`, `reconciliation_decisions`, `external_actions_log` | All data platform tables + RBAC-filtered operational/FX views | `data_sources` health/quota, `data_events.status` | `validate_outbound_url`, `sanitize_untrusted_text`, `compute_freshness`, `reconcile_metric` |
| Audit & Recovery (`backup_manager.py`, `migrations/migration_runner.py`, `/api/audit/*`) | `audit_checkpoints`, `schema_migrations`, encrypted `.enc` backups & `.manifest.json` | `audit_logs`, external `audit_checkpoints.jsonl` | Schema migrations only (append-only audit logs) | `Fernet`, SHA-256, HMAC-SHA256 |

## 2. Prioritized Audit Findings (P0 – P3)

| Priority | Finding | Status | Evidence |
|---|---|---|---|
| **P0** | Reference v5.0 double-subtraction bug on payment reversal (`account_balance` vs `cashflow`) | **REMEDIATED** | `EFFECTIVE_LEDGER_FILTER` (`test_01`, `test_11`, Browser UAT) |
| **P0** | Frontend `req()` CSRF header overwrite on `Idempotency-Key` calls (`403 CSRF`) | **REMEDIATED** | Fixed in `UI_HTML` (`test_16`, Browser UAT Round 2) |
| **P0** | Floating-point monetary arithmetic & missing DB-level constraints/minor units | **REMEDIATED** | `Decimal` + `amount_minor` + FK/UNIQUE/CHECK (`test_10`, `test_16`) |
| **P0** | Memory-only sessions & missing immediate revocation on user deactivation/role change | **REMEDIATED** | DB-backed `user_sessions` + `/api/users/*` (`test_ent_01`) |
| **P0** | Local DB hash chain vulnerable to privileged DBA full rewrite | **REMEDIATED** | HMAC-SHA256 external `audit_checkpoints.jsonl` (`test_ent_02`) |
| **P0** | Missing PostgreSQL production DDL, pooling & versioned migration tracking | **REMEDIATED** | `db_layer.py`, `001_v5_enterprise_postgres.sql`, `migration_runner.py`, `alembic.ini` (`test_ent_04`, `test_ent_07`) |
| **P0** | Missing explicit payment state machine & immutable transition ledger | **REMEDIATED** | `VALID_PAYMENT_TRANSITIONS` + `payment_state_transitions` + `/api/payments/{pid}/transitions` (`test_ent_07`) |
| **P1** | No TOTP MFA for `holding_ceo` | **OPEN (Phase 2)** | Tracked in `SECURITY_REMEDIATION_ROADMAP.md` |
| **P1** | Live PostgreSQL 16 staging integration test & online `pip-audit` CVE scan | **OPEN (Pre-Cutover)** | Blocked by offline sandbox; required in staging CI/CD |
| **P2** | Embedded SPA CSP `'unsafe-inline'`; missing `LOGIN_SUCCESS`/`EXPORT_CSV` audit entries | **OPEN (Phase 2)** | Tracked in `ENTERPRISE_SECURITY_RISK_REGISTER.md` |
| **P3** | Live paid external provider keys (EIA, AIS, Marine Weather) unprovisioned | **DISCLOSED** | Marked `PENDING_VERIFICATION`/`DISABLED` in `data_sources` |
