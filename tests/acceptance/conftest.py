"""
Shared fixtures and INDEPENDENT direct-SQL financial verification helpers
for ARKANOS ENERGY OS v5.0-ENTERPRISE Master Real-World Acceptance Suite.

Zero circular verification: all verification helpers recompute balances,
receivables, trial balances, and cash flows directly from raw SQL tables
using Python Decimal arithmetic without calling application balance APIs.
"""

from __future__ import annotations

import importlib
import json
import os
import sqlite3
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = str(Path(__file__).resolve().parents[2])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import db_layer

HEADERS = {"X-Requested-With": "arkanos"}
PG_ACCEPT_URL = os.getenv(
    "ARKANOS_ACCEPT_PG_URL",
    "postgresql://arkanos_accept:accept_strong_pw_2026@127.0.0.1:56434/arkanos_accept",
)


def pg_is_available() -> bool:
    try:
        import psycopg
        with psycopg.connect(PG_ACCEPT_URL, connect_timeout=3) as cn:
            cn.execute("SELECT 1")
        return True
    except Exception:
        return False


PG_LIVE = pg_is_available()


def fresh_app(tmp_path: Path, extra_env: dict[str, str] | None = None):
    """Boot a completely isolated v5.0-ENTERPRISE app instance on a clean SQLite database."""
    db_path = str(tmp_path / "arkanos_accept.db")
    bk_dir = str(tmp_path / "backups")
    env = {
        "ARKANOS_DB": db_path,
        "ARKANOS_BACKUP_DIR": bk_dir,
        "ARKANOS_AUDIT_SIGNING_KEY": "accept-audit-hmac-signing-key-32bytes!",
        "ARKANOS_CEO_PASS": "CeoPass12345",
        "ARKANOS_ACC_PASS": "AccPass12345",
        "ARKANOS_BROKER_PASS": "BrokerPass12345",
        "ARKANOS_OPS_PASS": "OpsPass12345",
        "ARKANOS_WEBHOOK_SECRET": "acceptwhsecret2026",
        "ARKANOS_APPROVAL_THRESHOLD_USD": "5000",
    }
    if extra_env:
        env.update(extra_env)
    os.environ.update(env)
    os.environ.pop("ARKANOS_DATABASE_URL", None)
    if "arkanos_energy_os_v5_0" in sys.modules:
        m = importlib.reload(sys.modules["arkanos_energy_os_v5_0"])
    else:
        import arkanos_energy_os_v5_0 as m
    m.SESSIONS.clear()
    m.LOGIN_ATTEMPTS.clear()
    return m, db_path, bk_dir


def login_client(m, username: str, password: str) -> TestClient:
    c = TestClient(m.app)
    c.headers.update(HEADERS)
    r = c.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, f"Login failed for {username}: {r.status_code} {r.text}"
    return c


def pg_reset_transactional_tables():
    """
    Reset transactional tables in the isolated live PostgreSQL 16 acceptance DB
    while keeping schema, constraints, triggers, currencies, and seeded COA intact.
    Temporarily disables immutability triggers ONLY inside the isolated test reset.
    """
    import psycopg
    with psycopg.connect(PG_ACCEPT_URL, autocommit=True) as cn:
        cn.execute("ALTER TABLE gl_journal_lines DISABLE TRIGGER trg_gl_lines_immutable")
        cn.execute("ALTER TABLE gl_journal_entries DISABLE TRIGGER trg_gl_entries_immutable")
        cn.execute("ALTER TABLE gl_journal_entries DISABLE TRIGGER trg_gl_entry_balance_check")
        try:
            cn.execute(
                """
                TRUNCATE TABLE
                    gl_reversal_allocations,
                    gl_journal_lines,
                    gl_journal_entries,
                    gl_bank_reconciliations,
                    gl_fiscal_periods,
                    financial_outbox,
                    payment_state_transitions,
                    idempotency_keys,
                    payments,
                    payment_accounts,
                    deals,
                    trips,
                    trucks,
                    suppliers,
                    audit_logs,
                    audit_checkpoints
                RESTART IDENTITY CASCADE
                """
            )
            # Re-seed current open period & default payment accounts for clean PG scenarios
            cn.execute(
                """
                INSERT INTO payment_accounts (name, type, currency, bank_name, account_ref, is_active, created_at)
                VALUES
                  ('خزينة نقدية USD', 'CASH', 'USD', '', '0001', 1, '2026-01-01 00:00:00'),
                  ('حساب بنك USD', 'BANK', 'USD', 'Arkanos Bank', '1001', 1, '2026-01-01 00:00:00'),
                  ('حساب بنك SAR', 'BANK', 'SAR', 'Arkanos SAR Bank', '2001', 1, '2026-01-01 00:00:00')
                """
            )
        finally:
            cn.execute("ALTER TABLE gl_journal_lines ENABLE TRIGGER trg_gl_lines_immutable")
            cn.execute("ALTER TABLE gl_journal_entries ENABLE TRIGGER trg_gl_entries_immutable")
            cn.execute("ALTER TABLE gl_journal_entries ENABLE TRIGGER trg_gl_entry_balance_check")


