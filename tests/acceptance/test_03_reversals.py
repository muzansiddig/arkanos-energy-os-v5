"""
TEST SCENARIO 03 — PAYMENT REVERSALS (ACC-03)
Tests every reversal rule and edge case through real APIs + live PostgreSQL 16:
1. Full reversal (original preserved & immutable, opposite GL lines, net effect = 0)
2. Duplicate full reversal -> rejected
3. Unauthorized reversal (accountant / broker) -> 403 Forbidden
4. Partial reversal & multiple partial reversals via real /api/payments/{id}/reverse
5. Partial reversal exceeding remaining reversible amount -> rejected
6. Concurrent partial reversals on LIVE PostgreSQL 16 (cannot exceed original!)
7. Reversal after fiscal period closure -> posted into open period while closed period stays untouched
8. Reversal of unposted (PENDING) payment -> rejected
"""

from __future__ import annotations

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest

import accounting_gl as gl
import db_layer
from tests.acceptance.conftest import (
    PG_ACCEPT_URL,
    PG_LIVE,
    fresh_app,
    independent_pg_gl_summary,
    independent_sql_account_balance,
    independent_sql_trial_balance,
    login_client,
    pg_reset_transactional_tables,
)


def test_acc_03_full_partial_unauthorized_pending_and_closed_period_reversals(tmp_path):
    m, db_path, _ = fresh_app(tmp_path)
    ceo = login_client(m, "ceo", "CeoPass12345")
    acc = login_client(m, "accountant", "AccPass12345")
    broker = login_client(m, "broker", "BrokerPass12345")

    d_id = ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "RevClient", "product": "Diesel",
        "volume": 30000, "unit_price": 1.0, "commission_or_margin": 0.10,
        "delivery_location": "Port", "payment_method": "LC",
    }).json()["id"]

    # Seed payment #1 (CONFIRMED $4,000 IN) for full reversal test
    p1 = ceo.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 4000.00,
        "currency": "USD", "method": "CASH", "account_id": 1, "deal_id": d_id, "counterparty": "RevFullClient",
    }).json()
    assert p1["status"] == "CONFIRMED"

    # Snapshot original payment & original GL lines before reversal
    cn = sqlite3.connect(db_path)
    cn.row_factory = sqlite3.Row
    orig_p1 = dict(cn.execute("SELECT amount_minor, direction, voucher_no, currency FROM payments WHERE id=?", (p1["id"],)).fetchone())
    orig_je1 = dict(cn.execute("SELECT id, entry_no, total_debit_minor, total_credit_minor FROM gl_journal_entries WHERE source_type='PAYMENT' AND source_id=?", (str(p1["id"]),)).fetchone())

    # 3.1 Unauthorized reversals blocked (accountant & broker)
    assert acc.post(f"/api/payments/{p1['id']}/reverse", json={"reason": "Unauthorized attempt"}).status_code == 403
    assert broker.post(f"/api/payments/{p1['id']}/reverse", json={"reason": "Unauthorized attempt"}).status_code == 403

    # 3.2 Full reversal by CEO
    rev1 = ceo.post(f"/api/payments/{p1['id']}/reverse", json={"reason": "Bank transfer recalled"})
    assert rev1.status_code == 200, rev1.text
    rev1_data = rev1.json()
    assert rev1_data["reversal_id"] != p1["id"]
    assert rev1_data["gl_entry_no"].startswith("JE-")

    # 3.3 Duplicate full reversal MUST be rejected
    dup_rev = ceo.post(f"/api/payments/{p1['id']}/reverse", json={"reason": "Duplicate reversal"})
    assert dup_rev.status_code in (400, 409)

    # Verify original payment & original GL entry were NOT deleted or mutated in amounts
    after_p1 = dict(cn.execute("SELECT amount_minor, direction, voucher_no, currency, status FROM payments WHERE id=?", (p1["id"],)).fetchone())
    assert after_p1["amount_minor"] == orig_p1["amount_minor"]
    assert after_p1["direction"] == orig_p1["direction"]
    assert after_p1["status"] == "REVERSED"
    after_je1 = dict(cn.execute("SELECT id, entry_no, total_debit_minor, total_credit_minor FROM gl_journal_entries WHERE id=?", (orig_je1["id"],)).fetchone())
    assert after_je1 == orig_je1
    rev_je1 = cn.execute("SELECT reversal_of_entry_id, total_debit_minor, total_credit_minor FROM gl_journal_entries WHERE entry_no=?", (rev1_data["gl_entry_no"],)).fetchone()
    assert rev_je1["reversal_of_entry_id"] == orig_je1["id"]
    assert rev_je1["total_debit_minor"] == 400000 and rev_je1["total_credit_minor"] == 400000

    # Net cash balance on account 1 is exactly $0.00!
    assert independent_sql_account_balance(db_path, 1)["confirmed"] == Decimal("0.00")

    # 3.4 Unposted (PENDING) payment CANNOT be reversed
    p_pend = acc.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 6000.00,
        "currency": "USD", "method": "CASH", "account_id": 1, "deal_id": d_id, "counterparty": "PendingClient",
    }).json()
    assert p_pend["status"] == "PENDING"
    assert ceo.post(f"/api/payments/{p_pend['id']}/reverse", json={"reason": "Try reversing pending"}).status_code == 400
    assert ceo.post(f"/api/payments/{p_pend['id']}/reject", json={"reason": "Cancel pending"}).status_code == 200

    # 3.5 Partial Reversals + Multiple Partial Reversals + Over-Reversal Blocked (via live API!)
    p2 = ceo.post("/api/payments", json={
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 1000.00,
        "currency": "USD", "method": "CASH", "account_id": 1, "deal_id": d_id, "counterparty": "PartialRevClient",
    }).json()
    pr1 = ceo.post(f"/api/payments/{p2['id']}/reverse", json={"reason": "Partial credit note #1", "amount": 400.00})
    assert pr1.status_code == 200, pr1.text
    assert pr1.json()["reversal_type"] == "PARTIAL"

    pr2 = ceo.post(f"/api/payments/{p2['id']}/reverse", json={"reason": "Partial credit note #2", "amount": 350.00})
    assert pr2.status_code == 200, pr2.text
    assert pr2.json()["reversal_type"] == "PARTIAL"

    # Attempting to reverse $300.00 (> remaining $250.00) MUST fail with 400!
    pr_over = ceo.post(f"/api/payments/{p2['id']}/reverse", json={"reason": "Excessive partial reversal", "amount": 300.00})
    assert pr_over.status_code == 400

    # 3.6 Reversal AFTER Fiscal Period Closure:
    # Close current/historical period 2026-01, post payment in 2026-02 (open), and prove reversing into closed 2026-01 is rejected while reversing into open 2026-02 succeeds!
    assert ceo.post("/api/gl/periods/2026-01/close", json={"note": "Jan hard close"}).status_code == 200
    rev_into_closed = ceo.post(f"/api/payments/{p2['id']}/reverse", json={
        "reason": "Try posting reversal into closed period",
        "amount": 50.00,
        "posting_date": "2026-01-20",
    })
    assert rev_into_closed.status_code == 400

    # Reversing into open period 2026-02 succeeds cleanly!
    rev_into_open = ceo.post(f"/api/payments/{p2['id']}/reverse", json={
        "reason": "Post-close adjustment in open period",
        "amount": 50.00,
        "posting_date": "2026-02-05",
    })
    assert rev_into_open.status_code == 200, rev_into_open.text

    # Verify 2026-01 has ZERO entries and Trial Balance is 100% balanced!
    assert cn.execute("SELECT COUNT(*) FROM gl_journal_entries WHERE period='2026-01'").fetchone()[0] == 0
    cn.close()
    tb = independent_sql_trial_balance(db_path)
    assert tb["is_balanced"] is True
    # Net Cash balance: p1 (+4000 -4000) + p2 (+1000 -400 -350 -50) = +$200.00!
    assert tb["by_code"]["1000"]["func_dr"] - tb["by_code"]["1000"]["func_cr"] == Decimal("200.00")
    assert independent_sql_account_balance(db_path, 1)["confirmed"] == Decimal("200.00")


