# Backend & API Verification Report (`92` Routes)

**Execution Date:** 2026-12-19 / 2026-12-20  
**Base Git Commit:** `ca1fc319c32b6a86dc74c9ea7c7cf8f815cabf03` (`main`, untouched)  
**Isolated Staging Branch:** `staging/enterprise-acceptance-fixes`  
**Application Version:** `ARKANOS ENERGY OS v5.0-ENTERPRISE`  
**Isolated Test Environment:** Dedicated local FastAPI/Uvicorn staging server (`http://127.0.0.1:8199`) + isolated Docker `postgres:17-alpine` (`PostgreSQL 17.11`, DB `arkanos_staging` & `arkanos_src1_mig`)  
**SRC-1 Baseline (`arkanos_energy_v4.db`) SHA-256 Pre & Post:** `deb9191b5cae69cadd8181544cae75a8f8f75bc805ce5c75a53601c5f4e8504c` (**UNCHANGED**)  
**Tool Versions:** Python `3.12.10`, FastAPI `0.115.0`, Starlette `0.38.6`, Uvicorn `0.30.6`, Pydantic `2.9.2`, psycopg `3.3.10`, psycopg-pool `>=3.2`, cryptography `50.0.2`, pytest `8.3.3`, hypothesis `6.177.1`, pip-audit (`0` CVEs)  


## Automated OpenAPI Discovery & Live Staging Sweep (`http://127.0.0.1:8199/`)

| Check | Measured Count / Result | Status | Notes |
| :--- | :--- | :---: | :--- |
| OpenAPI Routes Discovered | **`92`** routes | **PASS** | Complete coverage of all FastAPI endpoints |
| Unauthenticated Sweep on Protected Routes | **`86`** tested | **PASS** | Only `POST /api/auth/logout` returned `200` (intentional idempotent cookie-clear endpoint with zero data exposure); **`0`** unauthorized data leaks across all `85` protected endpoints |
| CSRF Enforcement (`X-Requested-With: arkanos`) | **`47`** mutating routes tested | **PASS** | **`0` bypasses** — 100% rejected with HTTP `403` |
| Schema Validation (`POST /api/deals` invalid payload) | HTTP **`422`** | **PASS** | Structured Pydantic validation error |
| Financial Input Validation (`NaN` payment amount) | HTTP **`422`** | **PASS** | Rejected before DB touch |
| RBAC: Broker -> `GET /api/finance` | HTTP **`403`** | **PASS** | Enforced server-side |
| RBAC: Dispatcher -> `GET /api/users` | HTTP **`403`** | **PASS** | Enforced server-side |
| RBAC: Dispatcher -> `GET /api/gl/trial-balance` | HTTP **`403`** | **PASS** | Enforced server-side |
| RBAC/SoD: Accountant -> `POST /api/payments/999/approve` | HTTP **`403`** | **PASS** | Segregation of duties enforced |
| Stack Trace Leakage in Error Responses | **`False`** | **PASS** | Correlation IDs returned, zero Python tracebacks exposed |
| Idempotency Replay (`POST /api/payments`) | `200` + `X-Idempotent-Replay: true` | **PASS** | Same payment ID returned, zero duplicate ledger rows |
| Idempotency Payload Conflict (same key, changed amount) | HTTP `409` | **PASS** | Rejected cleanly |
| CSV Exports (`deals`, `trips`, `payments`, `audit`) | `200 text/csv` + formula sanitization | **PASS** | Verified with `=CMD|...` formula injection neutralized |
| Printable Bilingual HTML Docs (`?lang=en` & `?lang=ar`) | `200 text/html` (`dir="ltr"` / `dir="rtl"`) | **PASS** | Voucher, Statement, Waybill, FCO verified |
| Graceful DB Outage (`test_rw_02`) | `/health/live` `200`, `/health/ready` `503`, API `503 DATABASE_UNAVAILABLE` | **PASS** | Instant recovery upon DB reconnect |
