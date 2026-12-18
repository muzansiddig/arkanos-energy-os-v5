# ARKANOS ENERGY OS — Business Continuity & Disaster Recovery (BCDR)

## 1. Recommended Recovery Objectives (Requires Executive Approval)

*Per governance policy, RTO and RPO values are NOT invented as signed commitments; the table below provides engineering recommendations requiring formal ARKANOS HOLDING management sign-off:*

| Tier / Scenario | Recommended RPO | Recommended RTO | Required Architecture | Approval Required |
|---|---|---|---|---|
| Single-Node SQLite Mode | <= 6 hours (scheduled encrypted backup) | <= 2 hours | Automated `backup_manager.py` + off-site sync | Executive approval |
| Production PostgreSQL Mode | <= 15 minutes (WAL archiving / PITR) | <= 30 minutes | Managed/replicated PostgreSQL + `docker-compose.yml` | Executive approval |

## 2. Backup, Encryption & Restore Architecture

- **Online Backups**: `backup_manager.py` uses SQLite Online Backup API (`sqlite3.backup()`), verifies `PRAGMA integrity_check`, optionally encrypts at rest with Fernet (`AES-128-CBC + HMAC-SHA256`), and writes a SHA-256 manifest (`.manifest.json`).
- **Restore Testing (Verified)**: Automated restore test (`test_ent_04`, `test_15`) verifies checksum validation, decryption key enforcement, tamper detection, SQLite integrity & FK verification, and atomic recovery.
- **Retention Recommendation**: Daily encrypted backups retained 30 days, weekly retained 12 weeks, monthly retained 12 months, annual financial archive retained 7 years (off-site WORM storage).

## 3. Disaster Scenarios & Continuity Procedures

1. **Ransomware / Host Compromise**: Isolate host -> provision clean host/container -> pull latest verified off-site encrypted backup -> run `python backup_manager.py restore --backup <file.enc> --target <db>` -> verify `/api/audit/verify` against external checkpoint anchor -> rotate all credentials & secrets.
2. **Database Corruption / Failed Migration**: All migrations create an automatic pre-migration backup (`migrate_v4_3_to_v5_0.py`) and execute inside `BEGIN IMMEDIATE` (auto-rollback on error). Note: DB rollback does not reverse external wire transfers — execute compensating financial reversal (`POST /api/payments/{pid}/reverse`).
3. **External Provider / WhatsApp / ntfy Outage**: Graceful degradation — core operational and financial transactions continue without blocking; stale external market records are explicitly labeled `STALE`/`EXPIRED`.
4. **Key Executive Unavailability**: Maintain sealed offline break-glass secondary `holding_ceo` credentials under dual custody.
