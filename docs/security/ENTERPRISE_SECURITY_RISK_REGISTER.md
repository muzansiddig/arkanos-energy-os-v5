# ARKANOS ENERGY OS — Enterprise Security Risk Register

## Scoring Methodology (Explicit Assumptions)

Each dimension is scored `1` (Very Low) to `5` (Very High):
- **Composite Risk Index** = `Likelihood (1-5) × Max(Business, Financial, Data, Operational Impact)` (range `1–25`).
- Rating Bands: `20–25 = CRITICAL`, `12–19 = HIGH`, `6–11 = MEDIUM`, `1–5 = LOW`.
- *Assumption*: Scores represent current residual risk assuming standard single-node production configuration (`ARKANOS_COOKIE_SECURE=1`, `ARKANOS_AUDIT_SIGNING_KEY`, `ARKANOS_BACKUP_KEY` configured).

| Risk ID | Domain | Description | L | Biz | Fin | Data | Ops | Exp | Score | Rating | Existing Controls | Recommended Mitigation | Owner | Acceptance Authority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R-01 | Identity / Auth | No MFA (TOTP) for `holding_ceo` account | 3 | 5 | 5 | 5 | 4 | 3 | 15 | **HIGH** | PBKDF2 600k, rate limit `429`, persistent sessions | Implement TOTP MFA + recovery codes for `holding_ceo` | Engineering Lead | Holding Board / CEO |
| R-02 | Governance / Fin | `holding_ceo` can create & auto-confirm self-initiated disbursements without second approver | 2 | 5 | 5 | 3 | 3 | 2 | 10 | **MEDIUM** | Audit chain + external checkpoints + anomaly alerts | Business decision on dual-executive threshold | Holding Board | Holding Board |
| R-03 | Infrastructure | SQLite single-writer lock ceiling if scaled to high multi-user load | 3 | 3 | 3 | 2 | 4 | 2 | 12 | **HIGH** | WAL, `BEGIN IMMEDIATE`, `db_layer.py` + Postgres DDL ready | Deploy PostgreSQL 16 via `docker-compose.yml` before multi-team scale | DevOps / DB Eng | CTO / CEO |
| R-04 | App Security | CSP includes `'unsafe-inline'` due to embedded single-file SPA | 2 | 3 | 3 | 4 | 2 | 2 | 8 | **MEDIUM** | Strict HTML escaping (`esc()`), HttpOnly cookies, CSRF header | Extract JS/CSS to static files with CSP nonces | Frontend Eng | CTO |
| R-05 | Third-Party | Public `ntfy.sh` topic guessability if weak topic name used | 3 | 3 | 2 | 4 | 2 | 3 | 12 | **HIGH** | Optional (`NTFY_TOPIC` blank by default), SSRF guard, action logging | Self-host `ntfy` or use authenticated high-entropy private topic | DevOps | CEO |
| R-06 | Supply Chain | Offline environment prevented live CVE lookup (`pip-audit`) | 2 | 4 | 3 | 4 | 3 | 2 | 8 | **MEDIUM** | Minimal 5-package footprint, zero external JS CDNs, AST scan passed | Add `pip-audit` + lockfile pinning in CI/CD | DevSecOps | CTO |
| R-07 | Business Process | Cancelling deals that already have confirmed receipts is permitted | 2 | 4 | 4 | 2 | 3 | 2 | 8 | **MEDIUM** | Full audit trail & payment history preserved | Executive policy decision to block or require reversal first | Product / Finance | CEO |
| R-08 | Audit / Ops | Successful logins & CSV downloads not individually logged in `audit_logs` | 2 | 2 | 2 | 3 | 2 | 1 | 6 | **MEDIUM** | Failed logins, role changes & all financial mutations audited | Add `LOGIN_SUCCESS` and `EXPORT_CSV` audit events | Backend Eng | CTO |
| R-09 | Data Integrity | Reversal double-subtraction bug (REMEDIATED) | 1 | 5 | 5 | 4 | 4 | 1 | 5 | **LOW** (Closed) | Fixed via `EFFECTIVE_LEDGER_FILTER` + `test_01`/`test_11` + browser UAT | None — regression-tested | Backend Eng | Closed |
| R-10 | App Security | Frontend `req()` CSRF header overwrite on Idempotency calls (REMEDIATED) | 1 | 4 | 4 | 2 | 4 | 1 | 4 | **LOW** (Closed) | Fixed in `UI_HTML` + `test_16` + browser UAT Round 2 | None — regression-tested | Frontend Eng | Closed |