# =====================================================================
# INDEPENDENT DIRECT-SQL FINANCIAL VERIFICATION HELPERS
# =====================================================================
def q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def independent_sql_account_balance(db_path: str, account_id: int) -> dict[str, Decimal]:
    """
    Independently compute confirmed balance, pending outgoing reservation, and
    available balance directly from raw `payments` rows using Decimal minor units.
    """
    cn = sqlite3.connect(db_path)
    cn.row_factory = sqlite3.Row
    try:
        rows = cn.execute(
            "SELECT direction, status, amount_minor FROM payments WHERE account_id = ?",
            (account_id,),
        ).fetchall()
        confirmed_minor = 0
        pending_out_minor = 0
        for r in rows:
            if r["status"] in ("CONFIRMED", "REVERSED"):
                # Note: REVERSED originals still stay in history; their opposing reversal row nets them out!
                confirmed_minor += int(r["amount_minor"]) if r["direction"] == "IN" else -int(r["amount_minor"])
            elif r["status"] == "PENDING" and r["direction"] == "OUT":
                pending_out_minor += int(r["amount_minor"])
        confirmed = (Decimal(confirmed_minor) / Decimal(100)).quantize(Decimal("0.01"))
        pending_out = (Decimal(pending_out_minor) / Decimal(100)).quantize(Decimal("0.01"))
        return {
            "confirmed": confirmed,
            "pending_out": pending_out,
            "available": (confirmed - pending_out).quantize(Decimal("0.01")),
        }
    finally:
        cn.close()


def independent_sql_trial_balance(db_path: str) -> dict:
    """
    Independently compute General Ledger Trial Balance totals directly from
    `gl_journal_lines` + `gl_journal_entries` + `gl_accounts`.
    """
    cn = sqlite3.connect(db_path)
    cn.row_factory = sqlite3.Row
    try:
        rows = cn.execute(
            """
            SELECT a.code, a.name, a.classification, a.normal_side,
                   COALESCE(SUM(l.debit_minor), 0) AS dr_minor,
                   COALESCE(SUM(l.credit_minor), 0) AS cr_minor,
                   COALESCE(SUM(l.func_debit_minor), 0) AS func_dr_minor,
                   COALESCE(SUM(l.func_credit_minor), 0) AS func_cr_minor
            FROM gl_accounts a
            LEFT JOIN gl_journal_lines l ON l.account_code = a.code
            LEFT JOIN gl_journal_entries e ON e.id = l.entry_id AND e.status = 'POSTED'
            GROUP BY a.code
            ORDER BY a.code
            """
        ).fetchall()
        tot_dr = sum(int(r["dr_minor"]) for r in rows)
        tot_cr = sum(int(r["cr_minor"]) for r in rows)
        tot_fdr = sum(int(r["func_dr_minor"]) for r in rows)
        tot_fcr = sum(int(r["func_credit_minor"]) for r in rows) if False else sum(int(r["func_cr_minor"]) for r in rows)
        return {
            "total_debit": (Decimal(tot_dr) / Decimal(100)).quantize(Decimal("0.01")),
            "total_credit": (Decimal(tot_cr) / Decimal(100)).quantize(Decimal("0.01")),
            "total_func_debit": (Decimal(tot_fdr) / Decimal(100)).quantize(Decimal("0.01")),
            "total_func_credit": (Decimal(tot_fcr) / Decimal(100)).quantize(Decimal("0.01")),
            "is_balanced": tot_dr == tot_cr and tot_fdr == tot_fcr,
            "by_code": {
                r["code"]: {
                    "dr": (Decimal(int(r["dr_minor"])) / Decimal(100)).quantize(Decimal("0.01")),
                    "cr": (Decimal(int(r["cr_minor"])) / Decimal(100)).quantize(Decimal("0.01")),
                    "func_dr": (Decimal(int(r["func_dr_minor"])) / Decimal(100)).quantize(Decimal("0.01")),
                    "func_cr": (Decimal(int(r["func_cr_minor"])) / Decimal(100)).quantize(Decimal("0.01")),
                }
                for r in rows
            },
        }
    finally:
        cn.close()


