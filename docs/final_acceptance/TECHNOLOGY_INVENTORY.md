# Technology Inventory — ARKANOS ENERGY OS v5.0-ENTERPRISE

**Execution Date:** 2026-12-19 / 2026-12-20  
**Base Git Commit:** `ca1fc319c32b6a86dc74c9ea7c7cf8f815cabf03` (`main`, untouched)  
**Isolated Staging Branch:** `staging/enterprise-acceptance-fixes`  
**Application Version:** `ARKANOS ENERGY OS v5.0-ENTERPRISE`  
**Isolated Test Environment:** Dedicated local FastAPI/Uvicorn staging server (`http://127.0.0.1:8199`) + isolated Docker `postgres:17-alpine` (`PostgreSQL 17.11`, DB `arkanos_staging` & `arkanos_src1_mig`)  
**SRC-1 Baseline (`arkanos_energy_v4.db`) SHA-256 Pre & Post:** `deb9191b5cae69cadd8181544cae75a8f8f75bc805ce5c75a53601c5f4e8504c` (**UNCHANGED**)  
**Tool Versions:** Python `3.12.10`, FastAPI `0.115.0`, Starlette `0.38.6`, Uvicorn `0.30.6`, Pydantic `2.9.2`, psycopg `3.3.10`, psycopg-pool `>=3.2`, cryptography `50.0.2`, pytest `8.3.3`, hypothesis `6.177.1`, pip-audit (`0` CVEs)  


| Technology | Installed Version | Purpose | Usage | Status | Security (`pip-audit`) | Performance | Recommendation |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Python | `3.12.10` | Application runtime | Entire backend & test suites (`13,312` core LOC) | Working | `0` CVEs | Fast startup | **Keep** |
| FastAPI | `0.115.0` | REST API & OpenAPI framework | `arkanos_energy_os_v5_0.py` (`92` routes) | Working | `0` CVEs | `25.6 ms` P50 (pooled) | **Keep** |
| Starlette | `0.38.6` | ASGI core, middleware, CORS, SSE | Embedded via FastAPI | Working | `0` CVEs | Low overhead | **Keep** |
| Uvicorn | `0.30.6` | ASGI server | Local/staging/container runtime | Working | `0` CVEs | `112.3 RPS` @ 100 users | **Keep** |
| Pydantic | `2.9.2` | Request/response schema validation | All write DTOs & literal guards | Working | `0` CVEs | Sub-ms validation | **Keep** |
| psycopg / psycopg-binary | `3.3.10` | Native PostgreSQL 16/17 driver | `db_layer.py`, `sqlite_to_postgres_migrator.py` | Working | `0` CVEs | `2.89 ms` DB ping | **Keep** |
| psycopg-pool | `>=3.2` (added via `DEF-ACC-002`) | Connection pooling | `db_layer.py` (`ConnectionPool`) | Working (staging branch) | `0` CVEs | **54× P50 speedup** | **Promote to `main`** |
| cryptography | `50.0.2` | Fernet AES-128-CBC+HMAC backup encryption | `backup_manager.py`, `sqlite_to_postgres_migrator.py` | Working | `0` CVEs | Fast streaming | **Keep** |
| httpx | `0.27.2` | Outbound webhooks & test client | `arkanos_energy_os_v5_0.py`, tests | Working | `0` CVEs | Reliable | **Keep** |
| SQLite 3 | Built-in | Local dev & test fallback (disabled in prod) | `db_layer.py` (`ARKANOS_ENV != production`) | Working | N/A | Sub-ms local | **Keep (dev/test only)** |
| PostgreSQL 17 | `17.11` (Docker staging / Neon prod) | Authoritative transactional RDBMS | `41` tables, `5` triggers, `78` indexes | Working | SSL `require` | `2.89 ms` local ping | **Keep** |
| Embedded HTML/CSS/JS + `ui_i18n.py` | Vanilla ES2022 | 12-module Gold `#C49230` bilingual RTL/LTR UI | `ui_frontend.py` (`1,813` LOC) + `ui_i18n.py` (`695` LOC) | Working | CSP + `esc()` XSS guard | Zero bundle build step | **Keep (extract inline JS later for strict CSP)** |
| pytest / Hypothesis | `8.3.3` / `6.177.1` | Automated regression & property testing | `69` tests + `v4.3` baseline | Working | Dev dependency | Full PG17 suite `5m15s` | **Keep (add `pytest-cov`)** |
| GitHub Actions CI/CD | Ubuntu + PG16/PG17 matrix | Automated CI + encrypted DR drill | `.github/workflows/ci.yml` | Working (`ca1fc31` ALL GREEN) | `pip-audit` gate | ~`2m` full run | **Keep** |
| Vercel Serverless + Neon | Managed PaaS | Production hosting & managed PG17 | Out of scope for mutation in this audit | Verified read-only (`ca1fc319`) | TLS + encrypted secrets | Serverless pool tuned | **Keep** |
| Redis / External Queues | Not used | N/A (Postgres transactional outbox used) | `financial_outbox` (`SKIP LOCKED`) | N/A | N/A | Sufficient for workload | **Do not add unnecessarily** |
