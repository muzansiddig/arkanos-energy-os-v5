# ARKANOS ENERGY OS — Security Remediation Roadmap

## Immediate Remediations (COMPLETED & TESTED in Current Release)

1. **Persistent DB Sessions & Immediate Revocation** (`user_sessions`, `POST /api/users/{uid}/toggle`, `POST /api/users/{uid}/role`) — `test_ent_01` PASSED.
2. **Granular Deny-by-Default RBAC Permission Matrix** (`security_engine.py`, `GET /api/security/permissions`) — `test_ent_01` PASSED.
3. **External HMAC-SHA256 Signed Audit Checkpoints** (`POST /api/audit/checkpoint`, `audit_checkpoints.jsonl`, catches full DB rewrite + hash recalculation) — `test_ent_02` PASSED.
4. **Proactive Fraud & Security Anomaly Detection Engine** (5 rules + investigation lifecycle) — `test_ent_03` PASSED.
5. **Encrypted Verified Backup & Restore** (`backup_manager.py` Fernet AES-128/HMAC + SHA-256 manifest) — `test_ent_04` PASSED.
6. **PostgreSQL Production Schema & Dual-Engine DB Layer** (`db_layer.py`, `migrations/001_v5_enterprise_postgres.sql`, hardened non-root `Dockerfile`/`docker-compose.yml`) — `test_ent_04` PASSED.
7. **SSRF Guard & AI Prompt-Injection Sanitizer** (`validate_outbound_url`, `sanitize_untrusted_text`) — `test_ent_05` PASSED.
8. **Reversal Double-Subtraction Fix & Frontend `req()` CSRF Header Merge Fix** — `test_01`, `test_11`, `test_16`, Browser UAT PASSED.

## Short-Term Hardening (0–30 Days Before Broad Multi-Team Rollout)

1. Run `pip-audit -r requirements.txt` and generate pinned `requirements.lock` in online CI/CD.
2. Deploy PostgreSQL 16 (`docker-compose.yml`) behind TLS 1.3 Nginx/Caddy with `ARKANOS_COOKIE_SECURE=1` and per-IP API rate limiting.
3. Configure `ARKANOS_AUDIT_SIGNING_KEY`, `ARKANOS_BACKUP_KEY`, and off-host WORM storage for `audit_checkpoints.jsonl` and encrypted backups.
4. Replace shared seed usernames with named individual user accounts via `POST /api/users`.
5. Add `LOGIN_SUCCESS` and `EXPORT_CSV` audit entries.

## Medium-Term Hardening (30–90 Days)

1. Add TOTP MFA (`pyotp`) mandatory for `holding_ceo` and optional for `accountant`.
2. Extract embedded JS/CSS from `UI_HTML` into static files with strict nonce-based CSP (removing `'unsafe-inline'`).
3. Implement executive decisions on deal-cancellation with confirmed payments, dual-executive high-value disbursement sign-off, and supplier bank-change approval workflow.
