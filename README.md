# ARKANOS ENERGY OS — v5.0-ENTERPRISE

[![Enterprise CI/CD](https://github.com/muzansiddig/arkanos-energy-os-v5/actions/workflows/ci.yml/badge.svg)](https://github.com/muzansiddig/arkanos-energy-os-v5/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-C49230?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Enterprise-C49230?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20%7C%2017-336791?logo=postgresql&logoColor=white)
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

## Automated Verification & CI/CD

GitHub Actions (`.github/workflows/ci.yml`) validates every push on:
- **Unit, Security, SQLite & Secret Hygiene Suite**: `test_arkanos_v4_3.py`, `test_arkanos_v5_0.py`, `test_arkanos_enterprise.py`, `test_operational_excellence.py`, `pip-audit`
- **PostgreSQL 16 & PostgreSQL 17 Matrix**: double-pass idempotent migrations `001`–`004`, `test_financial_integrity_p0.py`, `tests/acceptance/test_01..13` (concurrency, triggers, idempotency, reversals, outbox, migrations, SQLite→PG migrator, full 12-module real-world operational cycle, graceful DB-outage `503`), plus isolated encrypted `pg_dump` / `pg_restore` DR drills.

```bash
python test_arkanos_v4_3.py
python -m pytest -v test_arkanos_v5_0.py test_arkanos_enterprise.py test_operational_excellence.py test_financial_integrity_p0.py tests/acceptance/
```

---

## Repository Map & Documentation

| File / Directory | Purpose |
| :--- | :--- |
| `arkanos_energy_os_v5_0.py` | Main FastAPI application (92 routes, RBAC, financial workflows, bilingual printable docs) |
| `accounting_gl.py` | Double-entry General Ledger engine, `Money`/minor-unit math, Financial Statements, Outbox |
| `security_engine.py` | HMAC-SHA256 v2 sessions, TOTP MFA, RBAC matrix, audit checkpoints, anomaly detection, production validator |
| `db_layer.py` | Unified SQLite / PostgreSQL adapter, `HybridRow`, serverless pool tuning, deadlock retry |
| `ui_frontend.py` & `ui_i18n.py` | 12-module Gold-themed responsive UI with 100% Arabic (`RTL`) / English (`LTR`) bilingual engine |
| `backup_manager.py` | Fernet-encrypted SQLite & native PostgreSQL backup/restore with SHA-256 verification |
| `sqlite_to_postgres_migrator.py` | Zero-data-loss read-only SQLite → PostgreSQL migrator with full financial reconciliation |
| `migrations/001..004_*.sql` | Idempotent versioned PostgreSQL 16/17 DDL, constraints, and double-entry triggers |
| `docs/enterprise_delivery/ENTERPRISE_PRODUCTION_DELIVERY_MANUAL.md` | 14-part Production Delivery & Cutover Runbook |
| `docs/enterprise_delivery/REAL_WORLD_OPERATIONAL_READINESS_REPORT.md` | Full operational audit, PG17 defect log & verification matrix |
| `docs/enterprise_delivery/OPERATOR_USER_GUIDE.md` | Daily role-based operator handbook |
