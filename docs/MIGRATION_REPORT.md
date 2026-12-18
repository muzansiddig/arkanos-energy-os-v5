# ARKANOS ENERGY OS — v4.3 → v5.0 Migration Report

## Migration Strategy

Upgrading an existing v4.3 SQLite database (`arkanos_energy_v4.db`) to v5.0 is handled by `migrate_v4_3_to_v5_0.py` (also called automatically and idempotently by `arkanos_energy_os_v5_0.init_db()`).

### Non-Destructive Guarantees

1. **Automatic Pre-Migration Backup**: `run_migration()` creates a timestamped binary copy via `sqlite3.Connection.backup()` in `--backup-dir` before executing any DDL or DML.
2. **Atomic Execution**: All schema modifications execute inside a single `BEGIN IMMEDIATE` transaction. Any error or failed post-migration integrity check triggers a full `ROLLBACK`.
3. **Zero Silent Record Mutation**: Existing v4.3 records in `users`, `suppliers`, `deals`, `trucks`, `trips`, `maintenance_logs`, `holding_transfers`, `whatsapp_leads`, `fx_rates`, and `audit_logs` are preserved intact.
4. **Idempotency**: Running the migration multiple times produces zero duplicate tables, columns, indexes, or default accounts (`schema_meta` tracks `schema_version = 5.0.0` and `default_accounts_initialized = 1`).
5. **Legacy Audit Rows Compatibility**: Existing v4.3 rows in `audit_logs` retain `prev_hash = NULL, row_hash = NULL`. New v5.0 audit entries begin the SHA-256 hash chain cleanly, and `GET /api/audit/verify` explicitly reports `unhashed_legacy_count` while verifying every chained row from chain start onward.

### Schema Changes Applied

- `ALTER TABLE deals ADD COLUMN due_date TEXT`
- `ALTER TABLE audit_logs ADD COLUMN prev_hash TEXT`
- `ALTER TABLE audit_logs ADD COLUMN row_hash TEXT`
- `CREATE TABLE payment_accounts` (with `CHECK` constraints and `system_code UNIQUE`)
- `CREATE TABLE payments` (with `FOREIGN KEY ... ON DELETE RESTRICT`, `UNIQUE(voucher_no)`, `CHECK` constraints, `amount_minor INTEGER`, historical FX columns, and `reversal_of`)
- `CREATE TABLE idempotency_keys`
- `CREATE TABLE schema_meta`
- Indexes on `payments`, `payment_accounts`, `audit_logs`, `idempotency_keys`
- Seeding 4 default `CASH` accounts (`USD`, `SAR`, `AED`, `SDG`) when `payment_accounts` is empty / uninitialized
- Seeding the `accountant` user role during `init_db()` if absent

### CLI Usage

```bash
# 1. Dry-run (validates migration inside transaction and rolls back)
python migrate_v4_3_to_v5_0.py --db arkanos_energy_v4.db --dry-run

# 2. Live migration (creates automatic pre-migration backup)
python migrate_v4_3_to_v5_0.py --db arkanos_energy_v4.db --backup-dir backups

# 3. Verify database integrity & schema version
python migrate_v4_3_to_v5_0.py --db arkanos_energy_v4.db --verify-only
```

### Verification Evidence

Verified in automated test `test_15_migration_from_real_v4_3_and_backup_restore`:
- Live v4.3 SQLite DB generated directly by `arkanos_energy_os_v4_3.py` with deals, trucks, and audit logs.
- `--dry-run` verified schema cleanly without mutating the v4.3 file.
- Live migration created backup, migrated all tables/indexes/default accounts, and passed `PRAGMA integrity_check` and `PRAGMA foreign_key_check`.
- Repeated migration produced 0 duplicate accounts.
- `arkanos_energy_os_v5_0.py` booted cleanly on the migrated DB, preserved all legacy deals/trucks, and verified the audit chain with `unhashed_legacy_count >= 2` and `ok = True`.
