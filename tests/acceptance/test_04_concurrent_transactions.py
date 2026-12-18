"""
TEST SCENARIO 04 — CONCURRENT FINANCIAL TRANSACTIONS ON LIVE POSTGRESQL 16 (ACC-04)
Uses multiple independent PostgreSQL 16 connections & concurrent workers to verify:
1. Multiple concurrent outgoing payments competing for the same available balance (no negative balance, no lost updates)
2. Simultaneous posting of the same source event (exactly 1 GL entry via uq_gl_source_event)
3. Concurrent payment approvals on the same pending payment (exactly 1 approval!)
4. Concurrent journal postings racing against fiscal period closure (zero entries posted after close!)
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

import accounting_gl as gl
import db_layer
from tests.acceptance.conftest import (
    PG_ACCEPT_URL,
    PG_LIVE,
    independent_pg_gl_summary,
    pg_reset_transactional_tables,
)


@pytest.mark.skipif(not PG_LIVE, reason="Live PostgreSQL 16 acceptance DB not running")
def test_acc_04_pg16_concurrent_balance_approvals_source_event_and_period_close():
    pg_reset_transactional_tables()

    # Seed Account #1 (CASH USD) with exactly $1,000.00 confirmed IN balance + one PENDING payment (#2)
    with db_layer.transaction("", PG_ACCEPT_URL) as conn:
        cur1 = conn.execute(
            """
            INSERT INTO payments
            (voucher_no, direction, category, amount, amount_minor, currency, method,
             account_id, counterparty, status, created_by, created_at)
            VALUES ('RV-SEED-001', 'IN', 'DEAL_RECEIPT', 1000.00, 100000, 'USD', 'CASH',
                    1, 'Seed Depositor', 'CONFIRMED', 'ceo', '2026-12-18 09:00')
            RETURNING id
            """
        )
        r1 = cur1.fetchone()
        seed_pid = int(r1["id"] if isinstance(r1, dict) else r1[0])
        gl.post_payment_to_gl(
            conn, payment_id=seed_pid, voucher_no="RV-SEED-001", direction="IN", category="DEAL_RECEIPT",
            amount_minor=100000, currency="USD", account_type="CASH",
            entry_date="2026-12-18", actor="ceo",
        )
        conn.execute(
            "INSERT INTO audit_logs (actor, action, entity, entity_id, details_json, created_at) VALUES ('ceo', 'CREATE_PAYMENT', 'payment', ?, '{}', '2026-12-18 09:00:00')",
            (str(seed_pid),),
        )
        cur2 = conn.execute(
            """
            INSERT INTO payments
            (voucher_no, direction, category, amount, amount_minor, currency, method,
             account_id, counterparty, status, created_by, created_at)
            VALUES ('PV-PEND-002', 'IN', 'DEAL_RECEIPT', 200.00, 20000, 'USD', 'BANK_TRANSFER',
                    2, 'Pending Approval Client', 'PENDING', 'accountant', '2026-12-18 09:05')
            RETURNING id
            """
        )
        r2 = cur2.fetchone()
        pend_pid = int(r2["id"] if isinstance(r2, dict) else r2[0])

    # WORKLOAD A: 12 concurrent workers each trying to withdraw $250 from $1,000 balance
    barrier_a = threading.Barrier(12)

    def withdraw_worker(idx: int) -> str:
        barrier_a.wait()

        def _op():
            with db_layer.transaction("", PG_ACCEPT_URL) as conn:
                acct = db_layer.lock_row_for_update(conn, "payment_accounts", "id = ? AND is_active = 1", (1,))
                assert acct is not None
                row = conn.execute(
                    """
                    SELECT COALESCE(SUM(CASE WHEN direction='IN' THEN amount_minor ELSE -amount_minor END), 0) AS bal
                    FROM payments
                    WHERE account_id = 1 AND status IN ('CONFIRMED', 'REVERSED')
                    """
                ).fetchone()
                bal = int(row["bal"] if isinstance(row, dict) else row[0])
                if bal < 25000:
                    return "INSUFFICIENT_FUNDS"
                vno = f"PV-CONC-{idx:03d}"
                cur = conn.execute(
                    """
                    INSERT INTO payments
                    (voucher_no, direction, category, amount, amount_minor, currency, method,
                     account_id, counterparty, status, created_by, created_at)
                    VALUES (?, 'OUT', 'FUEL', 250.00, 25000, 'USD', 'CASH',
                            1, 'Fleet Vendor', 'CONFIRMED', 'ceo', '2026-12-18 09:10')
                    RETURNING id
                    """,
                    (vno,),
                )
                r = cur.fetchone()
                pid = int(r["id"] if isinstance(r, dict) else r[0])
                gl.post_payment_to_gl(
                    conn, payment_id=pid, voucher_no=vno, direction="OUT", category="FUEL",
                    amount_minor=25000, currency="USD", account_type="CASH",
                    entry_date="2026-12-18", actor="ceo",
                )
                conn.execute(
                    "INSERT INTO audit_logs (actor, action, entity, entity_id, details_json, created_at) VALUES ('ceo', 'CREATE_PAYMENT', 'payment', ?, '{}', '2026-12-18 09:10:00')",
                    (str(pid),),
                )
                return f"WITHDRAWN:{pid}"

        try:
            return db_layer.run_with_deadlock_retry(_op)
        except Exception as exc:
            return f"ERR:{type(exc).__name__}:{exc}"

    with ThreadPoolExecutor(max_workers=12) as ex:
        res_a = list(ex.map(withdraw_worker, range(12)))

    withdrawn_ok = [r for r in res_a if r.startswith("WITHDRAWN:")]
    rejected_a = [r for r in res_a if r == "INSUFFICIENT_FUNDS"]
    assert len(withdrawn_ok) == 4, f"Expected exactly 4 withdrawals, got {res_a}"
    assert len(rejected_a) == 8, f"Expected exactly 8 insufficient-fund rejections, got {res_a}"

    # WORKLOAD B: 8 concurrent workers racing to approve the SAME pending payment (#pend_pid)
    barrier_b = threading.Barrier(8)

    def approve_worker(idx: int) -> str:
        barrier_b.wait()
        try:
            with db_layer.transaction("", PG_ACCEPT_URL) as conn:
                p = db_layer.lock_row_for_update(conn, "payments", "id = ?", (pend_pid,))
                if not p or p["status"] != "PENDING":
                    return "ALREADY_DECIDED"
                cur = conn.execute(
                    "UPDATE payments SET status='CONFIRMED', approved_by='ceo', approved_at='2026-12-18 09:15' WHERE id=? AND status='PENDING'",
                    (pend_pid,),
                )
                if cur.rowcount != 1:
                    return "RACE_LOST"
                gl.post_payment_to_gl(
                    conn, payment_id=pend_pid, voucher_no=p["voucher_no"], direction=p["direction"],
                    category=p["category"], amount_minor=int(p["amount_minor"]), currency=p["currency"],
                    account_type="BANK", entry_date="2026-12-18", actor="ceo",
                )
                conn.execute(
                    "INSERT INTO audit_logs (actor, action, entity, entity_id, details_json, created_at) VALUES ('ceo', 'APPROVE_PAYMENT', 'payment', ?, '{}', '2026-12-18 09:15:00')",
                    (str(pend_pid),),
                )
                return "APPROVED"
        except Exception as exc:
            return f"REJECTED:{type(exc).__name__}"

    with ThreadPoolExecutor(max_workers=8) as ex:
        res_b = list(ex.map(approve_worker, range(8)))

    assert res_b.count("APPROVED") == 1, f"Expected exactly 1 approval, got {res_b}"

    # WORKLOAD C: 6 concurrent workers attempting duplicate source_event GL posting
    barrier_c = threading.Barrier(6)

    def dup_source_worker(idx: int) -> str:
        barrier_c.wait()
        try:
            with db_layer.transaction("", PG_ACCEPT_URL) as conn:
                gl.post_journal_entry(
                    conn, entry_date="2026-12-18", description="Dup source race",
                    source_type="SETTLEMENT_BATCH", source_id="7777", currency="USD", actor="ceo",
                    lines=[
                        {"account_code": "1000", "debit_minor": 15000, "credit_minor": 0, "memo": "Treasury"},
                        {"account_code": "4000", "debit_minor": 0, "credit_minor": 15000, "memo": "Rev"},
                    ],
                )
                return "POSTED"
        except Exception:
            return "BLOCKED_DUP"

    with ThreadPoolExecutor(max_workers=6) as ex:
        res_c = list(ex.map(dup_source_worker, range(6)))

    assert res_c.count("POSTED") == 1 and res_c.count("BLOCKED_DUP") == 5, f"Unexpected source race: {res_c}"

    # WORKLOAD D: Concurrent period closure (2026-11) vs 6 posting workers targeting 2026-11
    with db_layer.transaction("", PG_ACCEPT_URL) as conn:
        conn.execute(
            "INSERT INTO gl_fiscal_periods (period, status) VALUES ('2026-11', 'OPEN') ON CONFLICT (period) DO NOTHING"
        )

    barrier_d = threading.Barrier(7)

    def period_race_worker(idx: int) -> str:
        barrier_d.wait()
        try:
            with db_layer.transaction("", PG_ACCEPT_URL) as conn:
                if idx == 0:
                    db_layer.lock_row_for_update(conn, "gl_fiscal_periods", "period = ?", ("2026-11",))
                    conn.execute(
                        "UPDATE gl_fiscal_periods SET status='CLOSED', closed_by='ceo', closed_at_utc='2026-12-18T12:00:00Z', close_note='Concurrent close' WHERE period='2026-11'"
                    )
                    return "CLOSED"
                gl.post_journal_entry(
                    conn, entry_date="2026-11-20", description=f"Nov race #{idx}",
                    source_type="MANUAL", source_id=f"nov-{idx}", currency="USD", actor="ceo",
                    lines=[
                        {"account_code": "1000", "debit_minor": 1000, "credit_minor": 0, "memo": "Cash"},
                        {"account_code": "4000", "debit_minor": 0, "credit_minor": 1000, "memo": "Rev"},
                    ],
                )
                return "POSTED_BEFORE_CLOSE"
        except Exception:
            return "BLOCKED_CLOSED_PERIOD"

    with ThreadPoolExecutor(max_workers=7) as ex:
        res_d = list(ex.map(period_race_worker, range(7)))

    assert "CLOSED" in res_d, f"Period close failed: {res_d}"

    # Verify any subsequent posting into 2026-11 is strictly rejected!
    with pytest.raises(Exception):
        with db_layer.transaction("", PG_ACCEPT_URL) as conn:
            gl.post_journal_entry(
                conn, entry_date="2026-11-25", description="Post after close",
                source_type="MANUAL", source_id="nov-99", currency="USD", actor="ceo",
                lines=[
                    {"account_code": "1000", "debit_minor": 1000, "credit_minor": 0, "memo": "Cash"},
                    {"account_code": "4000", "debit_minor": 0, "credit_minor": 1000, "memo": "Rev"},
                ],
            )

    # INDEPENDENT POSTGRESQL RECONCILIATION & INVARIANT CHECKS
    import psycopg
    with psycopg.connect(PG_ACCEPT_URL) as cn:
        acct1_bal = int(cn.execute(
            "SELECT COALESCE(SUM(CASE WHEN direction='IN' THEN amount_minor ELSE -amount_minor END), 0) FROM payments WHERE account_id=1 AND status='CONFIRMED'"
        ).fetchone()[0])
        acct2_bal = int(cn.execute(
            "SELECT COALESCE(SUM(CASE WHEN direction='IN' THEN amount_minor ELSE -amount_minor END), 0) FROM payments WHERE account_id=2 AND status='CONFIRMED'"
        ).fetchone()[0])
        assert acct1_bal == 0, f"Account 1 must be exactly $0.00 (no negative balance!), got {acct1_bal}"
        assert acct2_bal == 20000, f"Account 2 must be exactly $200.00, got {acct2_bal}"

    with db_layer.transaction("", PG_ACCEPT_URL) as conn:
        recon = gl.reconcile_payments_to_gl(conn)
        assert recon["ok"] is True and recon["total_discrepancies"] == 0

    summary = independent_pg_gl_summary()
    assert summary["unbalanced_entries"] == 0
    assert summary["dr_minor"] == summary["cr_minor"]
    assert summary["func_dr_minor"] == summary["func_cr_minor"]
