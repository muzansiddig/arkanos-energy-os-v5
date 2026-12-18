# ARKANOS ENERGY OS — Target Security Architecture

## Pragmatic, Cost-Effective Open-Source Target Design

```text
Internet (HTTPS / TLS 1.3)
   │
   ▼
Reverse Proxy (Caddy / Nginx) — TLS termination, HSTS, per-IP rate limits, X-Forwarded-For
   │  (Internal Private Network — 127.0.0.1 / Docker Bridge)
   ▼
ARKANOS ENERGY OS v5.0-ENTERPRISE (Non-root, Read-Only Container)
   ├── Security Middleware: CSRF, X-Correlation-ID, Strict Security Headers
   ├── Auth & IAM: PBKDF2 600k + DB-Backed Sessions + Immediate Revocation (+ Phase 2 TOTP MFA)
   ├── Granular RBAC (Deny-by-Default) + Maker-Checker SoD + Idempotency Keys
   ├── Fraud & Anomaly Detection Engine (5 real-time rules + investigation workflow)
   ├── SSRF Guard + Prompt-Injection Sanitizer (Untrusted External Boundary)
   └── Tamper-Evident Audit Chain + HMAC-SHA256 Signed External Checkpoints
        │                                │
        ▼                                ▼
PostgreSQL 16 (ACID, Row Locks,     External WORM / Append-Only Storage
  NUMERIC, FKs, Encrypted Volumes)  (audit_checkpoints.jsonl + Fernet .enc Backups)
```

## Architecture Change Evaluation

| Change | Current State | Target State | Security & Business Benefit | Complexity / Cost | Migration Impact |
|---|---|---|---|---|---|
| PostgreSQL 16 (`db_layer.py` + `docker-compose.yml`) | Single-node SQLite WAL | PostgreSQL 16 ACID multi-worker | Eliminates single-writer ceiling & enables HA/PITR | Low-Medium / Open-source | Schema & adapter already delivered; test against live PG before cutover |
| External WORM Audit Anchor | Local file / DB table | Separate S3 Object-Lock / WORM mount | Prevents DBA history rewrite | Low / Pennies/month | Zero app code change (`ARKANOS_AUDIT_CHECKPOINT_FILE`) |
| Encrypted Off-Site Backups | Local `backups/` | Fernet `.enc` + SHA-256 synced off-site | Protects against ransomware & backup theft | Low / Open-source (`backup_manager.py` ready) | Set `ARKANOS_BACKUP_KEY` & cron job |
| TOTP MFA for CEO | Password only | Password + TOTP | Prevents credential-stuffing/phishing takeover of CEO role | Low / Open-source (`pyotp`) | Add `totp_secret` column & 2-step login UI |
| Nonce-Based CSP | Inline SPA `'unsafe-inline'` | Static JS/CSS + per-request CSP nonce | Strong defense-in-depth against XSS | Medium / Zero cost | Refactor `UI_HTML` into static bundle |
