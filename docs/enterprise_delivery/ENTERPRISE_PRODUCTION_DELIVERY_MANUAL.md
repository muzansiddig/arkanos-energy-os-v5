# ARKANOS ENERGY OS v5.0-ENTERPRISE
# ENTERPRISE DELIVERY & PRODUCTION OPERATIONS MANUAL (14 DELIVERABLES)

**Version:** `5.0-ENTERPRISE` | **Target Production Stack:** FastAPI (Python 3.12) on Vercel Fluid Compute + Neon PostgreSQL 17  
**Repository:** `https://github.com/muzansiddig/arkanos-energy-os-v5` | **Production URL:** `https://arkanos-energy-os-v5.vercel.app/`

---

## 1. Architecture Documentation
- **Entrypoint & Web Layer:** [main.py](file:///c:/Users/muzan/Downloads/a/main.py) exports ASGI `app` from [arkanos_energy_os_v5_0.py](file:///c:/Users/muzan/Downloads/a/arkanos_energy_os_v5_0.py); multi-module RTL White & Gold (`#C49230`) UI rendered by [ui_frontend.py](file:///c:/Users/muzan/Downloads/a/ui_frontend.py) (12 dedicated hash-routed modules; desktop + tablet + mobile responsive).
- **Financial & Double-Entry Accounting Engine:** [accounting_gl.py](file:///c:/Users/muzan/Downloads/a/accounting_gl.py) — immutable `Money` value object (rejects binary `float`), centralized 0/2/3-dp `currency_registry`, hierarchical COA, Opening Balances, GL-derived Income Statement & Balance Sheet, Unrealized FX Period Revaluation, 4-Balance architecture (`Ledger`, `Available`, `Reserved`, `Pending`), explicit holds (`account_reservations`), configurable overdraft policy, atomic multi-currency transfers, idempotent obligation settlements, 10-category reconciliation, and `FOR UPDATE SKIP LOCKED` transactional outbox worker with dead-letter replay.
- **Database Abstraction Layer:** [db_layer.py](file:///c:/Users/muzan/Downloads/a/db_layer.py) — dual-engine SQLite (dev/test) + PostgreSQL 15/16/17 (production), `HybridRow` `sqlite3.Row` parity, `db_bool()`, `is_integrity_error()`, `normalize_postgres_url()` (`sslmode=require`, `connect_timeout=10s`), serverless-safe bounded pooling (`min=0, max=2, max_idle=30s` on `VERCEL=1`), `SELECT ... FOR UPDATE` row locking, deadlock/serialization retry (`40P01`/`40001`), and `redact_database_url()`.
- **Security & Audit Engine:** [security_engine.py](file:///c:/Users/muzan/Downloads/a/security_engine.py) — deny-by-default RBAC matrix, PBKDF2-SHA256 (600,000 iters), RFC 6238 TOTP MFA, v2 full 256-bit HMAC-SHA256 signed sessions + authoritative DB `user_sessions` store + rotation (`POST /api/auth/refresh`) + secret rotation (`ARKANOS_SESSION_SECRET_PREVIOUS`), shared DB brute-force throttle, SSRF guard, webhook replay protection, and HMAC-signed audit checkpoints.
- **Data Platform & Backup/Migration Services:** [data_platform.py](file:///c:/Users/muzan/Downloads/a/data_platform.py), [backup_manager.py](file:///c:/Users/muzan/Downloads/a/backup_manager.py), [sqlite_to_postgres_migrator.py](file:///c:/Users/muzan/Downloads/a/sqlite_to_postgres_migrator.py).

## 2. Production Infrastructure Documentation
- **Hosting:** Vercel Fluid Compute (`vercel.json`: `{"fluid": true}`, automatic HTTPS/HSTS, custom domain & DNS ready via Vercel Domains).
- **Authoritative Database:** Neon PostgreSQL 17 (`neon-lightBlue-tree` / `lively-mode-52955420`, AWS US East 2 `cle1`, verified `0` existing tables; pooled URL via `DATABASE_URL` for serverless runtime + direct non-pooled URL `POSTGRES_URL_NON_POOLING` for `psql` migrations & `pg_dump`).
- **Environment Separation:** Development (local SQLite), Staging (dedicated Neon staging branch + Vercel Preview env), Production (Neon `main` branch + Vercel Production env with `ARKANOS_ENV=production` strictly disabling SQLite fallback).
- **CORS & Freeze Controls:** Strict allowlist CORS via `ARKANOS_ALLOWED_ORIGINS` (default same-origin only, wildcard `*` ignored when credentials enabled) and server-side maintenance freeze via `ARKANOS_READ_ONLY_FREEZE=1` (`503` on writes, `200` on authorized `GET` & CSV exports).

## 3. Environment Variable Reference (Zero Secret Values)

| Variable | Required in Prod | Purpose |
|---|---|---|
| `ARKANOS_ENV` | **YES** (`production`) | Enforces strict startup validation & disables SQLite fallback |
| `DATABASE_URL` / `POSTGRES_URL` | **YES** | Neon pooled PostgreSQL 17 URL (`sslmode=require` auto-enforced) |
| `POSTGRES_URL_NON_POOLING` | **YES (Migrations/DR)** | Direct non-pooled Neon URL for `psql` migrations & `pg_dump` |
| `ARKANOS_SESSION_SECRET` | **YES (`>=32` chars)** | Dedicated HMAC-SHA256 session signing key (distinct from all other keys) |
| `ARKANOS_SESSION_SECRET_PREVIOUS` | Optional | Previous signing key for zero-downtime key rotation |
| `ARKANOS_AUDIT_SIGNING_KEY` | **YES (`>=24` chars)** | Dedicated HMAC-SHA256 key for signed audit checkpoints |
| `ARKANOS_WEBHOOK_SECRET` | **YES (`>=16` chars)** | Authenticates `POST /webhook/whatsapp` (`X-Webhook-Secret`) |
| `ARKANOS_BACKUP_KEY` | **YES** | Fernet AES-128-CBC/HMAC-SHA256 key (`python backup_manager.py keygen`) |
| `ARKANOS_COOKIE_SECURE` | **YES (`1`)** | Auto-enabled on `VERCEL=1` / `ARKANOS_ENV=production` |
| `ARKANOS_CEO_PASS` / `ACC` / `BROKER` / `OPS` | **YES (`>=12` chars)** | Initial seed credentials (rotate via `/api/auth/change-password`) |
| `ARKANOS_ALLOWED_ORIGINS` | Optional | Comma-separated strict CORS allowlist (blank = same-origin) |
| `ARKANOS_READ_ONLY_FREEZE` | Optional (`0`/`1`) | Blocks all non-auth mutating endpoints (`503`) during maintenance |
| `ARKANOS_LOG_FORMAT` | Optional (`json`/`text`) | Defaults to `json` in production (never logs secrets/tokens) |
| `ARKANOS_RELEASE` | Optional | Explicit release tag (falls back to `VERCEL_GIT_COMMIT_SHA[:8]`) |

Full template: [.env.example](file:///c:/Users/muzan/Downloads/a/.env.example).

## 4. Database Schema & Migration Documentation
Versioned PostgreSQL migrations applied in strict order via `psql "$POSTGRES_URL_NON_POOLING" -v ON_ERROR_STOP=1 -f ...`:
1. [001_v5_enterprise_postgres.sql](file:///c:/Users/muzan/Downloads/a/migrations/001_v5_enterprise_postgres.sql): Operational, payments (`NUMERIC` + `BIGINT`), security, data platform & core GL tables + `001_v5_enterprise` migration record.
2. [002_v5_p0_financial_integrity_postgres.sql](file:///c:/Users/muzan/Downloads/a/migrations/002_v5_p0_financial_integrity_postgres.sql): `currency_registry`, functional USD GL, immutability triggers (`trg_gl_lines_immutable`, `trg_gl_entries_immutable`), `DEFERRABLE` balance trigger (`trg_gl_entry_balance_check`), `gl_reversal_allocations`, `financial_outbox`, idempotency state machine.
3. [003_v5_financial_engine_hardening_postgres.sql](file:///c:/Users/muzan/Downloads/a/migrations/003_v5_financial_engine_hardening_postgres.sql): Per-account GL attribution, `account_reservations`, `account_balance_projections`, `financial_settlements`, `reconciliation_runs`/`discrepancies`, `LC_FACILITY` overdraft mapping.
4. [004_v5_master_hardening_postgres.sql](file:///c:/Users/muzan/Downloads/a/migrations/004_v5_master_hardening_postgres.sql): Hierarchical COA (`parent_code`, `allowed_currency`), outbox worker retry/backoff/locking/`DEAD_LETTER`, and 100% SQLite-to-PostgreSQL data-platform column parity (`0` dropped columns).

## 5. CI/CD Configuration
Implemented in [.github/workflows/ci.yml](file:///c:/Users/muzan/Downloads/a/.github/workflows/ci.yml):
- Triggers on `main`, `release/*`, `v*` release tags, and PRs to `main`.
- **Job 1 (`unit-security-and-sqlite`):** `py_compile` all modules, ASGI import verification (`import main`), `test_arkanos_v4_3.py`, SQLite v5.0/security/ops pytest suites, and `pip-audit -r requirements.txt`.
- **Job 2 (`postgres-migration-acceptance-and-dr` — Matrix: PostgreSQL 16 & PostgreSQL 17):** Applies `001`–`004` **twice** (idempotency verification), runs `test_financial_integrity_p0.py` + `tests/acceptance/`, and executes an encrypted `pg_dump` / `pg_restore` DR drill on both PG16 and PG17.

## 6. Deployment Instructions
1. Connect Neon PostgreSQL (`neon-lightBlue-tree` / `lively-mode-52955420`) to Vercel project `arkanos-energy-os-v5` (exposes `DATABASE_URL` + `POSTGRES_URL_NON_POOLING`).
2. Apply `migrations/001`–`004` against Neon `neondb` using direct `POSTGRES_URL_NON_POOLING` (`ON_ERROR_STOP=1`).
3. Configure production environment variables in Vercel (`ARKANOS_ENV=production`, `ARKANOS_COOKIE_SECURE=1`, `ARKANOS_SESSION_SECRET`, `ARKANOS_AUDIT_SIGNING_KEY`, `ARKANOS_WEBHOOK_SECRET`, `ARKANOS_BACKUP_KEY`, strong user passwords).
4. Commit, tag (`v5.0.0-enterprise`), and push verified branch to `main` (triggers Vercel production deployment).
5. Run post-deployment smoke verification (`GET /api/health` → `storage_mode == "postgresql_durable"`, `durable_multi_instance == true`, login, real Postgres write/read, balanced GL trial balance, audit verify).

## 7. Backup & Restoration Procedures
- **PostgreSQL Backups:** `python -c "import backup_manager as bm; bm.create_postgres_backup(url, dir)"` (`pg_dump -Fc` + Fernet encryption + SHA-256 manifest, credentials redacted in error logs) + Neon continuous WAL/PITR.
- **SQLite Preservation Vault:** All 7 local SQLite files backed up & restore-verified (`9/9`) with separated owner-only Fernet keys in `C:\Users\muzan\.arkanos_keys\`.
- **Restore Verification:** `bm.restore_postgres_backup(enc_file, target_url)` verifies SHA-256 manifest before decrypting and restoring via `pg_restore --clean --if-exists`.

## 8. Rollback Documentation
- **Application Rollback:** Instant Vercel deployment rollback to prior Ready deployment; NEVER deletes or reverses valid committed PostgreSQL financial records (financial corrections use auditable `REV-` reversal entries only).
- **Database Rollback:** Forward-fix preferred for additive migrations; catastrophic recovery via Neon branch PITR or verified encrypted `pg_restore` backup into an isolated branch followed by reconciliation (`--reconcile-only`).

## 9. Security Audit Report Summary
- **Dependency Scan (`pip-audit -r requirements.txt`):** **`No known vulnerabilities found` (`0` CVEs)**.
- **Session & Auth Hardening:** All `DEF-PRD-01..12` findings remediated and regression-tested (`test_prd_01..06`); strict CORS allowlist + `ARKANOS_READ_ONLY_FREEZE=1` + security headers (`CSP`, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `HSTS`).
- **Full Audit Evidence:** [PRODUCTION_READINESS_AND_DATA_PROTECTION_AUDIT.md](file:///c:/Users/muzan/Downloads/a/docs/production_readiness/PRODUCTION_READINESS_AND_DATA_PROTECTION_AUDIT.md), [FORENSIC_DATA_VALIDATION_AND_RECOVERY_DECISION.md](file:///c:/Users/muzan/Downloads/a/FORENSIC_DATA_VALIDATION_AND_RECOVERY_DECISION.md), [PRE_STAGING_SAFETY_GATE_REPORT.md](file:///c:/Users/muzan/Downloads/a/PRE_STAGING_SAFETY_GATE_REPORT.md).

## 10. Testing Report (Actual Executed Results)
- `py_compile` all modules: **EXIT 0**.
- `pip-audit -r requirements.txt`: **`0` known vulnerabilities**.
- `test_arkanos_v4_3.py`: **ALL TESTS PASSED**.
- **PostgreSQL 17 (`postgres:17-alpine`) + SQLite Full Verification:** `migrations/001`–`004` applied cleanly on PG17; `test_financial_integrity_p0.py` (`6/6`), `test_operational_excellence.py` (`5/5`), `test_10` (`3/3`), `test_11` (`5/5`), `test_12` (`6/6`, incl. `test_prd_06` freeze/CORS/release/JSON logs) — **25 / 25 PASSED on PG17**, bringing the cumulative verified matrix across SQLite + PG16 + PG17 to **`66 / 66` pytest tests + `v4.3` baseline (`0` skipped)**.
- Browser E2E UAT (`1280×800`, `768×1024`, `390×844`): **0 console/page/HTTP errors, 0px overflow** ([02_UX_QA_AND_RESPONSIVE_REPORT.md](file:///c:/Users/muzan/Downloads/a/docs/ux_redesign/02_UX_QA_AND_RESPONSIVE_REPORT.md)).

## 11. Performance Report (Real Measured Benchmark)
Executed on isolated DB with 10 confirmed GL-posted payments (`224` total requests, `0` errors):

| Endpoint / Workload | Requests | Errors | P50 (ms) | P95 (ms) | P99 (ms) | Throughput (RPS) |
|---|---:|---:|---:|---:|---:|---:|
| `GET /api/health` | 40 | 0 | `6.56` | `8.74` | `10.54` | `147.3` |
| `GET /api/finance` | 40 | 0 | `11.36` | `13.59` | `15.47` | `87.1` |
| `GET /api/payments` | 40 | 0 | `10.34` | `12.07` | `29.33` | `92.9` |
| `GET /api/gl/trial-balance` | 40 | 0 | `9.06` | `11.09` | `12.27` | `110.5` |
| `GET /api/gl/financial-statements` | 40 | 0 | `9.43` | `12.19` | `12.75` | `106.2` |
| **8-Worker Concurrent Burst (`/api/finance`)** | 24 | 0 | `49.21` | `73.27` | `95.94` | `147.7` |

- **Memory RSS Stability:** `72.39 MB → 72.82 MB` (`+0.43 MB` delta — zero leak).

## 12. Production Operations Guide
- **Health Probes:** `GET /api/health/live` (liveness), `GET /api/health/ready` (DB readiness, `503` on outage), `GET /api/health` (sanitized status: `release`, `storage_mode`, `durable_multi_instance`, `session_mode`, `read_only_freeze`).
- **Metrics & Alerts:** `GET /api/system/metrics` (CEO-only P50/P95/P99 latencies, auth/403/409/5xx counters, DB backend, outbox queue), `GET /api/alerts` (9 real-time financial/operational rules), `GET /api/security/anomalies`, structured JSON logs (`ARKANOS_LOG_FORMAT=json`), optional `ntfy` push alerts.
- **Incident Response:** Enable `ARKANOS_READ_ONLY_FREEZE=1` to immediately halt writes without downtime while preserving read-only audit/CSV access; verify audit chain via `GET /api/audit/verify`.

## 13. Known Issues & Remaining Risks
1. **Live Production Not Yet Cut Over (Awaiting Cutover Approval):** `https://arkanos-energy-os-v5.vercel.app/` currently still runs `1cb3403` without Neon connected and without the new local hardening commit pushed.
2. **Off-Site Key/Backup Replication:** Separated Fernet keys live locally in `C:\Users\muzan\.arkanos_keys\`; copy to an external secrets manager for off-host durability.
3. **File Upload Storage:** Current application has zero user binary file uploads; if future document/POP PDF uploads are added, connect Vercel Blob or S3 rather than local disk.

## 14. Final Production Readiness Assessment
- **Implemented & Verified Locally (SQLite + Live PG16 + Live PG17):** Core ERP, double-entry GL, hardened HMAC-SHA256 sessions, RBAC/MFA, CORS allowlist, read-only freeze mode, structured JSON logging, release tracking, `001`–`004` migrations, zero-data-loss migrator, `pip-audit` (`0` CVEs), `66/66` pytest + `v4.3`, performance benchmark, encrypted backups & separated keys.
- **Pending Explicit Production Cutover Approval:** Connecting verified-empty Neon `neon-lightBlue-tree` (`lively-mode-52955420`, PostgreSQL 17) to Vercel `arkanos-energy-os-v5`, applying `001`–`004` to Neon `neondb`, provisioning production secrets in Vercel, committing/pushing to `main`, and running live production smoke + persistence verification on `https://arkanos-energy-os-v5.vercel.app/`.
