# ARKANOS ENERGY OS — v5.0-ENTERPRISE

[![Enterprise CI/CD](https://github.com/muzansiddig/arkanos-energy-os-v5/actions/workflows/ci.yml/badge.svg)](https://github.com/muzansiddig/arkanos-energy-os-v5/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-C49230?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Enterprise-C49230?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20%7C%2017-336791?logo=postgresql&logoColor=white)
![Automated Tests](https://img.shields.io/badge/Automated%20Suites-70%2F70%20Passing-2E7D32)
![Dependencies](https://img.shields.io/badge/pip--audit-0%20CVEs-2E7D32)
![Bilingual](https://img.shields.io/badge/UI-Arabic%20RTL%20%7C%20English%20LTR-C49230)

**ARKANOS ENERGY OS v5.0-ENTERPRISE** (A Subsidiary of **ARKANOS HOLDING**) is a production-grade oil & energy trading, logistics, treasury, and double-entry General Ledger operating platform built with **FastAPI**, **PostgreSQL 16/17 (Neon)**, and a bilingual (**Arabic RTL / English LTR**) enterprise Gold UI (`#C49230`).

- **Live Production URL:** https://arkanos-energy-os-v5.vercel.app/
- **Repository:** https://github.com/muzansiddig/arkanos-energy-os-v5

---

## Local Development & Preview Login Credentials | بيانات تسجيل الدخول (بيئة التطوير والمعاينة المحلية)

> **Security Notice / تنبيه أمني:** The table below contains **local development / UAT preview credentials only**. Never commit real production secrets to Git. In production (Vercel), credentials are injected securely through encrypted Environment Variables (`ARKANOS_CEO_PASS`, `ARKANOS_ACC_PASS`, `ARKANOS_BROKER_PASS`, `ARKANOS_OPS_PASS`).

| Role / الدور | System Role | Username / اسم المستخدم | Local Dev Password / كلمة المرور المحلية | Scope / الصلاحيات |
| :--- | :--- | :--- | :--- | :--- |
| **Executive Director (المدير التنفيذي)** | `holding_ceo` | `ceo` | `CeoPass12345` | Full access: all 12 modules, payment approvals/reversals, period closing, treasury transfers, user/role management, audit & backups |
| **Financial Accountant (المحاسب المالي)** | `accountant` | `accountant` | `AccPass12345` | Payments, accounts, receivables, cash flow, General Ledger, Financial Statements, customer statements & CSV exports |
| **Commercial Broker (وسيط الصفقات)** | `broker` | `broker` | `BrokerPass12345` | Commercial deals (B2B Vessel / B2C Truck / B2C Drum), suppliers, WhatsApp leads, FCO docs & customer statements |
| **Fleet Dispatcher (مشرف العمليات والأسطول)** | `dispatcher` | `dispatcher` | `OpsPass12345` | Trips, delivery & transit loss tracking, waybills, fleet trucks & maintenance logs |

---

## Core Enterprise Modules (12 Dedicated Views)

| Domain | Modules & Capabilities |
| :--- | :--- |
| **Executive** | Live multi-currency KPIs, real-time 9-rule alerts, recent activity feed, display currency switcher (`USD`, `SAR`, `AED`, `SDG`) |
| **Commercial Operations** | B2B Vessel / B2C Tanker / B2C Drum deals, margin-floor controls with CEO override auditing, stage workflow (`LOI → FCO → NCNDA/IMFPA → POP → CONTRACTED`), printable bilingual FCOs, verified suppliers & HMAC-signed WhatsApp lead webhook |
| **Treasury & Payments** | Multi-currency payment accounts (`CASH`, `BANK`, `MOBILE_WALLET`, `LC_FACILITY`), masked account refs, receipt/payment vouchers (`RV`/`PV`), approval threshold + Segregation of Duties, immutable reversal counter-entries (`REV`), idempotency keys, inter-account treasury transfers, printable bilingual vouchers & customer statements, formula-safe CSV exports |
| **Accounting & General Ledger** | Double-entry Chart of Accounts, database-enforced `Total Debits = Total Credits` triggers, integer minor-unit `Decimal` precision (`ROUND_HALF_UP`), immutable FX snapshots, multi-currency Trial Balance, live **Income Statement (P&L)** & **Balance Sheet** (`Assets = Liabilities + Equity + Net Income`), fiscal period closing, bank reconciliation & transactional outbox |
| **Logistics & Fleet** | Tanker fleet registry, trip dispatch, automatic 25% maintenance reserve calculation, delivery & transit loss tolerance alerting, printable bilingual waybills, maintenance logs with automatic service-hour reset |
| **Security, IAM & Intelligence** | Full 256-bit HMAC-SHA256 v2 signed sessions with DB-backed instant revocation on logout/role-change/deactivation, zero-downtime key rotation, TOTP 2FA (MFA), deny-by-default RBAC, SHA-256 tamper-evident audit hash chain + signed external checkpoints, fraud/anomaly detection, read-only maintenance freeze mode (`ARKANOS_READ_ONLY_FREEZE=1`), graceful DB-outage `503`, and read-only role-scoped analytics AI |

---

## Quickstart (Local Development)

### 1. Install Dependencies
```bash
python -m pip install -r requirements.txt
```

### 2. Run Local Server (Windows PowerShell)
```powershell
$env:ARKANOS_CEO_PASS="CeoPass12345"
$env:ARKANOS_ACC_PASS="AccPass12345"
$env:ARKANOS_BROKER_PASS="BrokerPass12345"
$env:ARKANOS_OPS_PASS="OpsPass12345"
$env:ARKANOS_WEBHOOK_SECRET="local-dev-webhook-secret"
python -m uvicorn arkanos_energy_os_v5_0:app --host 127.0.0.1 --port 8000
```

### 3. Run Local Server (Linux / macOS)
```bash
export ARKANOS_CEO_PASS="CeoPass12345"
export ARKANOS_ACC_PASS="AccPass12345"
export ARKANOS_BROKER_PASS="BrokerPass12345"
export ARKANOS_OPS_PASS="OpsPass12345"
export ARKANOS_WEBHOOK_SECRET="local-dev-webhook-secret"
uvicorn arkanos_energy_os_v5_0:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/` and use the top-right **EN / العربية** button to switch seamlessly between English (`LTR`) and Arabic (`RTL`) across the entire interface and all printable documents.

---

## Production Architecture (Vercel + Neon PostgreSQL 17)

1. **Apply PostgreSQL Migrations (`001`–`004`):**
   ```bash
   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/001_v5_enterprise_postgres.sql
   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/002_v5_p0_financial_integrity_postgres.sql
   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/003_v5_financial_engine_hardening_postgres.sql
   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f migrations/004_v5_master_hardening_postgres.sql
   ```
2. **Configure Production Environment Variables** (see `.env.example` for full documentation):
   - `ARKANOS_ENV=production`
   - `ARKANOS_COOKIE_SECURE=1`
   - `DATABASE_URL` / `POSTGRES_URL` (Neon PostgreSQL 16/17 with `sslmode=require`)
   - `ARKANOS_SESSION_SECRET` (dedicated >=32-char secret)
   - `ARKANOS_AUDIT_SIGNING_KEY` (dedicated >=24-char secret, distinct from session secret)
   - `ARKANOS_WEBHOOK_SECRET` (dedicated >=16-char secret)
   - `ARKANOS_BACKUP_KEY` (Fernet key for encrypted `pg_dump` backups)
   - `ARKANOS_ALLOWED_ORIGINS` (strict allowlist origin, no wildcard `*`)
   - `ARKANOS_CEO_PASS`, `ARKANOS_ACC_PASS`, `ARKANOS_BROKER_PASS`, `ARKANOS_OPS_PASS` (>=12 chars each)
3. **Health & Readiness Probes:**
   - `GET /api/health/live` — liveness probe
   - `GET /api/health/ready` — verifies live PostgreSQL connectivity (`200` ready / `503` degraded)
   - `GET /api/health` — sanitized storage mode (`postgresql_durable`), multi-instance durability & freeze status

---

## Quality Assurance & Comprehensive Testing Matrix (12 Disciplines) | مصفوفة الاختبارات الشاملة وضمان الجودة

ARKANOS ENERGY OS v5.0-ENTERPRISE is validated across **12 independent enterprise testing disciplines** covering legacy regression, financial double-entry invariants, live PostgreSQL 16/17 constraints, OWASP security, concurrency, load benchmarking, and disaster recovery.

> **Full Master Testing Catalog (AR/EN):** See [`docs/TESTING_CATALOG.md`](docs/TESTING_CATALOG.md) for the complete catalog of all test files, scenarios, methodologies, commands, and evidence.  
> **Enterprise Acceptance Dossier (13 Reports):** See [`docs/final_acceptance/FINAL_ENTERPRISE_ACCEPTANCE_REPORT.md`](docs/final_acceptance/FINAL_ENTERPRISE_ACCEPTANCE_REPORT.md).

| # | Testing Discipline / نوع الاختبار | Scope & Verification Target | Test Suites / Tooling | Latest Verified Result |
| :-: | :--- | :--- | :--- | :--- |
| **1** | **Legacy Backward-Compatibility Regression** | Preserves all original v4.3 workflows (auth, deals, fleet, trips, maintenance, FX, WhatsApp leads, CSV, audit) | `test_arkanos_v4_3.py` | **PASS** (All tests passed) |
| **2** | **Core v5.0 Functional & Enterprise API** | Payment accounts, RV/PV vouchers, approvals, reversals, transfers, idempotency, RBAC, RBAC-scoped AI, bilingual docs | `test_arkanos_v5_0.py`, `test_arkanos_enterprise.py` | **PASS** (100% passing) |
| **3** | **92-Route Full OpenAPI Surface Sweep** | Unauthenticated rejection (85/85 data endpoints), CSRF enforcement (47/47 mutations), schema validation, RBAC denial | Live staging sweep against all 92 OpenAPI routes | **PASS** (0 leaks, 0 CSRF bypasses) |
| **4** | **P0 Financial Integrity & Property-Based Math** | `Decimal` minor-unit precision (`ROUND_HALF_UP`), immutable FX snapshots, balanced GL (`Dr = Cr`), period closing, outbox | `test_financial_integrity_p0.py`, `hypothesis`, raw-SQL PG17 reconciliation | **PASS** (`$0.00` variance across 6 JEs & Balance Sheet) |
| **5** | **Database Integrity, Triggers & Migrations** | PG 16/17 double-pass idempotent migrations `001`–`004` (41 tables, 5 triggers, 78 indexes, 595 constraints), FK/NOT NULL/immutability enforcement | `tests/acceptance/test_05..09`, live PG17 DDL/trigger tests | **PASS** (Triggers & constraints enforced at DB layer) |
| **6** | **Zero-Loss SQLite → PostgreSQL Migration** | Read-only migration of baseline `SRC-1` (`arkanos_energy_v4.db`) to PG17 with 35-table count, balance & audit-chain parity | `sqlite_to_postgres_migrator.py`, `tests/acceptance/test_12_sqlite_to_pg_migrator.py` | **PASS** (35/35 tables, 0 exceptions, `SRC-1` SHA-256 unchanged) |
| **7** | **Concurrency, Idempotency & Race Conditions** | Parallel duplicate submissions, double-spend prevention, replay headers (`X-Idempotent-Replay`), `409` payload mismatch | `tests/acceptance/test_01..04`, `test_10_concurrency_and_failure_recovery.py` | **PASS** (Single execution guaranteed under concurrency) |
| **8** | **OWASP Top 10, ASVS & Cryptography Security** | HMAC-SHA256 v2 sessions, DB revocation, TOTP MFA, brute-force `429`, SQLi, XSS escaping, CSV formula sanitization, SSRF, CSP/headers, `pip-audit` | `test_operational_excellence.py`, OWASP staging probe, `pip-audit` | **PASS** (0 CVEs, 186-row audit hash chain `ok=True`) |
| **9** | **Load, Latency & Connection Pool Benchmarks** | Controlled `1`, `10`, `50`, and `100` concurrent users against live PostgreSQL 17 with `psycopg-pool` | Concurrent staging load harness (`psycopg[binary,pool]`) | **PASS** (1u P50 `25.63 ms`, 100u `112.26 RPS`, `0%` errors) |
| **10** | **Operational Resilience & Disaster Recovery** | Graceful DB-outage `503` handling, read-only freeze mode, Fernet-encrypted `pg_dump` / `pg_restore` with SHA-256 verification | `tests/acceptance/test_11..13`, `backup_manager.py`, CI PG16/PG17 DR drill | **PASS** (Full round-trip DR verified) |
| **11** | **Full 12-Module Real-World Operational Cycle** | End-to-end commercial deal → delivery → maintenance → multi-currency receipt/payout/reversal → GL P&L/Balance Sheet | `tests/acceptance/test_13_real_world_operational_cycle.py` | **PASS** (69/69 pytest + 1/1 v4.3 = **70/70** passing) |
| **12** | **Frontend Static, i18n, Accessibility & Browser UAT** | JS syntax (`node --check`), 100% AR/EN translation coverage (321 texts / 32 attrs), WCAG `<label for>` + ARIA audit, live browser checks | `ui_frontend.py`, `ui_i18n.py`, WCAG static audit, Chromium UAT | **PARTIAL** (Static/i18n PASS; 73/86 explicit labels; post-`8a14abc` interactive browser pass tracked in `DEF-ACC-007`) |

### Automated CI/CD & Local Execution

GitHub Actions (`.github/workflows/ci.yml`) validates every push across **3 parallel jobs**:
1. **Unit, Security, SQLite & Secret Hygiene**: `test_arkanos_v4_3.py`, `test_arkanos_v5_0.py`, `test_arkanos_enterprise.py`, `test_operational_excellence.py`, `pip-audit`.
2. **PostgreSQL 16 & PostgreSQL 17 Matrix**: double-pass idempotent migrations `001`–`004`, `test_financial_integrity_p0.py`, `tests/acceptance/test_01..13`, and isolated encrypted `pg_dump` / `pg_restore` DR drills.

```bash
# Run legacy v4.3 regression suite
python test_arkanos_v4_3.py

# Run complete v5.0, Enterprise, Security, P0 Financial Integrity & Acceptance suites
python -m pytest -v test_arkanos_v5_0.py test_arkanos_enterprise.py test_operational_excellence.py test_financial_integrity_p0.py tests/acceptance/

# Run dependency vulnerability scan
pip-audit -r requirements.txt
```

---

## Repository Map & Documentation

| File / Directory | Purpose |
| :--- | :--- |
| `arkanos_energy_os_v5_0.py` | Main FastAPI application (92 routes, RBAC, financial workflows, bilingual printable docs) |
| `accounting_gl.py` | Double-entry General Ledger engine, `Money`/minor-unit math, Financial Statements, Outbox |
| `security_engine.py` | HMAC-SHA256 v2 sessions, TOTP MFA, RBAC matrix, audit checkpoints, anomaly detection, production validator |
| `db_layer.py` | Unified SQLite / PostgreSQL adapter, `HybridRow`, `psycopg-pool` connection pooling, JSONB param safety, deadlock retry |
| `ui_frontend.py` & `ui_i18n.py` | 12-module Gold-themed responsive UI with 100% Arabic (`RTL`) / English (`LTR`) bilingual engine |
| `backup_manager.py` | Fernet-encrypted SQLite & native PostgreSQL backup/restore with SHA-256 verification |
| `sqlite_to_postgres_migrator.py` | Zero-data-loss read-only SQLite → PostgreSQL migrator with full financial reconciliation |
| `migrations/001..004_*.sql` | Idempotent versioned PostgreSQL 16/17 DDL, constraints, and double-entry triggers |
| `docs/TESTING_CATALOG.md` | Master Bilingual Catalog of all 12 testing disciplines, suites, metrics, and execution commands |
| `docs/final_acceptance/` | 13-report Enterprise Acceptance & Production Readiness Certification Dossier (`FINAL_ENTERPRISE_ACCEPTANCE_REPORT.md`, `DEFECT_REGISTER.md`, `PRODUCTION_READINESS_SCORECARD.md`, etc.) |
| `docs/enterprise_delivery/ENTERPRISE_PRODUCTION_DELIVERY_MANUAL.md` | 14-part Production Delivery & Cutover Runbook |
| `docs/enterprise_delivery/REAL_WORLD_OPERATIONAL_READINESS_REPORT.md` | Full operational audit, PG17 defect log & verification matrix |
| `docs/enterprise_delivery/OPERATOR_USER_GUIDE.md` | Daily role-based operator handbook |