@pytest.mark.skipif(not PG_LIVE, reason="Live PostgreSQL 16 acceptance DB not running")
def test_acc_03_pg16_concurrent_partial_reversals_never_over_reverse():
    """
    Launch 8 concurrent PostgreSQL 16 connections each attempting a $300 partial reversal
    against a single $1,000 confirmed payment & GL entry. At most 3 ($900) may succeed; 5 MUST be rejected!
    """
    pg_reset_transactional_tables()
    with db_layer.transaction("", PG_ACCEPT_URL) as conn:
        cur = conn.execute(
            """
            INSERT INTO payments
            (voucher_no, direction, category, amount, amount_minor, currency, method,
             account_id, counterparty, status, created_by, created_at)
            VALUES ('RV-PG-PART-1', 'IN', 'DEAL_RECEIPT', 1000.00, 100000, 'USD', 'CASH',
                    1, 'PG Partial Client', 'CONFIRMED', 'ceo', '2026-12-18 09:00')
            RETURNING id
            """
        )
        row = cur.fetchone()
        orig_pid = int(row["id"] if isinstance(row, dict) else row[0])
        gl.post_payment_to_gl(
            conn, payment_id=orig_pid, voucher_no="RV-PG-PART-1", direction="IN", category="DEAL_RECEIPT",
            amount_minor=100000, currency="USD", account_type="CASH",
            entry_date="2026-12-18", actor="ceo",
        )

    barrier = threading.Barrier(8)

    def try_partial(idx: int) -> str:
        barrier.wait()
        try:
            with db_layer.transaction("", PG_ACCEPT_URL) as conn:
                # Lock original payment row to serialize concurrent partial reversals!
                p = db_layer.lock_row_for_update(conn, "payments", "id = ?", (orig_pid,))
                assert p is not None
                vno = f"REV-PG-P-{idx:02d}"
                cur = conn.execute(
                    """
                    INSERT INTO payments
                    (voucher_no, direction, category, amount, amount_minor, currency, method,
                     account_id, counterparty, status, reversal_of, created_by, created_at)
                    VALUES (?, 'OUT', 'DEAL_RECEIPT', 300.00, 30000, 'USD', 'CASH',
                            1, 'PG Partial Client', 'CONFIRMED', ?, 'ceo', '2026-12-18 10:00')
                    RETURNING id
                    """,
                    (vno, orig_pid),
                )
                rrow = cur.fetchone()
                rev_pid = int(rrow["id"] if isinstance(rrow, dict) else rrow[0])
                je = gl.post_payment_to_gl(
                    conn, payment_id=rev_pid, voucher_no=vno, direction="OUT", category="DEAL_RECEIPT",
                    amount_minor=30000, currency="USD", account_type="CASH",
                    entry_date="2026-12-18", actor="ceo",
                    is_reversal=True, is_partial_reversal=True, original_payment_id=orig_pid,
                    original_posting_date="2026-12-18", original_amount_minor=100000,
                    reversal_reason=f"Concurrent partial #{idx}",
                )
                return f"OK:{je['entry_no']}"
        except Exception as exc:
            return f"REJECTED:{type(exc).__name__}"

    with ThreadPoolExecutor(max_workers=8) as ex:
        outcomes = list(ex.map(try_partial, range(8)))

    ok_count = sum(1 for o in outcomes if o.startswith("OK:"))
    rej_count = sum(1 for o in outcomes if o.startswith("REJECTED:"))
    assert ok_count == 3 and rej_count == 5, f"Expected 3 OK / 5 REJECTED, got: {outcomes}"

    import psycopg
    with psycopg.connect(PG_ACCEPT_URL) as cn:
        tot_rev = cn.execute(
            "SELECT COALESCE(SUM(reversal_amount_minor), 0) FROM gl_reversal_allocations WHERE original_payment_id=%s",
            (orig_pid,),
        ).fetchone()[0]
    assert int(tot_rev) == 90000  # $900 <= $1,000, never over-reversed!
    summary = independent_pg_gl_summary()
    assert summary["unbalanced_entries"] == 0
    assert summary["dr_minor"] == summary["cr_minor"] == 190000  # 1000 + 3*300
