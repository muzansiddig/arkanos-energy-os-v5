# ARKANOS ENERGY OS v5.0-ENTERPRISE — Security Report

## Implemented Security Controls

1. **Backend-Enforced RBAC**:
   - Every financial and operational endpoint enforces role membership on the server via `require_role(...)`. Frontend visibility controls are UX conveniences only.
   - `holding_ceo`, `accountant`, `broker`, and `dispatcher` boundaries verified across all endpoints.
2. **Authentication & Password Storage**:
   - PBKDF2-HMAC-SHA256 with `600,000` iterations and 16-byte random salt (`120,000` legacy compatibility preserved).
   - Constant-time digest comparison (`hmac.compare_digest`).
   - Per-IP+username login rate limiting (`5` failed attempts / `300s` -> `429 Too Many Requests`).
   - Session cookies set with `HttpOnly`, `SameSite=Strict`, configurable `Secure` (`ARKANOS_COOKIE_SECURE=1`), and TTL expiry (`ARKANOS_SESSION_TTL`).
   - Password changes invalidate all other active sessions for that user.
   - No password hashes are returned by any API endpoint.
3. **CSRF, XSS, Injection & HTTP Security Headers**:
   - Custom header CSRF guard (`X-Requested-With: arkanos`) enforced on all mutating routes (except `/webhook/*`, which requires `X-Webhook-Secret` with constant-time comparison).
   - Response headers: `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, strict `Content-Security-Policy` (`frame-ancestors 'none'; base-uri 'none'; form-action 'self'`).
   - HTML escaping (`html.escape` / JS `esc()`) applied to all printable documents (`waybill`, `fco`, `voucher`, `statement`) and UI table cells.
   - Parameterized SQL queries across the entire codebase (zero user-input SQL string interpolation).
   - CSV Excel formula-injection neutralization (`csv_safe()`) applied to all CSV exports.
4. **Sensitive Banking Data Minimization**:
   - `POST /api/accounts` rejects `account_ref` inputs containing more than 6 digits, instructing users to enter only the last 4 digits.
   - Account references are masked (`••••XXXX`) in API responses, audit logs, UI tables, and printed vouchers.
5. **Segregation of Duties (SoD) & Financial Controls**:
   - `accountant` cannot create/toggle accounts, approve payments above `APPROVAL_THRESHOLD_USD`, reject payments, or reverse payments.
   - `approve_payment()` blocks self-approval (`p["created_by"] == user["username"]`).
   - Reversals require executive role, mandatory reason (>=3 chars), cannot reverse a reversal, and cannot overdraw an account.
6. **Audit Hash Chain & Tamper Detection**:
   - Every v5.0 audit event is chained with SHA-256 (`prev_hash` + row fields -> `row_hash`) inside `BEGIN IMMEDIATE`.
   - `GET /api/audit/verify` detects modified historical records, broken `prev_hash` links, invalid hash formats, and missing hashes after chain start.

## Documented Security Limitations (Critical Disclosures)

1. **Audit Hash Chain Is Tamper-Evident, NOT Tamper-Proof / Immutable**:
   - A database administrator or attacker with direct filesystem/write access to the SQLite database file can alter historical records AND recompute the entire `prev_hash`/`row_hash` chain from the modified row onward, causing `GET /api/audit/verify` to report `ok: true`.
   - Mitigation for high-assurance environments: ship audit hashes periodically to an external append-only sink (e.g., WORM object storage, external syslog/SIEM, or signed external anchor).
2. **In-Memory Session Store & Rate Limiter**:
   - `SESSIONS` and `LOGIN_ATTEMPTS` are stored in process memory (inherited from v4.3). Restarting the process clears active sessions and rate-limit counters; multi-worker deployments (`uvicorn --workers > 1`) would not share sessions unless migrated to Redis/DB-backed sessions.
3. **Inline Script CSP**:
   - Because the embedded single-file UI uses inline `<script>` and `onclick` handlers, CSP currently includes `'unsafe-inline'` for `script-src` and `style-src`. Moving JS/CSS to static files with nonces/hashes is recommended for stricter CSP hardening.
4. **No Multi-Factor Authentication (MFA) or TLS Termination in App**:
   - Deploy behind an HTTPS reverse proxy (Nginx/Caddy/Traefik) with `ARKANOS_COOKIE_SECURE=1` and `ARKANOS_TRUST_PROXY=1`.
