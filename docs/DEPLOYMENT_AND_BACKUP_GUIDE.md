# ARKANOS ENERGY OS v5.0-ENTERPRISE — Deployment, Backup & Restore Guide

## 1. Prerequisites

- Python 3.11 or 3.12+
- Dependencies installed from `requirements.txt`:
  ```bash
  python -m pip install -r requirements.txt
  ```

## 2. Environment Configuration

Copy `.env.example` and configure environment variables securely (never hardcode real secrets in source files):

```bash
export ARKANOS_DB=/var/lib/arkanos/arkanos_energy_v5.db
export ARKANOS_BACKUP_DIR=/var/backups/arkanos
export ARKANOS_CEO_PASS="<strong-password-16+>"
export ARKANOS_BROKER_PASS="<strong-password-16+>"
export ARKANOS_OPS_PASS="<strong-password-16+>"
export ARKANOS_ACC_PASS="<strong-password-16+>"
export ARKANOS_WEBHOOK_SECRET="<random-32-byte-hex>"
export ARKANOS_COOKIE_SECURE=1
export ARKANOS_TRUST_PROXY=1
export ARKANOS_APPROVAL_THRESHOLD_USD=5000
export ARKANOS_RECEIVABLE_DUE_DAYS=30
export ARKANOS_TRANSIT_ALERT_HOURS=72
```

## 3. Upgrading an Existing v4.3 Deployment

1. **Stop the v4.3 application process** to ensure no active writers.
2. **Take an independent manual backup copy** of the v4.3 SQLite file (including `-wal`/`-shm` if present).
3. **Dry-run the migration on a copy first**:
   ```bash
   python migrate_v4_3_to_v5_0.py --db /path/to/copy_arkanos_v4.db --dry-run
   ```
4. **Run the live migration** (automatically creates a pre-migration backup via `sqlite3.backup()`):
   ```bash
   python migrate_v4_3_to_v5_0.py --db /var/lib/arkanos/arkanos_energy_v4.db --backup-dir /var/backups/arkanos
   ```
5. **Verify schema & integrity**:
   ```bash
   python migrate_v4_3_to_v5_0.py --db /var/lib/arkanos/arkanos_energy_v4.db --verify-only
   ```
6. **Start v5.0** (single worker required because `SESSIONS` is in-memory):
   ```bash
   uvicorn arkanos_energy_os_v5_0:app --host 127.0.0.1 --port 8000 --workers 1
   ```
7. **Post-cutover smoke checks**:
   - Log in as `ceo` and verify `/api/audit/verify` returns `ok: true`.
   - Verify FX rates (especially `SDG`) under `/api/fx`.
   - Verify all 4 default payment accounts exist under `/api/accounts` and configure bank/wallet/LC accounts as needed.

## 4. Production Reverse Proxy (HTTPS)

Run `uvicorn` bound to `127.0.0.1:8000` behind Nginx or Caddy terminating TLS 1.2/1.3, passing `X-Forwarded-For`, with `ARKANOS_COOKIE_SECURE=1` and `ARKANOS_TRUST_PROXY=1`.

## 5. Backup & Restore Procedures

### Creating Backups
- **Via UI / API (`holding_ceo`)**: Click **نسخة احتياطية** or call `POST /api/system/backup` (uses SQLite Online Backup API `sqlite3.backup()`, safe while WAL mode is active).
- **Via Scheduled Cron / Systemd Timer (Recommended Daily + Off-Site Copy)**:
  ```bash
  python -c "import sqlite3, datetime; s=sqlite3.connect('/var/lib/arkanos/arkanos_energy_v5.db'); d=sqlite3.connect('/var/backups/arkanos/daily_' + datetime.datetime.now().strftime('%Y%m%d_%H%M%S') + '.db'); s.backup(d); d.close(); s.close()"
  ```

### Restoring from Backup
1. Stop the `uvicorn` service.
2. Move the current DB and any `-wal` / `-shm` sidecar files aside:
   ```bash
   mv /var/lib/arkanos/arkanos_energy_v5.db /var/lib/arkanos/arkanos_energy_v5.db.corrupt
   rm -f /var/lib/arkanos/arkanos_energy_v5.db-wal /var/lib/arkanos/arkanos_energy_v5.db-shm
   ```
3. Copy the verified backup into place:
   ```bash
   cp /var/backups/arkanos/arkanos_energy_YYYYMMDD_HHMMSS.db /var/lib/arkanos/arkanos_energy_v5.db
   ```
4. Verify integrity before starting the app:
   ```bash
   python migrate_v4_3_to_v5_0.py --db /var/lib/arkanos/arkanos_energy_v5.db --verify-only
   ```
5. Start `uvicorn` and run `GET /api/audit/verify` as `holding_ceo`.

## 6. Logging & Health Monitoring

- **Structured Logging**: Controlled via `ARKANOS_LOG_LEVEL` (`DEBUG`, `INFO`, `WARNING`, `ERROR`; default `INFO`). Logs emit timestamped structured lines via logger `arkanos.energy` and never log passwords, session tokens, or full bank account numbers.
- **Health Endpoint**: `GET /api/health` returns HTTP `200` with `{"status": "ok", "service": "ARKANOS ENERGY OS", "version": "5.0-ENTERPRISE", "schema_version": "5.0.0", "db": "ok"}` (or `503` if SQLite connectivity fails). Use for reverse-proxy / systemd / container liveness probes.

## 7. Troubleshooting Guide

| Symptom | Likely Cause | Resolution |
|---|---|---|
| `403 طلب غير مصرح (CSRF)` on API POST/PATCH | Missing `X-Requested-With: arkanos` header | Include `X-Requested-With: arkanos` on all non-webhook mutating requests |
| `401 انتهت الجلسة` right after login in production | `ARKANOS_COOKIE_SECURE=1` over plain HTTP, or multiple Uvicorn workers (`--workers > 1`) | Serve over HTTPS behind reverse proxy and run with `--workers 1` |
| `429 محاولات كثيرة` on login | 5+ failed login attempts within 300 seconds from same IP+username | Wait 5 minutes or verify client proxy `X-Forwarded-For` (`ARKANOS_TRUST_PROXY=1` only behind trusted proxy) |
| `لا يوجد حساب مناسب` in Payment Form | No active account matches both selected currency and payment method type | Add or activate an account matching the required currency and account type (`BANK`, `CASH`, `MOBILE_WALLET`, `LC_FACILITY`) as `holding_ceo` |
| `الرصيد المتاح غير كافٍ بسبب وجود دفعات صادرة معلّقة` | Pending outgoing payments have reserved part of the account's confirmed balance | Approve or reject pending outgoing payments in the executive queue |
| `GET /api/audit/verify` reports `ok: false` | Direct modification or deletion in `audit_logs` at `broken_at` | Inspect `broken_at` and `reason` (`TAMPERED_OR_BROKEN_LINK` or `MISSING_HASH`), compare against last verified offline backup |
| `database is locked` under heavy load | External process holding an exclusive SQLite lock beyond `busy_timeout=5000` | Ensure backups use `sqlite3.backup()` (not raw file copy while writing) and stop concurrent external DB browsers |
