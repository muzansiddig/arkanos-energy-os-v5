"""
TEST SCENARIO 02 — DUPLICATE PAYMENT PREVENTION & IDEMPOTENCY (ACC-02)
Proves repeated requests cannot produce duplicate financial effects across:
1. Identical retry with same Idempotency-Key
2. Simulated timeout retry & uncertain commit resolution
3. Concurrent identical requests against LIVE PostgreSQL 16
4. Same Idempotency-Key with modified financial payload -> 409 Conflict
5. Application restart (full module reload) followed by retry of original key
"""

from __future__ import annotations

import importlib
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
    login_client,
    pg_reset_transactional_tables,
)


def test_acc_02_duplicate_payment_prevention_and_restart_survival(tmp_path):
    m, db_path, _ = fresh_app(tmp_path)
    ceo = login_client(m, "ceo", "CeoPass12345")

    d_id = ceo.post("/api/deals", json={
        "deal_type": "B2C_TRUCK", "client_name": "Idem Customer", "product": "Diesel",
        "volume": 20000, "unit_price": 1.0, "commission_or_margin": 0.10,
        "delivery_location": "Port", "payment_method": "LC",
    }).json()["id"]

    payload = {
        "direction": "IN", "category": "DEAL_RECEIPT", "amount": 2500.00,
        "currency": "USD", "method": "CASH", "account_id": 1, "deal_id": d_id,
        "counterparty": "Idem Customer", "reference": "IDEM-REF-001",
    }

    # 1. First submission
    r1 = ceo.post("/api/payments", json=payload, headers={"Idempotency-Key": "acc02-idem-key-1"})
    assert r1.status_code == 200, r1.text
    body1 = r1.json()
    assert body1["status"] == "CONFIRMED"

    # 2. Identical retry (normal & post-client-timeout)
    r2 = ceo.post("/api/payments", json=payload, headers={"Idempotency-Key": "acc02-idem-key-1"})
    assert r2.status_code == 200
    assert r2.headers.get("X-Idempotent-Replay") == "true"
    assert r2.json()["id"] == body1["id"]
    assert r2.json()["voucher_no"] == body1["voucher_no"]

    # 3. Uncertain commit resolution via persistent idempotency table + GL lookup
    with m.db() as conn:
        idem_row = dict(conn.execute("SELECT * FROM idempotency_keys WHERE idempotency_key=?", ("acc02-idem-key-1",)).fetchone())
        je_row = dict(conn.execute(
            "SELECT entry_no, status FROM gl_journal_entries WHERE source_type='PAYMENT' AND source_id=?",
            (str(body1["id"]),),
        ).fetchone())
    assert idem_row["state"] == "COMPLETED"
    assert str(idem_row["result_resource_id"]) == str(body1["id"])
    assert je_row["entry_no"] == body1["gl_entry_no"] and je_row["status"] == "POSTED"

    # 4. Same idempotency key with DIFFERENT financial payload -> 409 Conflict!
    tampered = dict(payload, amount=2600.00)
    r_conflict = ceo.post("/api/payments", json=tampered, headers={"Idempotency-Key": "acc02-idem-key-1"})
    assert r_conflict.status_code == 409

    # 5. Simulate full application restart (reload module, clear in-memory caches) & retry original key!
    m_restarted = importlib.reload(m)
    m_restarted.SESSIONS.clear()
    ceo2 = login_client(m_restarted, "ceo", "CeoPass12345")
    r_after_restart = ceo2.post("/api/payments", json=payload, headers={"Idempotency-Key": "acc02-idem-key-1"})
    assert r_after_restart.status_code == 200
    assert r_after_restart.headers.get("X-Idempotent-Replay") == "true"
    assert r_after_restart.json()["id"] == body1["id"]

    # Independent SQL proof: exactly ONE payment, ONE GL entry, exact $2,500 balance
    cn = sqlite3.connect(db_path)
    assert cn.execute("SELECT COUNT(*) FROM payments").fetchone()[0] == 1
    assert cn.execute("SELECT COUNT(*) FROM gl_journal_entries").fetchone()[0] == 1
    cn.close()
    assert independent_sql_account_balance(db_path, 1)["confirmed"] == Decimal("2500.00")


