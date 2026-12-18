"""
ARKANOS ENERGY OS — Safe Database Migration Tool (v4.3 -> v5.0-ENTERPRISE)

Features:
- Creates an automatic pre-migration SQLite backup using sqlite3.backup() before any DDL/DML.
- Runs all schema upgrades inside an atomic transaction (rolls back completely on any failure).
- Preserves all existing v4.3 tables and records without modifying historical deals, trips,
  suppliers, trucks, maintenance_logs, holding_transfers, whatsapp_leads, fx_rates, or users.
- Idempotent: safe to run repeatedly on already-migrated v5.0 databases.
- Supports --dry-run and --verify-only modes.

Usage:
    python migrate_v4_3_to_v5_0.py --db arkanos_energy_v4.db [--backup-dir backups] [--dry-run]
"""

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

SUPPORTED_CURRENCIES = ("USD", "SAR", "AED", "SDG")
SCHEMA_VERSION = "5.0.0"


def _now_m() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _now_s() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _to_minor(val) -> int:
    d = Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return int(d * 100)


def create_backup(db_path: str, backup_dir: str) -> str:
    os.makedirs(backup_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = os.path.splitext(os.path.basename(db_path))[0]
    backup_path = os.path.join(backup_dir, f"{base}_pre_v5_migration_{ts}.db")
    src = sqlite3.connect(db_path)
    dst = sqlite3.connect(backup_path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return backup_path


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def _table_cols(conn: sqlite3.Connection, name: str) -> set[str]:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({name})").fetchall()}


def ensure_default_accounts(conn: sqlite3.Connection) -> list[str]:
    """Safely seed missing default CASH accounts without overwriting or duplicating."""
    already_seeded = conn.execute(
        "SELECT value FROM schema_meta WHERE key = 'default_accounts_initialized'"
    ).fetchone()
    if already_seeded and already_seeded[0] == "1":
        return []

    created = []
    existing_count = conn.execute("SELECT COUNT(*) FROM payment_accounts").fetchone()[0]
    for cur in SUPPORTED_CURRENCIES:
        sys_code = f"DEFAULT_CASH_{cur}"
        exists = conn.execute(
            "SELECT 1 FROM payment_accounts WHERE system_code = ? OR (type = 'CASH' AND currency = ?)",
            (sys_code, cur),
        ).fetchone()
        if not exists and (existing_count == 0 or not already_seeded):
            conn.execute(
                """INSERT INTO payment_accounts
                   (name, type, currency, bank_name, account_ref, is_active, created_at, system_code)
                   VALUES (?, 'CASH', ?, '', '', 1, ?, ?)""",
                (f"خزينة نقدية {cur}", cur, _now_m(), sys_code),
            )
            created.append(sys_code)

    conn.execute(
        """INSERT INTO schema_meta (key, value, updated_at) VALUES ('default_accounts_initialized', '1', ?)
           ON CONFLICT(key) DO UPDATE SET value = '1', updated_at = excluded.updated_at""",
        (_now_s(),),
    )
    return created


def migrate_connection(conn: sqlite3.Connection) -> dict:
    """Apply idempotent v4.3 -> v5.0 schema upgrade on an open connection."""
    actions: list[str] = []
    c = conn.cursor()

    # 1. Schema metadata table
    c.execute("""CREATE TABLE IF NOT EXISTS schema_meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""")

    # 2. Upgrade deals: due_date
    if _table_exists(conn, "deals"):
        dcols = _table_cols(conn, "deals")
        if "due_date" not in dcols:
            c.execute("ALTER TABLE deals ADD COLUMN due_date TEXT")
            actions.append("ALTER TABLE deals ADD COLUMN due_date")

    # 3. Upgrade maintenance_logs: currency (v4.3 compatibility)
    if _table_exists(conn, "maintenance_logs"):
        mcols = _table_cols(conn, "maintenance_logs")
        if "currency" not in mcols:
            c.execute("ALTER TABLE maintenance_logs ADD COLUMN currency TEXT NOT NULL DEFAULT 'USD'")
            actions.append("ALTER TABLE maintenance_logs ADD COLUMN currency")

    # 4. Upgrade audit_logs: prev_hash, row_hash
    if _table_exists(conn, "audit_logs"):
        acols = _table_cols(conn, "audit_logs")
        if "prev_hash" not in acols:
            c.execute("ALTER TABLE audit_logs ADD COLUMN prev_hash TEXT")
            actions.append("ALTER TABLE audit_logs ADD COLUMN prev_hash")
        if "row_hash" not in acols:
            c.execute("ALTER TABLE audit_logs ADD COLUMN row_hash TEXT")
            actions.append("ALTER TABLE audit_logs ADD COLUMN row_hash")

    # 5. Create or upgrade payment_accounts with DB-level constraints
    if not _table_exists(conn, "payment_accounts"):
        c.execute("""CREATE TABLE payment_accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL CHECK(length(trim(name)) >= 2),
            type TEXT NOT NULL CHECK(type IN ('CASH', 'BANK', 'MOBILE_WALLET', 'LC_FACILITY')),
            currency TEXT NOT NULL CHECK(currency IN ('USD', 'SAR', 'AED', 'SDG')),
            bank_name TEXT NOT NULL DEFAULT '',
            account_ref TEXT NOT NULL DEFAULT '',
            is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1)),
            created_at TEXT NOT NULL,
            system_code TEXT UNIQUE
        )""")
        actions.append("CREATE TABLE payment_accounts")
    else:
        pacols = _table_cols(conn, "payment_accounts")
        if "system_code" not in pacols:
            c.execute("ALTER TABLE payment_accounts ADD COLUMN system_code TEXT")
            actions.append("ALTER TABLE payment_accounts ADD COLUMN system_code")
        c.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_payment_accounts_system_code "
            "ON payment_accounts(system_code) WHERE system_code IS NOT NULL"
        )

    # 6. Create or upgrade payments with full integrity constraints & minor units
    if not _table_exists(conn, "payments"):
        c.execute("""CREATE TABLE payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            voucher_no TEXT UNIQUE,
            direction TEXT NOT NULL CHECK(direction IN ('IN', 'OUT')),
            category TEXT NOT NULL CHECK(category IN (
                'DEAL_RECEIPT', 'FREIGHT_RECEIPT', 'SUPPLIER_PAYMENT',
                'FUEL', 'DRIVER_ALLOWANCE', 'MAINTENANCE', 'SALARY', 'OTHER_EXPENSE'
            )),
            amount REAL NOT NULL CHECK(amount > 0),
            amount_minor INTEGER NOT NULL CHECK(amount_minor > 0),
            currency TEXT NOT NULL CHECK(currency IN ('USD', 'SAR', 'AED', 'SDG')),
            method TEXT NOT NULL CHECK(method IN ('CASH', 'BANK_TRANSFER', 'MOBILE_WALLET', 'CHEQUE', 'LC', 'SBLC')),
            account_id INTEGER NOT NULL,
            deal_id INTEGER,
            trip_id INTEGER,
            supplier_id INTEGER,
            counterparty TEXT NOT NULL DEFAULT '',
            reference TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL CHECK(status IN ('PENDING', 'CONFIRMED', 'REJECTED', 'REVERSED')),
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL,
            approved_by TEXT,
            approved_at TEXT,
            decided_by TEXT,
            decided_at TEXT,
            decision_note TEXT,
            reversal_of INTEGER,
            fx_snapshot_json TEXT,
            fx_rate_used TEXT,
            fx_rate_source TEXT,
            fx_effective_at TEXT,
            usd_equivalent_minor INTEGER,
            FOREIGN KEY (account_id) REFERENCES payment_accounts(id) ON DELETE RESTRICT,
            FOREIGN KEY (deal_id) REFERENCES deals(id) ON DELETE RESTRICT,
            FOREIGN KEY (trip_id) REFERENCES trips(id) ON DELETE RESTRICT,
            FOREIGN KEY (supplier_id) REFERENCES suppliers(id) ON DELETE RESTRICT,
            FOREIGN KEY (reversal_of) REFERENCES payments(id) ON DELETE RESTRICT
        )""")
        actions.append("CREATE TABLE payments")
    else:
        pcols = _table_cols(conn, "payments")
        alter_map = {
            "amount_minor": "INTEGER NOT NULL DEFAULT 0",
            "reversal_of": "INTEGER",
            "fx_snapshot_json": "TEXT",
            "fx_rate_used": "TEXT",
            "fx_rate_source": "TEXT",
            "fx_effective_at": "TEXT",
            "usd_equivalent_minor": "INTEGER",
        }
        for col, ddl in alter_map.items():
            if col not in pcols:
                c.execute(f"ALTER TABLE payments ADD COLUMN {col} {ddl}")
                actions.append(f"ALTER TABLE payments ADD COLUMN {col}")
        # Backfill amount_minor for any migrated rows with 0
        rows = c.execute("SELECT id, amount FROM payments WHERE amount_minor = 0 AND amount > 0").fetchall()
        for r in rows:
            c.execute("UPDATE payments SET amount_minor = ? WHERE id = ?", (_to_minor(r[1]), r[0]))
        if rows:
            actions.append(f"BACKFILL payments.amount_minor ({len(rows)} rows)")

    # 7. Idempotency table
    c.execute("""CREATE TABLE IF NOT EXISTS idempotency_keys (
        idempotency_key TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        endpoint TEXT NOT NULL,
        request_hash TEXT NOT NULL,
        status_code INTEGER NOT NULL,
        response_json TEXT NOT NULL,
        created_at TEXT NOT NULL
    )""")

    # 8. Indexes for integrity and query performance
    # Drop legacy 1:1 unique reversal index so partial reversals are supported;
    # cumulative reversal <= original is enforced atomically in gl_reversal_allocations.
    c.execute("DROP INDEX IF EXISTS ux_payments_reversal_of")
    indexes = [
        "CREATE UNIQUE INDEX IF NOT EXISTS ux_payments_voucher_no ON payments(voucher_no) WHERE voucher_no IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS ix_payments_reversal_of ON payments(reversal_of) WHERE reversal_of IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS ix_payments_account_status ON payments(account_id, status)",
        "CREATE INDEX IF NOT EXISTS ix_payments_deal_id ON payments(deal_id) WHERE deal_id IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS ix_payments_trip_id ON payments(trip_id) WHERE trip_id IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS ix_payments_supplier_id ON payments(supplier_id) WHERE supplier_id IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS ix_payments_status ON payments(status)",
        "CREATE INDEX IF NOT EXISTS ix_payments_created_at ON payments(created_at)",
        "CREATE INDEX IF NOT EXISTS ix_idempotency_created ON idempotency_keys(created_at)",
    ]
    if _table_exists(conn, "audit_logs"):
        indexes.append("CREATE INDEX IF NOT EXISTS ix_audit_logs_action_created ON audit_logs(action, created_at)")
    for sql in indexes:
        c.execute(sql)

    # 9. Ensure fx_rates baseline entries exist (never overwrite user-configured rates)
    if _table_exists(conn, "fx_rates"):
        for fx_cur, fx_rate in (("USD", 1.0), ("SAR", 3.75), ("AED", 3.6725)):
            c.execute(
                "INSERT OR IGNORE INTO fx_rates (currency, per_usd, updated_at, updated_by) VALUES (?, ?, ?, ?)",
                (fx_cur, fx_rate, _now_m(), "system"),
            )

    # 10. Default accounts (safe, non-duplicating)
    seeded_accounts = ensure_default_accounts(conn)
    if seeded_accounts:
        actions.append(f"SEED default payment_accounts: {', '.join(seeded_accounts)}")

    # 11. Record migration version
    c.execute(
        """INSERT INTO schema_meta (key, value, updated_at) VALUES ('schema_version', ?, ?)
           ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at""",
        (SCHEMA_VERSION, _now_s()),
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "actions": actions,
        "seeded_accounts": seeded_accounts,
    }


def verify_database(conn: sqlite3.Connection) -> dict:
    integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
    fk_errors = conn.execute("PRAGMA foreign_key_check").fetchall()
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    required_tables = {
        "users", "suppliers", "deals", "trucks", "trips", "maintenance_logs",
        "holding_transfers", "whatsapp_leads", "audit_logs", "fx_rates",
        "payment_accounts", "payments", "idempotency_keys", "schema_meta",
    }
    missing_tables = sorted(required_tables - tables)
    ver_row = conn.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone() if "schema_meta" in tables else None
    return {
        "ok": integrity == "ok" and not fk_errors and not missing_tables,
        "integrity_check": integrity,
        "foreign_key_errors": len(fk_errors),
        "missing_tables": missing_tables,
        "schema_version": ver_row[0] if ver_row else None,
        "payment_accounts_count": conn.execute("SELECT COUNT(*) FROM payment_accounts").fetchone()[0] if "payment_accounts" in tables else 0,
        "payments_count": conn.execute("SELECT COUNT(*) FROM payments").fetchone()[0] if "payments" in tables else 0,
    }


def run_migration(db_path: str, backup_dir: str = "backups", dry_run: bool = False) -> dict:
    if not os.path.exists(db_path):
        raise FileNotFoundError(f"Database file not found: {db_path}")

    backup_path = None if dry_run else create_backup(db_path, backup_dir)
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    try:
        conn.execute("BEGIN IMMEDIATE")
        result = migrate_connection(conn)
        verification = verify_database(conn)
        if dry_run:
            conn.rollback()
        else:
            if not verification["ok"]:
                conn.rollback()
                raise RuntimeError(f"Post-migration verification failed: {verification}")
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return {
        "db_path": db_path,
        "backup_path": backup_path,
        "dry_run": dry_run,
        "migration": result,
        "verification": verification,
    }


def main():
    parser = argparse.ArgumentParser(description="Migrate ARKANOS ENERGY OS SQLite DB from v4.3 to v5.0")
    parser.add_argument("--db", default=os.getenv("ARKANOS_DB", "arkanos_energy_v4.db"), help="Path to SQLite DB")
    parser.add_argument("--backup-dir", default=os.getenv("ARKANOS_BACKUP_DIR", "backups"), help="Backup directory")
    parser.add_argument("--dry-run", action="store_true", help="Run migration inside a transaction and roll back")
    parser.add_argument("--verify-only", action="store_true", help="Only verify database integrity and schema")
    args = parser.parse_args()

    if args.verify_only:
        conn = sqlite3.connect(args.db)
        try:
            res = verify_database(conn)
        finally:
            conn.close()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        sys.exit(0 if res["ok"] else 1)

    report = run_migration(args.db, args.backup_dir, dry_run=args.dry_run)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
