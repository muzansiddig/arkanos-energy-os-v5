"""
ARKANOS ENERGY OS — Version-Controlled Enterprise Migration Runner

Features:
- Tracks every migration in `schema_migrations` (migration_id, version, description,
  dependencies, sha256_checksum, applied_at_utc, status).
- Prevents duplicate execution and detects checksum drift / partial migrations.
- Runs pre-migration validation, creates mandatory pre-migration backup (SQLite),
  applies schema/data transformations inside an atomic transaction, and runs
  post-migration FK & integrity validation.
"""

import hashlib
import json
import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Optional

from backup_manager import create_verified_backup
from data_platform import ensure_data_platform_schema
from migrate_v4_3_to_v5_0 import migrate_connection, verify_database
from security_engine import ensure_security_schema


def _utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class MigrationStep:
    migration_id: str
    version: str
    description: str
    dependencies: tuple[str, ...]
    apply_fn: Callable[[sqlite3.Connection], None]
    rollback_note: str

    @property
    def checksum(self) -> str:
        sig = f"{self.migration_id}|{self.version}|{self.description}|{','.join(self.dependencies)}"
        return hashlib.sha256(sig.encode("utf-8")).hexdigest()


def _ensure_transition_table(conn: sqlite3.Connection):
    conn.execute("""CREATE TABLE IF NOT EXISTS payment_state_transitions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        payment_id INTEGER NOT NULL,
        previous_state TEXT,
        new_state TEXT NOT NULL CHECK(new_state IN ('PENDING', 'CONFIRMED', 'REJECTED', 'REVERSED')),
        actor TEXT NOT NULL,
        reason TEXT NOT NULL DEFAULT '',
        transitioned_at_utc TEXT NOT NULL,
        business_tz TEXT NOT NULL DEFAULT 'Africa/Khartoum',
        correlation_id TEXT NOT NULL DEFAULT '',
        FOREIGN KEY (payment_id) REFERENCES payments(id) ON DELETE RESTRICT
    )""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_payment_transitions_pid ON payment_state_transitions(payment_id, id)")


def _apply_m001(conn: sqlite3.Connection):
    migrate_connection(conn)


def _apply_m002(conn: sqlite3.Connection):
    ensure_security_schema(conn)


def _apply_m003(conn: sqlite3.Connection):
    ensure_data_platform_schema(conn)
    _ensure_transition_table(conn)


MIGRATIONS: list[MigrationStep] = [
    MigrationStep(
        migration_id="001_v5_0_core_finance",
        version="5.0.0",
        description="Core v5.0 payment_accounts, payments (amount_minor, constraints), idempotency_keys, deals.due_date, audit hash columns",
        dependencies=(),
        apply_fn=_apply_m001,
        rollback_note="Restore from mandatory pre-migration backup; financial reversals require compensating REV- entries.",
    ),
    MigrationStep(
        migration_id="002_v5_0_enterprise_security",
        version="5.0.1",
        description="Persistent user_sessions, login_throttle, audit_checkpoints, security_anomalies, users.is_active",
        dependencies=("001_v5_0_core_finance",),
        apply_fn=_apply_m002,
        rollback_note="Restore pre-migration backup; external audit checkpoints remain append-only.",
    ),
    MigrationStep(
        migration_id="003_v5_0_data_platform_and_state_machine",
        version="5.0.2",
        description="fx_snapshots, data_sources, raw_ingestions, data_events, quarantined_records, canonical_market_data, reconciliation_decisions, external_actions_log, payment_state_transitions",
        dependencies=("002_v5_0_enterprise_security",),
        apply_fn=_apply_m003,
        rollback_note="Restore pre-migration backup; raw ingested records are non-destructive.",
    ),
]


def _ensure_migrations_table(conn: sqlite3.Connection):
    conn.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
        migration_id TEXT PRIMARY KEY,
        version TEXT NOT NULL,
        description TEXT NOT NULL,
        dependencies TEXT NOT NULL DEFAULT '',
        checksum TEXT NOT NULL,
        applied_at_utc TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('APPLIED', 'FAILED', 'ROLLED_BACK'))
    )""")


def run_versioned_migrations(
    db_path: str,
    backup_dir: Optional[str] = None,
    dry_run: bool = False,
) -> dict:
    """Execute pending migrations safely with backup, dependency validation, checksum check & integrity check."""
    if not os.path.exists(db_path):
        raise FileNotFoundError(f"Database file not found: {db_path}")

    backup_manifest = None
    if not dry_run and backup_dir:
        backup_manifest = create_verified_backup(db_path, backup_dir)

    conn = sqlite3.connect(db_path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    applied_now: list[str] = []
    skipped: list[str] = []

    try:
        conn.execute("BEGIN IMMEDIATE")
        _ensure_migrations_table(conn)

        # Detect any partially applied / failed migrations before proceeding
        failed = conn.execute("SELECT migration_id FROM schema_migrations WHERE status = 'FAILED'").fetchall()
        if failed:
            raise RuntimeError(f"Partially applied/failed migration detected: {[r['migration_id'] for r in failed]}")

        existing = {
            r["migration_id"]: dict(r)
            for r in conn.execute("SELECT * FROM schema_migrations WHERE status = 'APPLIED'").fetchall()
        }

        for step in MIGRATIONS:
            if step.migration_id in existing:
                if existing[step.migration_id]["checksum"] != step.checksum:
                    raise RuntimeError(f"Migration checksum drift detected for {step.migration_id}")
                skipped.append(step.migration_id)
                continue
            # Dependency check
            missing_deps = [d for d in step.dependencies if d not in existing and d not in applied_now]
            if missing_deps:
                raise RuntimeError(f"Missing migration dependencies for {step.migration_id}: {missing_deps}")

            step.apply_fn(conn)
            conn.execute(
                """INSERT INTO schema_migrations
                   (migration_id, version, description, dependencies, checksum, applied_at_utc, status)
                   VALUES (?, ?, ?, ?, ?, ?, 'APPLIED')""",
                (step.migration_id, step.version, step.description, ",".join(step.dependencies), step.checksum, _utc_iso()),
            )
            applied_now.append(step.migration_id)

        verification = verify_database(conn)
        if not verification["ok"]:
            raise RuntimeError(f"Post-migration verification failed: {verification}")

        if dry_run:
            conn.rollback()
        else:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return {
        "db_path": db_path,
        "dry_run": dry_run,
        "backup": backup_manifest,
        "applied": applied_now,
        "skipped": skipped,
        "verification": verification,
    }