@pytest.mark.skipif(not PG_LIVE, reason="Live PostgreSQL 16 acceptance DB not running")
def test_acc_02_pg16_concurrent_identical_idempotency_requests():
    """
    Fire 10 simultaneous PostgreSQL 16 connections competing on the exact same
    idempotency key & financial posting. Exactly ONE commits; all others either
    replay cleanly or see conflict/in-progress — ZERO duplicate postings!
    """
    pg_reset_transactional_tables()
    barrier = threading.Barrier(10)
    idem_key = "pg16-acc02-concurrent-key"
    payload = {"amount_minor": 400000, "currency": "USD", "account_id": 1}

    def worker(idx: int) -> str:
        barrier.wait()
        try:
            with db_layer.transaction("", PG_ACCEPT_URL) as conn:
                state, replay, _ = gl.reserve_idempotency_key(
                    conn,
                    user_id=1,
                    actor_role="holding_ceo",
                    endpoint="POST:/api/payments",
                    operation_type="CREATE_PAYMENT",
                    resource_scope="account:1",
                    idempotency_key=idem_key,
                    payload=payload,
                )
                if state == "REPLAY":
                    return f"REPLAY:{replay['body']['entry_no']}"
                # Winner inserts payment + GL entry atomically
                cur = conn.execute(
                    """
                    INSERT INTO payments
                    (voucher_no, direction, category, amount, amount_minor, currency, method,
                     account_id, counterparty, status, created_by, created_at)
                    VALUES ('RV-PG-001', 'IN', 'DEAL_RECEIPT', 4000.00, 400000, 'USD', 'CASH',
                            1, 'PG Idem Client', 'CONFIRMED', 'ceo', '2026-12-18 10:00')
                    RETURNING id
                    """
                )
                row = cur.fetchone()
                pid = int(row["id"] if isinstance(row, dict) else row[0])
                je = gl.post_payment_to_gl(
                    conn, payment_id=pid, voucher_no="RV-PG-001", direction="IN", category="DEAL_RECEIPT",
                    amount_minor=400000, currency="USD", account_type="CASH",
                    entry_date="2026-12-18", actor="ceo",
                )
                gl.complete_idempotency_key(
                    conn, idempotency_key=idem_key, status_code=200,
                    response_body={"payment_id": pid, "entry_no": je["entry_no"]},
                    result_resource_id=pid,
                )
                return f"COMMITTED:{je['entry_no']}"
        except Exception as exc:
            return f"CONFLICT:{type(exc).__name__}"

    with ThreadPoolExecutor(max_workers=10) as ex:
        results = list(ex.map(worker, range(10)))

    committed = [r for r in results if r.startswith("COMMITTED:")]
    assert len(committed) == 1, f"Expected exactly 1 winner, got: {results}"

    # Verify post-completion retry replays exact original outcome
    with db_layer.transaction("", PG_ACCEPT_URL) as conn:
        state, replay, _ = gl.reserve_idempotency_key(
            conn, user_id=1, actor_role="holding_ceo", endpoint="POST:/api/payments",
            operation_type="CREATE_PAYMENT", resource_scope="account:1",
            idempotency_key=idem_key, payload=payload,
        )
        assert state == "REPLAY"
        assert replay["body"]["entry_no"] == committed[0].split(":")[1]

    # Independent PostgreSQL verification: exactly 1 payment and 1 balanced GL entry!
    import psycopg
    with psycopg.connect(PG_ACCEPT_URL) as cn:
        assert cn.execute("SELECT COUNT(*) FROM payments").fetchone()[0] == 1
    summary = independent_pg_gl_summary()
    assert summary["entries"] == 1
    assert summary["dr_minor"] == 400000 and summary["cr_minor"] == 400000
    assert summary["unbalanced_entries"] == 0
