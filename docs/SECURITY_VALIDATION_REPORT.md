# ARKANOS ENERGY OS v5.0-ENTERPRISE — Security Validation Report

## Validation Summary

All core application security controls were validated through automated tests (`test_arkanos_v5_0.py`, `test_arkanos_v4_3.py`) and live browser execution against `http://127.0.0.1:8099`.

| Control Category | Verification Method | Evidence / Test | Status |
|---|---|---|---|
| Password Hashing & Verification | Automated unit & auth tests (PBKDF2-HMAC-SHA256, 600k iterations, constant-time compare, legacy 120k compatibility) | `test_01`, `test_arkanos_v4_3.py`, `arkanos_energy_os_v5_0.py` (`hash_pw`, `verify_pw`) | **VERIFIED** |
| Session Security & TTL Expiry | HttpOnly + SameSite=Strict + configurable Secure cookie, password-change invalidates other sessions, expired session returns `401` | `test_01`, `test_18_security_validation_health_and_performance` | **VERIFIED** |
| Brute-Force Login Rate Limiting | 5 failed logins return `401` + `LOGIN_FAILED` audit entry; 6th attempt within 300s returns `429 Too Many Requests` | `test_18_security_validation_health_and_performance`, `test_13` (failed login alert >=3 in 24h) | **VERIFIED** |
| CSRF Protection | Mutating requests without `X-Requested-With: arkanos` rejected with `403` (except secret-authenticated `/webhook/*`); browser `req()` fix verified across all Idempotency-Key endpoints | `test_01`, `test_16`, live browser UAT Round 2 | **VERIFIED** |
| Role-Based Access Control (RBAC) | Unauthenticated (`401`) and cross-role privilege escalation (`403`) tested across `holding_ceo`, `accountant`, `broker`, `dispatcher` on all operational & financial endpoints | `test_02_authorization_matrix` | **VERIFIED** |
| Segregation of Duties (SoD) | Creator attempting to approve own pending payment blocked (`400`); accountant blocked from approving/rejecting/reversing (`403`) | `test_05_and_06_approval_sod_and_rejection` | **VERIFIED** |
| SQL Injection Resistance | Malicious SQLi payloads (`' OR '1'='1'; DROP TABLE payments; --`) passed into supplier creation and payment search/filter endpoints; parameterized queries prevent injection and preserve DB integrity | `test_18_security_validation_health_and_performance` | **VERIFIED** |
| XSS Resistance | `<script>alert("xss")</script>` and `<b>x</b>` payloads injected into deals, trips, payments; verified HTML-escaped (`&lt;script&gt;`) across waybill, FCO, voucher, customer statement, and SPA tables | `test_01`, `test_18_security_validation_health_and_performance` | **VERIFIED** |
| CSV Formula Injection Guard | Leading `=`, `+`, `-`, `@`, `\t`, `\r` neutralized via `csv_safe()` (`'=...`) in `payments.csv` export | `test_12_reporting_filtering_csv_and_documents` | **VERIFIED** |
| Webhook Authentication | `/webhook/whatsapp` rejects missing/wrong `X-Webhook-Secret` with `403` using `hmac.compare_digest` | `test_01` | **VERIFIED** |
| HTTP Security Headers | Verified `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Content-Security-Policy` | `test_01` | **VERIFIED** |
| Sensitive Data Minimization | Full bank account numbers (>6 digits) rejected (`400`), masked as `••••XXXX` in API/UI/vouchers/audit; `password_hash` absent from API payloads; `/api/health` exposes no secrets | `test_01`, `test_07`, `test_16`, `test_18`, live browser UAT | **VERIFIED** |
| Audit Hash Chain Integrity | SHA-256 chain detects modified rows, broken `prev_hash`, missing `row_hash` after chain start, and invalid hash format while handling legacy unhashed v4.3 prefix | `test_14_audit_hash_chain_verification`, `test_15`, live browser UAT | **VERIFIED** |

## Disclosed Remaining Security Limitations

See [SECURITY_REPORT.md](file:///c:/Users/muzan/Downloads/a/docs/SECURITY_REPORT.md) for complete threat-model disclosures:
1. Local SQLite audit hash chain is tamper-evident, not immutable against a privileged host/DB admin rewriting the file and recalculating hashes (external WORM/SIEM anchoring recommended).
2. In-memory session store requires single-worker deployment (`--workers 1`) or migration to Redis/DB sessions for horizontal scale.
3. Embedded SPA uses inline scripts (`'unsafe-inline'` in CSP); extracting JS/CSS to static assets with nonces is recommended for future hardening.
4. Production deployment must terminate TLS via HTTPS reverse proxy with `ARKANOS_COOKIE_SECURE=1`.
