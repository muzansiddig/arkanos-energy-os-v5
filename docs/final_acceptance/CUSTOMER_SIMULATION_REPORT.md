# Synthetic Customer Simulation Report (6 Personas)

**Execution Date:** 2026-12-19 / 2026-12-20  
**Base Git Commit:** `ca1fc319c32b6a86dc74c9ea7c7cf8f815cabf03` (`main`, untouched)  
**Isolated Staging Branch:** `staging/enterprise-acceptance-fixes`  
**Application Version:** `ARKANOS ENERGY OS v5.0-ENTERPRISE`  
**Isolated Test Environment:** Dedicated local FastAPI/Uvicorn staging server (`http://127.0.0.1:8199`) + isolated Docker `postgres:17-alpine` (`PostgreSQL 17.11`, DB `arkanos_staging` & `arkanos_src1_mig`)  
**SRC-1 Baseline (`arkanos_energy_v4.db`) SHA-256 Pre & Post:** `deb9191b5cae69cadd8181544cae75a8f8f75bc805ce5c75a53601c5f4e8504c` (**UNCHANGED**)  
**Tool Versions:** Python `3.12.10`, FastAPI `0.115.0`, Starlette `0.38.6`, Uvicorn `0.30.6`, Pydantic `2.9.2`, psycopg `3.3.10`, psycopg-pool `>=3.2`, cryptography `50.0.2`, pytest `8.3.3`, hypothesis `6.177.1`, pip-audit (`0` CVEs)  


| Scenario / Persona | Execution Channel | Workflows Executed | Observed Result | Status |
| :--- | :--- | :--- | :--- | :---: |
| **1. CEO (`ceo`)** | Live Staging HTTP + Raw PG17 Audit (`run_full_enterprise_acceptance.py` & `test_rw_01`) | Login, refresh token rotation, Executive Overview KPIs, approve `$125,000.50` payment, create bank accounts, reverse `$20,000.25` payment (caught & fixed `DEF-ACC-001`!), reject `$8,000` payment, execute `$10,000` treasury transfer, update FX rate, verify Trial Balance & Balance Sheet, close period `2025-01`, export 4 CSVs, verify audit chain | 100% persisted in PG17 and matched independent raw-SQL recalculation | **PASS (API/DB) / BLOCKED (Live Browser)** |
| **2. Accountant (`accountant`)** | Live Staging HTTP + Raw PG17 Audit | Login, inspect accounts, submit `$125,000.50` IN deal receipt (`PENDING`), attempt self-approval (blocked `403` SoD!), submit `$8,000` OUT payment (`PENDING` -> reserved `$8,000` from available balance), view GL Trial Balance & Financial Statements | SoD enforced; reservations exact; zero unauthorized mutations | **PASS (API/DB) / BLOCKED (Live Browser)** |
| **3. Operations / Dispatcher (`dispatcher`)** | Live Staging HTTP + Raw PG17 Audit | Login, register tanker, dispatch `40,000 L` trip (`$4,000` freight), print waybill, deliver `39,750 L` (`0.63%` loss > `0.5%` alert), log `$350` `OIL_CHANGE` maintenance (reserve reduced to `$650`), attempt `/api/users` & `/api/gl/trial-balance` (blocked `403`) | All fleet & loss calculations exact; RBAC enforced | **PASS (API/DB)** |
| **4. Commercial Broker (`broker`)** | Live Staging HTTP + Raw PG17 Audit | Login, create verified supplier, create B2B Vessel (`$37.5M`) & B2C Truck (`SAR`) deals, patch deal stage, render FCO HTML, attempt `/api/finance` & mass-assignment `paid_amount` (blocked `403` / `400`) | Commercial workflows intact; financial isolation enforced | **PASS (API/DB) / BLOCKED (Live Browser)** |
| **5. Normal / Unauthenticated User** | Live Staging HTTP (`86` protected routes) | Open landing page (`200`), attempt `85` protected endpoints without session (`401`/`403`), invalid login (`401`) | Clear localized error messages, zero data leakage | **PASS** |
| **6. Malicious / Careless User** | Live Staging HTTP (OWASP & Idempotency) | Duplicate idempotency submit (`X-Idempotent-Replay: true`), same key with altered amount (`409`), `NaN` payment (`422`), `6` brute-force logins (`429`), SQLi (`401`/`200` safe), XSS + `=CMD|` CSV injection (escaped & prefixed), missing CSRF header (`403` on `47/47` routes) | All attacks and careless retries neutralized safely | **PASS** |
