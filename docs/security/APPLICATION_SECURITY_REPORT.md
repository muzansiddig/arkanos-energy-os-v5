# ARKANOS ENERGY OS — Application Security Report

## 1. Authentication & Session Security Assessment

- **Password Storage**: PBKDF2-HMAC-SHA256 with `600,000` iterations + 16-byte CSPRNG salt (`120,000` legacy compatibility); constant-time `hmac.compare_digest`. Min new password length = `10` chars.
- **Persistent Sessions (Remediated)**: Upgraded from memory-only `SESSIONS` to DB-backed `user_sessions` (storing SHA-256 `token_hash` only, never plaintext tokens), surviving restarts and multi-worker deployments.
- **Immediate Revocation (Remediated)**: Deactivating a user (`POST /api/users/{uid}/toggle`), changing a user's role (`POST /api/users/{uid}/role`), or changing password (`POST /api/auth/change-password`) immediately deletes active sessions in DB and memory.
- **Brute-Force Protection**: Per-IP+username throttling (`5` failures / `300s` -> `429`) persisted in `login_throttle` + `LOGIN_FAILED` audit logging + 24h alert rule (>=3 failures).
- **MFA Readiness Gap**: TOTP/WebAuthn MFA is not yet implemented for `holding_ceo` (documented in `SECURITY_REMEDIATION_ROADMAP.md`).

## 2. Authorization & Identity Assessment

- Server-side deny-by-default RBAC via `require_role` and granular `require_permission` (`security_engine.py`).
- Tested directly against API for vertical/horizontal privilege escalation across all 4 roles + unauthenticated requests (`test_02_authorization_matrix`, `test_ent_01`).
- Segregation of Duties enforced in `approve_payment()` (`created_by != approver`).

## 3. OWASP Top 10 & OWASP API Security Top 10 Mapping

| Standard Ref | Threat Class | Control Implemented in ARKANOS v5.0 | Verified Status |
|---|---|---|---|
| OWASP A01 / API1 / API5 | Broken Access Control / BOLA / BFLA | Server-side RBAC + granular `ROLE_PERMISSIONS`, role-scoped dashboard/exports, SoD | **VERIFIED** (`test_02`, `test_ent_01`) |
| OWASP A02 / API2 | Cryptographic & Auth Failures | PBKDF2-SHA256 600k, SHA-256 session token hashes, Fernet encrypted backups, HttpOnly/SameSite=Strict/Secure cookies, rate limit `429` | **VERIFIED** (`test_01`, `test_18`, `test_ent_04`) |
| OWASP A03 | Injection (SQLi, XSS, CSV Formula) | 100% parameterized SQL queries, `html.escape`/`esc()` on all docs & SPA cells, `csv_safe()` neutralization, AST scan confirming zero `eval`/`exec`/`subprocess` | **VERIFIED** (`test_12`, `test_18`, `test_ent_06`) |
| OWASP A04 / API6 | Insecure Design / Business Flow Abuse | Blocked manual `paid_amount`/`payment_collected`, `Decimal` minor units, pending reservations, `Idempotency-Key`, `BEGIN IMMEDIATE`, fraud anomaly rules | **VERIFIED** (`test_04`, `test_08`, `test_16`, `test_ent_03`) |
| OWASP A05 / API8 | Security Misconfiguration | `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, CSP, CSRF header guard (including browser-verified `req()` merge fix), no secrets in `/api/health` | **VERIFIED** (`test_01`, `test_18`, browser UAT) |
| OWASP A07 / API4 | Unrestricted Resource Consumption | `PAGE_LIMIT=200` (max `1000`), login rate limiting, Pydantic length/range/NaN/Inf bounds | **VERIFIED** (`test_16`, `test_18`) |
| OWASP A08 | Software & Data Integrity | SHA-256 audit hash chain + HMAC-SHA256 external signed checkpoints (`audit_checkpoints.jsonl`), checksummed encrypted backups | **VERIFIED** (`test_14`, `test_ent_02`, `test_ent_04`) |
| OWASP A09 | Logging & Monitoring | Structured logging (`ARKANOS_LOG_LEVEL`), `X-Correlation-ID`, 9 operational alerts + 5 fraud anomaly rules, zero secret logging | **VERIFIED** (`test_13`, `test_ent_03`) |
| OWASP A10 / API7 | SSRF | `validate_outbound_url()` blocks non-HTTP(S), localhost, RFC1918 private networks, and cloud metadata IPs (`169.254.169.254`) | **VERIFIED** (`test_ent_05`) |

## 4. Remaining Application Architecture Weaknesses

1. Embedded SPA still uses `'unsafe-inline'` in CSP due to inline `<script>` / `onclick` handlers; extracting static JS/CSS with strict CSP nonces is recommended in Phase 2 hardening.
2. MFA (TOTP) not yet enforced for `holding_ceo`.
3. Per-endpoint API rate limiting (beyond `/api/auth/login`) should be enforced at the reverse proxy (Nginx/Caddy).
