# Enterprise Security Audit Report (OWASP Top 10 / ASVS)

**Execution Date:** 2026-12-19 / 2026-12-20  
**Base Git Commit:** `ca1fc319c32b6a86dc74c9ea7c7cf8f815cabf03` (`main`, untouched)  
**Isolated Staging Branch:** `staging/enterprise-acceptance-fixes`  
**Application Version:** `ARKANOS ENERGY OS v5.0-ENTERPRISE`  
**Isolated Test Environment:** Dedicated local FastAPI/Uvicorn staging server (`http://127.0.0.1:8199`) + isolated Docker `postgres:17-alpine` (`PostgreSQL 17.11`, DB `arkanos_staging` & `arkanos_src1_mig`)  
**SRC-1 Baseline (`arkanos_energy_v4.db`) SHA-256 Pre & Post:** `deb9191b5cae69cadd8181544cae75a8f8f75bc805ce5c75a53601c5f4e8504c` (**UNCHANGED**)  
**Tool Versions:** Python `3.12.10`, FastAPI `0.115.0`, Starlette `0.38.6`, Uvicorn `0.30.6`, Pydantic `2.9.2`, psycopg `3.3.10`, psycopg-pool `>=3.2`, cryptography `50.0.2`, pytest `8.3.3`, hypothesis `6.177.1`, pip-audit (`0` CVEs)  


All security tests were executed strictly against isolated staging (`http://127.0.0.1:8199/`). Zero destructive payloads were sent to production.

| OWASP / ASVS Control | Executed Test | Observed Result | Status |
| :--- | :--- | :--- | :---: |
| A01 Broken Access Control (Vertical/Horizontal RBAC) | Sweep of `85` protected routes unauthenticated + cross-role API probes (`broker`->`/api/finance`, `dispatcher`->`/api/users` & `/api/gl/*`, `accountant`->`/approve`) | `401` unauthenticated, `403` forbidden across 100% of probes | **PASS** |
| A02 Cryptographic Failures & Session Integrity | Tampered HMAC-SHA256 v2 token (`Bearer v5s...`), cookie flags, PBKDF2-600k hashing | Tampered token -> `401`; `HttpOnly=True`, `SameSite=Strict=True`; HTTPS `Secure` verified in `test_prd_01` | **PASS** |
| A03 SQL Injection | Login `' OR '1'='1` and `/api/payments?q=' UNION SELECT 1,2,3--` | Login `401`, parameterized query `200` with zero SQL execution | **PASS** |
| A03 Cross-Site Scripting (XSS) | `<script>alert(1)</script>` injected in deal `client_name`, rendered in FCO HTML | HTML-escaped (`&lt;script&gt;alert(1)&lt;/script&gt;`), `xss_escaped_in_html=True` | **PASS** |
| CSV Formula Injection | `=CMD|' /C calc'!A0` in deal `client_name`, exported via `/api/export/deals.csv` | Prefixed cleanly as `'=CMD|...` (`csv_formula_sanitized=True`) | **PASS** |
| CSRF Protection | `47` mutating endpoints called without `X-Requested-With: arkanos` | `47/47` rejected with `403` (`0` bypasses) | **PASS** |
| Mass Assignment | `PATCH /api/deals/{id}` attempting to modify `paid_amount: 999999` | Rejected with HTTP `400` | **PASS** |
| A07 Brute-Force Resistance | `6` consecutive failed logins for `bf_test_user` | Statuses `[401, 401, 401, 401, 401, 429]` (`429` enforced on 6th attempt) | **PASS** |
| Instant Session Revocation | User role change & account deactivation (`test_rw_01`, `test_09_1`) | Existing sessions immediately return `401`; deactivated logins blocked | **PASS** |
| A10 SSRF Protection | `validate_outbound_url()` against `169.254.169.254`, `127.0.0.1`, `[::1]` | All private/metadata targets blocked (`True`) | **PASS** |
| Security HTTP Headers | `GET /` response headers | `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, CSP present, `X-Correlation-ID` present | **PASS** |
| A06 Vulnerable Dependencies | `pip-audit -r requirements.txt` | Exit `0` — **`0` known vulnerabilities** | **PASS** |
| Repository Secret Hygiene | `test_ops_05_repository_secret_hygiene_scan` | `0` private keys or cloud tokens in source/deploy files | **PASS** |
| Audit Trail Tamper-Evidence | `GET /api/audit/verify` after full staging lifecycle | `ok=True` across `186` hash-chained rows | **PASS** |

## Confirmed Security Weaknesses / Hardening Recommendations
- **P3 (`DEF-ACC-005`) — CSP `'unsafe-inline'`:** `Content-Security-Policy` allows `'unsafe-inline'` for scripts/styles because `ui_frontend.py` renders an embedded single-file HTML document. Extracting static JS/CSS or applying per-request CSP nonces is recommended in a future release.