def independent_sql_deal_receivable(db_path: str, deal_id: int) -> dict[str, Decimal]:
    """Independently compute deal total, confirmed net collected, and remaining receivable from raw SQL."""
    cn = sqlite3.connect(db_path)
    cn.row_factory = sqlite3.Row
    try:
        d = cn.execute("SELECT volume, unit_price, currency FROM deals WHERE id = ?", (deal_id,)).fetchone()
        assert d is not None
        total = q2(Decimal(str(d["volume"])) * Decimal(str(d["unit_price"])))
        deal_cur = d["currency"]
        rows = cn.execute(
            """
            SELECT direction, status, amount_minor, currency, fx_snapshot_json
            FROM payments
            WHERE deal_id = ? AND category = 'DEAL_RECEIPT'
              AND status IN ('CONFIRMED', 'REVERSED')
            """,
            (deal_id,),
        ).fetchall()
        paid = Decimal("0.00")
        for r in rows:
            amt = Decimal(int(r["amount_minor"])) / Decimal(100)
            if r["currency"] != deal_cur:
                snap = json.loads(r["fx_snapshot_json"] or "{}")
                rates = snap.get("rates", snap)
                r_from = Decimal(str(rates[r["currency"]]))
                r_to = Decimal(str(rates[deal_cur]))
                amt = (amt / r_from) * r_to
            paid += amt if r["direction"] == "IN" else -amt
        paid = q2(paid)
        return {"total": total, "paid": paid, "remaining": q2(total - paid)}
    finally:
        cn.close()


def independent_pg_gl_summary() -> dict:
    """Independently verify live PostgreSQL 16 GL balance across all posted entries."""
    import psycopg
    with psycopg.connect(PG_ACCEPT_URL) as cn:
        row = cn.execute(
            """
            SELECT COUNT(DISTINCT e.id),
                   COALESCE(SUM(l.debit_minor), 0),
                   COALESCE(SUM(l.credit_minor), 0),
                   COALESCE(SUM(l.func_debit_minor), 0),
                   COALESCE(SUM(l.func_credit_minor), 0)
            FROM gl_journal_entries e
            JOIN gl_journal_lines l ON l.entry_id = e.id
            WHERE e.status = 'POSTED'
            """
        ).fetchone()
        unbalanced = cn.execute(
            """
            SELECT COUNT(*) FROM (
                SELECT entry_id
                FROM gl_journal_lines
                GROUP BY entry_id
                HAVING SUM(debit_minor) <> SUM(credit_minor)
                    OR SUM(func_debit_minor) <> SUM(func_credit_minor)
            ) t
            """
        ).fetchone()[0]
        return {
            "entries": int(row[0]),
            "dr_minor": int(row[1]),
            "cr_minor": int(row[2]),
            "func_dr_minor": int(row[3]),
            "func_cr_minor": int(row[4]),
            "unbalanced_entries": int(unbalanced),
        }
