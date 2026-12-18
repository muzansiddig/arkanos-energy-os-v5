# ARKANOS ENERGY OS — Infrastructure & Network Security Report

## 1. Deployment Environment Assessment

- **Local Development / Single-Node SQLite Mode**:
  - Runs `uvicorn` bound to `127.0.0.1:8000` (`--workers 1`).
  - SQLite WAL files (`.db`, `.db-wal`, `.db-shm`) reside on host disk; file permissions MUST be restricted to `0600` owned by dedicated non-root service user (`arkanos`).
  - **Limitations**: Single-writer lock ceiling; host filesystem compromise exposes SQLite file unless encrypted at rest (OS disk encryption / LUKS / BitLocker) and off-host backups are encrypted (`backup_manager.py` Fernet).
- **Production PostgreSQL Mode (Delivered in `db_layer.py`, `migrations/001_v5_enterprise_postgres.sql`, `docker-compose.yml`, `Dockerfile`)**:
  - Dedicated non-root container (`USER arkanos`), `read_only: true` root filesystem, `no-new-privileges:true`, isolated internal Docker network (`arkanos_internal`), PostgreSQL not exposed to public internet, app bound to `127.0.0.1:8000` behind TLS reverse proxy.
  - Persistent DB-backed sessions (`user_sessions`) and login throttling (`login_throttle`) enable safe multi-worker execution under PostgreSQL.

## 2. Network, TLS & Reverse Proxy Requirements

1. **TLS Termination**: Mandatory TLS 1.2/1.3 at Nginx/Caddy/Traefik with HSTS (`Strict-Transport-Security: max-age=31536000; includeSubDomains`), `ARKANOS_COOKIE_SECURE=1`, and `ARKANOS_TRUST_PROXY=1`.
2. **Firewall & Port Exposure**: Expose ONLY `443/tcp` (and `80/tcp` -> HTTPS redirect) externally; deny direct external access to `8000/tcp` (app), `5432/tcp` (PostgreSQL), and `6379/tcp` (Redis if added).
3. **SSH & Admin Access**: Key-only SSH, no root login, MFA/VPN bastion for production host access.
4. **External Audit Anchor Isolation**: Mount `ARKANOS_AUDIT_CHECKPOINT_FILE` on append-only/separate storage or ship via syslog/WORM bucket so DB host compromise cannot alter historical checkpoints.

## 3. Infrastructure Risks & Controls Summary

| Risk | Current Mitigation | Production Requirement |
|---|---|---|
| Plaintext DB backup theft | `backup_manager.py` Fernet AES-128-CBC + HMAC-SHA256 + SHA-256 manifest | Set `ARKANOS_BACKUP_KEY` in secret manager; store off-site with separate IAM role |
| Plaintext cookie interception | `ARKANOS_COOKIE_SECURE=1` supported | Enforce HTTPS reverse proxy before go-live |
| Container breakout / write tampering | Non-root user, `read_only: true`, `no-new-privileges:true` in `Dockerfile`/`docker-compose.yml` | Scan container images on build |
| SQLite lock contention at scale | WAL + `busy_timeout=5000` + `BEGIN IMMEDIATE` | Use PostgreSQL (`ARKANOS_DATABASE_URL`) for multi-user production |
